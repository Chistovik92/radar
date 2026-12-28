"""Надзор за фоновыми задачами, сторож мониторинга и остановка процесса.

Вынесено из main.py: расширение composition root перестало помещаться
в один читаемый файл, а надзор за жизненным циклом задач самодостаточен.
Все имена, на которые смотрят тесты и tools/stubcheck.py, ре-экспортируются
из main.py без изменений.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import logging
import os
import signal

from radar import config, monitor, roles, storage
from radar.db import engine as db_engine
from radar.tg import bot, send_html

# Лог настраивается в main.py до импорта supervisor; здесь берём тот же
# логгер, чтобы не пересоздавать обработчики повторно.
log = logging.getLogger("radar")

# --------------------------------------------------------------------------
#  Надзор за фоновыми задачами (с 4.9.8.14)
# --------------------------------------------------------------------------
#
# Задачи создавались через `create_task` и на этом забывались. Две беды
# сразу: ссылку на задачу никто не держал (asyncio хранит только слабую,
# и сборщик мусора вправе убрать задачу, ждущую ввода-вывода), а её
# исключение никто не доставал — оно тонуло вместе с задачей.
#
# Для мониторинга это означало худшее: цикл умирал, бот продолжал отвечать
# на команды, тревоги прекращались молча. Единственным следом была строка
# в журнале, которую никто не читает, пока всё «работает».

_background: set[asyncio.Task] = set()

# Как часто сторож проверяет признаки жизни цикла и сколько раз поднимает
# его заново, прежде чем признать положение безнадёжным.
WATCHDOG_INTERVAL = 60.0
WATCHDOG_REVIVALS = 3

_monitor_task: asyncio.Task | None = None


# Задачи, которые обязаны работать до самой остановки. Их тихое завершение
# — уже событие: мониторинг, переставший крутиться, означает бота без
# оповещений. Разовым задачам (разослать changelog, поднять сервер панели)
# завершиться, наоборот, положено.
_FOREVER = {"monitor", "watchdog", "max"}


def _task_finished(task: asyncio.Task) -> None:
    """Достаёт исключение завершившейся задачи и пишет о нём в журнал."""
    _background.discard(task)
    if task.cancelled():
        return
    name = task.get_name()
    error = task.exception()
    if error is None:
        if name in _FOREVER:
            log.critical("Фоновая задача «%s» завершилась сама", name)
        else:
            log.debug("Фоновая задача «%s» выполнена", name)
        return
    log.critical("Фоновая задача «%s» упала", name, exc_info=error)


def spawn(coro, name: str) -> asyncio.Task:
    """Фоновая задача со ссылкой и разбором исключения.

    Ссылка обязательна: asyncio держит на задачу только слабую, и задача,
    которую больше никто не помнит, может быть убрана сборщиком мусора
    прямо посреди ожидания.
    """
    task = asyncio.create_task(coro, name=name)
    _background.add(task)
    task.add_done_callback(_task_finished)
    return task


async def notify_admins(text: str) -> None:
    """Письмо администраторам. Молчит, если писать некому или некуда."""
    for uid, user in list(storage.users().items()):
        if not roles.is_admin(user.get("role")) or user.get("blocked"):
            continue
        try:
            await send_html(uid, text)
        except Exception:  # noqa: BLE001
            log.warning("Сообщение сторожа не доставлено: %s", uid)


async def watchdog() -> None:
    """Следит, что фоновый цикл жив, и поднимает его, если нет.

    Бот, который отвечает на команды, но не шлёт тревог, снаружи выглядит
    исправным — и Docker его не перезапустит: процесс-то живой. Поэтому
    сторож живёт внутри и, исчерпав попытки поднять цикл, останавливает
    процесс сам: `restart: unless-stopped` поднимет контейнер заново,
    и это честнее, чем тихо работать без оповещений.
    """
    global _monitor_task

    revivals = 0
    while True:
        await asyncio.sleep(WATCHDOG_INTERVAL)

        task = _monitor_task
        ok, silent_for = monitor.alive()
        if task is not None and not task.done() and ok:
            revivals = 0
            continue

        reason = (
            "задача мониторинга завершилась"
            if task is None or task.done()
            else f"цикл молчит {silent_for} с при пределе {monitor.silence_limit()} с"
        )
        revivals += 1
        log.critical("Сторож: %s (попытка %d)", reason, revivals)

        if revivals > WATCHDOG_REVIVALS:
            log.critical(
                "Сторож: цикл не поднимается после %d попыток — "
                "останавливаю процесс, контейнер запустится заново",
                WATCHDOG_REVIVALS,
            )
            await notify_admins(
                "🚨 <b>Мониторинг не поднимается</b>\n\n"
                "Фоновый цикл не удалось восстановить — перезапускаю бота. "
                "Если сообщение повторится, смотрите журнал."
            )
            os.kill(os.getpid(), signal.SIGTERM)
            return

        await notify_admins(
            "⚠️ <b>Мониторинг перезапущен сторожем</b>\n\n"
            f"Причина: {reason}. Оповещения возобновятся в ближайшем цикле."
        )

        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

        monitor.mark_alive()
        _monitor_task = spawn(monitor.run(), "monitor")


def set_monitor_task(task: asyncio.Task | None) -> None:
    """Регистрирует текущую задачу мониторинга для сторожа."""
    global _monitor_task
    _monitor_task = task


def get_monitor_task() -> asyncio.Task | None:
    """Текущая задача мониторинга."""
    return _monitor_task


async def shutdown(panel_started: bool = False) -> None:
    """Гасит фоновые задачи, веб-панель и соединения при остановке бота."""
    # Гасим всё, что запускали, и дожидаемся отмены. Раньше панель
    # только «отменялась»: её задача к этому моменту давно завершена
    # (run() возвращается сразу после старта сервера), и отмена
    # не делала ничего — порт освобождался лишь выходом процесса.
    for task in list(_background):
        task.cancel()
    for task in list(_background):
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001
            log.debug("Задача «%s» завершилась с ошибкой", task.get_name())

    if panel_started:
        from radar.web import shutdown as panel_shutdown

        await panel_shutdown()
    await bot.session.close()
    await db_engine.dispose()
    log.info("Остановлено")


def run() -> None:
    """Точка входа процесса: подавление шума при штатной остановке."""
    from radar.startup import main

    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
    except db_engine.AuthenticationError:
        # Причина уже подробно объяснена в логе — трассировка тут лишний шум.
        raise SystemExit(1)
    except Exception:  # noqa: BLE001
        # Без этого контейнер уходит в бесконечный цикл рестартов, а причина
        # теряется среди одинаковых трейсбеков.
        log.critical("Критический сбой при запуске", exc_info=True)
        log.critical(
            "Проверьте .env (DB_PASSWORD без символа $), доступность базы "
            "и логи radar_db: docker logs --tail 40 radar_db"
        )
        raise SystemExit(1)
