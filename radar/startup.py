"""Подготовка запуска и сборка приложения «Радар».

Вынесено из main.py: подготовка базы, сборка dispatcher/роутеров,
регистрация меню команд и запуск фоновых задач и адаптеров.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import os

from radar import ai, config, features, handlers, logs as logstore, roles, storage
from radar.db import engine as db_engine, importer, repo
from radar.middlewares import AccessMiddleware
from radar.releases import build_changelog
from radar.supervisor import log, set_monitor_task, shutdown, spawn, watchdog
from radar.tg import bot, dp, send_html


async def announce() -> None:
    """Рассылает changelog один раз на версию, а не при каждом рестарте."""
    marker = await storage.meta_get("announced_version") or {}
    if marker.get("value") == config.VERSION:
        return
    await storage.meta_set("announced_version", {"value": config.VERSION})
    for uid, user in list(storage.users().items()):
        if roles.is_moderator(user.get("role")):
            await send_html(uid, build_changelog())
            await asyncio.sleep(0.2)


async def setup_commands() -> None:
    """Список команд в синей кнопке меню Telegram."""
    from aiogram.types import BotCommand

    commands = [
        BotCommand(command="menu", description="Главное меню"),
        BotCommand(command="partner", description="Партнёрский проект"),
        BotCommand(command="panel", description="Веб-панель"),
        BotCommand(command="digest", description="Новостные подборки"),
        BotCommand(command="help", description="Справка"),
        BotCommand(command="id", description="Мой ID и роль"),
        BotCommand(command="cancel", description="Отменить ввод"),
    ]
    try:
        await bot.set_my_commands(commands)
    except Exception:  # noqa: BLE001
        log.warning("Не удалось установить меню команд", exc_info=True)


async def prepare_database() -> None:
    """Готовит базу: ждёт готовности, создаёт схему, переносит старые данные."""
    await db_engine.wait_ready()

    log.info("Проверяю схему базы")
    created, tables, repaired = await db_engine.ensure_schema()
    await db_engine.stamp_alembic()
    if repaired:
        log.warning("Схема была несовместима и пересоздана (%d таблиц)", tables)
    elif created:
        log.info("Схема базы создана (%d таблиц)", tables)
    else:
        log.info("Схема базы актуальна (%d таблиц)", tables)
    if await importer.is_empty() and importer.legacy_present():
        # Импортёр db.json удалён в 4.6.1. Молча стартовать с пустой базой
        # нельзя: человек решит, что данные потеряны, а они лежат рядом.
        log.error(
            "Рядом лежит data/db.json от версии 3.x, но перенос из него "
            "прекращён с 4.6.1. Обновитесь сначала до 4.6.0 — она перенесёт "
            "данные, — и только потом на эту версию. Подробности в README, "
            "раздел «Обновление с прежних версий»."
        )
    await storage.load()
    # 6.1.14: разовая санитария мусора из cookies и сидинг пресетов.
    # Маркеры в meta не дают рестарту воскресить то, что удалил
    # суперадминистратор (и не дают залить пресеты повторно).
    from radar import sourceseed

    try:
        result = await sourceseed.run()
        if result.get("sanitize", {}).get("removed"):
            log.info("Санитария источников: удалено %d",
                     result["sanitize"]["removed"])
    except Exception:  # noqa: BLE001
        log.warning("Санитария источников не выполнена", exc_info=True)
    features.apply(await repo.load_features())
    # Чаты со своей ссылкой — для кнопки «💬 Наши чаты» в меню
    # (с 4.9.9.2). Меню синхронное и в базу само не ходит.
    from radar import chatlink

    published = await chatlink.refresh_published()
    if published:
        log.info("Чатов в меню пользователей: %d", published)
    active = sum(1 for flag in features.FLAGS if features.enabled(flag.key))
    log.info("Возможностей включено: %d из %d", active, len(features.FLAGS))
    logstore.ensure_directory()
    stale_logs = logstore.purge_old()
    if stale_logs:
        log.info("Удалено устаревших журналов: %d", stale_logs)

    removed = await repo.purge_old_events()
    if removed:
        log.info("Удалено устаревших событий: %d", removed)


def setup_dispatcher() -> None:
    """Подключает middleware и регистрирует роутеры обработчиков."""
    dp.message.outer_middleware(AccessMiddleware())
    dp.callback_query.outer_middleware(AccessMiddleware())
    handlers.setup(dp)


async def start_workers() -> bool:
    """Поднимает фоновые задачи и адаптеры; возвращает флаг веб-панели."""
    from radar import monitor

    set_monitor_task(spawn(monitor.run(), "monitor"))
    # Сторож поднимается вместе с циклом: без него смерть задачи
    # мониторинга остаётся незамеченной до первой ненаступившей тревоги.
    spawn(watchdog(), "watchdog")

    # Веб-панель — отдельная задача: её сбой не должен касаться оповещений
    panel_started = False
    if features.enabled("web_panel"):
        from radar.web import run as run_panel

        spawn(run_panel(), "web-panel")
        panel_started = True
    spawn(announce(), "announce")
    # Уведомления модераторам (и выше) основного бота о новых обращениях
    # в поддержку: бот поддержки отдельный, свои сообщения им не доставляет.
    from radar import support_notifier

    spawn(support_notifier.run(), "support-notifier")
    from radar import support_closer

    spawn(support_closer.run(), "support-closer")

    # Канал управления для командной строки (5.9.3): без него radarctl
    # менял бы только базу, а бот держит всё в памяти и затирал бы правки.
    from radar import adminsock

    spawn(adminsock.serve(), "admin-socket")

    # Тайм-аут капчи в группах (5.9.4): задача живёт всегда и сама молчит,
    # пока возможность «captcha_kick» выключена.
    from radar.handlers import group as group_handlers

    spawn(group_handlers.captcha_sweeper(bot), "captcha-sweeper")

    # Адаптер MAX. Пакет radar/platforms/ существовал с 4.4 и не
    # импортировался ни одним модулем — флаг «Мессенджер MAX» значился
    # в списке возможностей и не мог ничего включить.
    #
    # Запускается отдельной задачей и только по флагу: реализация
    # не проверялась на живом сервере, и она не должна мешать Telegram,
    # если MAX ответит не тем, чего мы ждём.
    if features.enabled("platform_max"):
        from radar.platforms.max import MaxTransport

        max_transport = MaxTransport()
        if max_transport.configured:
            spawn(max_transport.start(), "max")
            # Копии тревог привязанным (5.6). Импорт здесь: блок ВК ниже
            # импортирует mirror ещё раз, это дёшево и не зависит от порядка.
            from radar import mirror as max_mirror

            max_mirror.register("max", max_transport.send_text)
            log.info("Адаптер MAX запущен")
        else:
            log.warning(
                "Мессенджер MAX включён флагом, но MAX_BOT_TOKEN пуст — "
                "адаптер не запускается"
            )

    # ВКонтакте как мессенджер (5.6): привязка к Telegram и копии тревог.
    from radar import mirror

    if features.enabled("platform_vk"):
        from radar import secrets as vk_secrets
        from radar.platforms import vkbot
        from radar.platforms.vk import VkTransport

        vk_transport = VkTransport(vk_secrets.get("VK_BOT_TOKEN"),
                                   vk_secrets.get("VK_BOT_GROUP_ID"), vkbot.reply)
        if vk_transport.configured:
            mirror.register("vk", vk_transport.send_text)
            spawn(vk_transport.start(), "vk")
            log.info("Адаптер ВКонтакте запущен")
        else:
            log.warning("ВКонтакте включён флагом, но VK_BOT_TOKEN или "
                        "VK_BOT_GROUP_ID не заданы — адаптер не запускается")

    # Discord (с 5.5): канал сообщества — сводки и статус, не оповещения.
    # Своя задача, как у MAX: сбой Discord не касается Telegram и тревог.
    if features.enabled("platform_discord"):
        from radar import secrets as secrets_module
        from radar.platforms import discordbot
        from radar.platforms.discord import DiscordTransport

        # Намерение Server Members запрашивается, только когда включена
        # проверка участников: оно привилегированное и без нужды не берётся.
        discord_transport = DiscordTransport(
            secrets_module.get("DISCORD_BOT_TOKEN"), discordbot.reply,
            member_events=discordbot.verify_enabled())
        if discord_transport.configured:
            spawn(discordbot.run(discord_transport), "discord")
            log.info("Адаптер Discord запущен")
        else:
            log.warning("Discord включён флагом, но DISCORD_BOT_TOKEN пуст — "
                        "адаптер не запускается")
    return panel_started


async def notify_restart_missed() -> None:
    """Кто писал, пока бот был выключен. Вызывается ДО сброса очереди."""
    if not features.enabled("restart_notice"):
        return
    from radar import i18n, restartnotice

    try:
        await restartnotice.notify(
            bot,
            storage.users(),
            send_html,
            i18n.language_of,
            lambda lang: i18n.t(
                "restart.missed", lang,
                "🛠 <b>Бот был на технических работах</b>\n\n"
                "Ваше сообщение пришло во время перезапуска и не было "
                "обработано — пришлите его ещё раз.\n\n"
                "<i>Оповещения об опасности не потеряны: после "
                "перезапуска бот перечитывает источники заново.</i>",
            ),
        )
    except Exception:  # noqa: BLE001
        # Вежливость не должна мешать запуску: бот обязан подняться.
        log.exception("Уведомление о технических работах не разослано")


async def main() -> None:
    """Собирает приложение и запускает polling до остановки."""
    await prepare_database()

    setup_dispatcher()

    log.info(
        "Запуск «Радар» v%s | ИИ: %s | TZ: %s | опрос каждые %d с",
        config.VERSION,
        config.GEMINI_MODEL if config.AI_ENABLED else "выключен (эвристика)",
        os.getenv("TZ", "system"),
        config.POLL_INTERVAL,
    )

    if ai.ENABLED:
        await ai.discover_models()
        log.info(
            "Модели: ассистент «%s», анализ «%s»",
            ai.current_model(ai.ASSISTANT), ai.current_model(ai.ANALYSIS),
        )

    await setup_commands()

    panel_started = await start_workers()

    # Кто писал, пока бот был выключен. Спрашиваем ДО сброса очереди:
    # delete_webhook(drop_pending_updates=True) стирает её без следа,
    # и человек, написавший во время обновления, не получает ответа никогда.
    # Сами обновления не обрабатываются — только адресаты (см. restartnotice).
    await notify_restart_missed()

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await shutdown(panel_started)
