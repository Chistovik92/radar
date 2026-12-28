"""Вспомогательные функции обработчиков загрузки медиа: клавиатуры и текст.

Модуль вынесен из `radar/handlers/media.py`, чтобы форматирование, кнопки
и чистые расчёты проверялись офлайн, без сети и без запуска бота.
Поведение полностью сохранено; `media.py` ре-экспортирует эти имена
для совместимости импортов.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import time
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .. import config, features, i18n, media, subscription
from ..textutils import esc
from ..tg import back_kb


def _allowed(role: str) -> bool:
    """Загрузка видео открыта всем ролям без дневного предела.

    С 6.0.5 сняты оба ограничения для обычных пользователей: проверка
    `MEDIA_MIN_ROLE` и квота в 20 роликов в сутки. Единственный выключатель —
    общий флаг `media_download` в «Возможностях». `MEDIA_ENABLED` относится
    к docker-профилю собственного Bot API Server и здесь не проверяется.
    """
    return features.enabled("media_download")


def _cleanup_pending(pending: dict[str, dict], ttl: int = 900) -> None:
    """Убирает просроченные запросы из реестра ожидающих выбор."""
    edge = time.time() - ttl
    for key in [key for key, item in pending.items() if item["created"] < edge]:
        pending.pop(key, None)


def _keyboard(token: str, formats: list[media.Format], limit_mb: int,
              has_text: bool = False, lang: str = "ru") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for index, item in enumerate(formats):
        mark = ""
        if item.size_mb and item.size_mb > limit_mb:
            mark = " ⚠️"
        rows.append([
            InlineKeyboardButton(
                text=f"{item.title}{mark}", callback_data=f"med:get:{token}:{index}"
            )
        ])
    if has_text:
        rows.append([InlineKeyboardButton(
            text=i18n.t("media.btn_text", lang, "📝 Текст описания"),
            callback_data=f"med:txt:{token}")])
    rows.append([InlineKeyboardButton(
        text=i18n.t("media.btn_cancel", lang, "❌ Отмена"),
        callback_data=f"med:drop:{token}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _swallow_result(finished: Any) -> None:
    """Забирает исключение брошенной задачи — чтобы asyncio не ругался."""
    if not finished.cancelled():
        _ = finished.exception()


def _size_worst_case(chosen: media.Format, *, compress: bool = False,
                     full: bool = False,
                     transcode_allowed: bool | None = None) -> float:
    """Оценка размера исходника для проверки свободного места на диске.

    При сжатии или выдаче по ссылке нужен полный исходник, а его размер
    может быть неизвестен — тогда запас `MIN_FREE_MB` не спасает для
    2-ГБ файла, поэтому берём пессимистичную оценку в 1 ГБ.
    """
    if transcode_allowed is None:
        transcode_allowed = features.enabled("media_transcode")
    worst = chosen.size_mb
    if compress or full or not transcode_allowed:
        worst = max(worst, 1024.0)  # полный исходник до 1 ГБ + тройной пик
    return worst


def _download_limit_mb(limit_mb: int, *, compress: bool = False,
                       full: bool = False,
                       transcode_allowed: bool | None = None) -> int:
    """Предел размера для самой загрузки.

    При сжатии и для полной версии предел не ставим: нужен полный
    исходник. Если сжатие отключено, предел также снимаем, иначе
    «стена размера» оборвёт файл до выбора «Полная версия по ссылке».
    """
    if transcode_allowed is None:
        transcode_allowed = features.enabled("media_transcode")
    return 0 if (compress or full or not transcode_allowed) else limit_mb


def _probe_cascade() -> tuple[tuple[str, tuple[str, ...] | None], ...]:
    """Шаги каскада клиентов: сначала без cookies, затем по умолчанию."""
    return (("cookieless", media.YOUTUBE_COOKIELESS), ("default", None))


def _probe_cookies(variant: str, cookies: str) -> str:
    """Cookies на текущем шаге каскада: первый шаг всегда cookieless."""
    return "" if variant == "cookieless" else cookies


def _download_clients(clients_variant: str | None) -> tuple[str, ...] | None:
    """Вариант клиентов, которым запись открылась при пробе."""
    return None if clients_variant == "default" else media.YOUTUBE_COOKIELESS


def _pick_download_path(path: str | None, hook_path: str | None,
                        exists: Any = None) -> str | None:
    """Ищет готовый файл после склейки: расширение могло смениться на mp4."""
    import os

    if exists is None:
        exists = os.path.exists
    for candidate in (path, hook_path):
        if candidate and exists(candidate):
            return candidate
    if path:
        merged = os.path.splitext(path)[0] + ".mp4"
        if exists(merged):
            return merged
    return None


def _is_probe_timeout(exc: BaseException) -> bool:
    """Признак того, что площадка не ответила вовремя."""
    return isinstance(exc, TimeoutError) or "не ответила вовремя" in str(exc)


def _drop_note(user: dict | None = None, role: str = "") -> str:
    """Строка про выдачу крупного файла ссылкой.

    Сказана прямо в разделе загрузки: без неё человек упирается в предел
    Telegram и решает, что бот больше ничего не умеет. Пусто, когда
    внешнего адреса нет — обещать несуществующее нельзя.
    """
    from .. import filedrop

    if not filedrop.enabled():
        return ""
    limit = f"до {filedrop.MAX_FILE_MB // 1024} ГБ на файл"
    if subscription.active(user or {}, role):
        return (f"<b>Крупнее предела:</b> отдаётся ссылкой, {limit}. "
                f"Ссылка живёт {filedrop.TTL_HOURS} ч.\n")
    return (f"<b>Крупнее предела:</b> по подписке отдаётся ссылкой, "
            f"{limit}. Ссылка живёт {filedrop.TTL_HOURS} ч.\n")


def _media_menu_text(user: dict | None = None, role: str = "") -> str:
    """Общий текст раздела загрузки для /media и кнопки меню."""
    limit = media.size_limit_mb(config.uses_local_api())
    server = "собственный Bot API Server" if config.uses_local_api() else "api.telegram.org"
    return (
        "🎬 <b>Загрузка видео</b>\n\n"
        "Пришлите ссылку — предложу выбрать качество и пришлю файл.\n\n"
        f"<b>Площадки:</b> {media.SUPPORTED_HINT}\n"
        f"<b>Предел отправки:</b> {limit} МБ ({server})\n"
        f"{_drop_note(user, role)}\n"
        "<i>Скачивайте только то, на что у вас есть право: правила площадок "
        "и авторские права никто не отменял.</i>"
    )


def _buy_unlimited_text() -> str:
    """Пояснение старой кнопки покупки отдельного безлимита."""
    return (
        "💳 <b>Подписка одна на бота</b>\n\nОна открывает новостные "
        "подборки по всем тематикам и полную версию видео ссылкой, "
        "если файл крупнее предела Telegram. Загрузка видео без "
        "дневного предела доступна всем бесплатно."
    )


def _payment_done_text() -> str:
    return (
        "✅ Загрузка видео доступна всем без дневного предела — "
        "отдельный безлимит больше не нужен.\n\n"
        "Подписка на бота открывает новостные подборки и ссылку на "
        "полную версию крупного видео: /subscription."
    )
