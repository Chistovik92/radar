"""Форматирование текста и клавиатур обработчиков загрузки медиа.

Чистые функции без сети и без Telegram: подписи к файлам, тексты
предложений подписки, кнопки выбора качества. Вынесены из
`radar/handlers/media.py` для офлайн-проверок; `media.py` ре-экспортирует
эти имена для совместимости импортов.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .. import config, i18n, media
from ..textutils import esc


def _size_mb(num_bytes: int) -> float:
    """Размер в мегабайтах для подписей к картинкам и файлам."""
    return num_bytes / 1024 / 1024


def _photo_caption(name: str, num_bytes: int) -> str:
    """Подпись картинки, отправляемой фотографией."""
    return f"🖼 {esc(name)}"


def _document_caption(name: str, num_bytes: int) -> str:
    """Подпись крупной картинки, отправляемой документом."""
    return (
        f"🖼 {esc(name)} · {_size_mb(num_bytes):.1f} МБ\n"
        f"<i>Крупные картинки Telegram принимает только "
        f"файлом, без предпросмотра.</i>"
    )


def _pick_quality_text(info: dict, limit_mb: int, lang: str) -> str:
    """Заголовок и пояснение к выбору качества после разбора ссылки."""
    lines = [media.describe(info), "",
             i18n.t("media.pick_quality", lang, "🎯 <b>Выберите качество:</b>")]
    if not config.uses_local_api():
        lines.append(
            i18n.t(
                "media.pick_note", lang,
                f"<i>Предел отправки — {limit_mb} МБ. Отмеченные ⚠️ варианты "
                "не поместятся.</i>",
            ).replace("{limit}", str(limit_mb))
        )
    return "\n".join(lines)


def _subscription_kb(back_token: str | None = None) -> InlineKeyboardMarkup:
    """Кнопка оформления подписки и возврат к выбору качества."""
    rows = [[InlineKeyboardButton(text="💳 Оформить подписку",
                                  callback_data="sub:menu")]]
    if back_token is not None:
        rows.append([InlineKeyboardButton(text="◀️ Выбрать другое качество",
                                          callback_data=f"med:back:{back_token}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _compression_back_kb(token: str,
                         rows: list[list[InlineKeyboardButton]] | None = None
                         ) -> InlineKeyboardMarkup:
    """Клавиатура предложения сжать / забрать по ссылке."""
    result = list(rows or [])
    result.append([InlineKeyboardButton(text="◀️ Выбрать другое качество",
                                        callback_data=f"med:back:{token}")])
    return InlineKeyboardMarkup(inline_keyboard=result)


def _buy_unlimited_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐️ К подписке", callback_data="sub:menu")],
    ])


def _subscription_prompt_text(chosen: media.Format, max_gb: int,
                              ttl_hours: int) -> str:
    """Предложение оформить подписку для полной версии по ссылке."""
    return (
        "⭐️ <b>Полная версия — по подписке</b>\n\n"
        f"Файл целиком, качеством {esc(chosen.label)}, ссылкой — "
        f"до {max_gb} ГБ на {ttl_hours} ч.\n\n"
        "Подписка открывает это и загрузку видео без дневного "
        "предела, и все тематики новостных подборок. Оповещения "
        "об опасности бесплатны всегда."
    )


def _oversize_subscription_text(max_gb: int, ttl_hours: int) -> str:
    """Объяснение: файл больше предела Telegram, ссылка по подписке."""
    return (
        "⚠️ <b>Файл больше предела Telegram.</b>\n\n"
        f"По подписке его можно забрать целиком — ссылкой до "
        f"{max_gb} ГБ на {ttl_hours} ч.\n\n"
        "Подписка открывает это и загрузку видео без дневного "
        "предела, и все тематики подборок."
    )


def _offer_link_text(drop: Any, title: str, url: str) -> str:
    """Текст сообщения с готовой ссылкой на крупный файл."""
    return "\n".join([
        f"📦 <b>{esc(title)}</b>",
        f"Размер: <b>{drop.size_mb:.0f} МБ</b> — больше предела "
        f"Telegram, поэтому файл отдан ссылкой.",
        "",
        f'<a href="{esc(url)}">⬇️ Скачать файл</a>',
        "",
        f"<i>Ссылка действует {drop.hours_left:.0f} ч, потом файл "
        f"удаляется с сервера.</i>",
    ])


def _transcode_start_text(height: int, spent: str) -> str:
    return (
        f"🗜 <b>Сжимаю до {height}p</b>\n"
        f"<i>Займёт {spent}. Оповещения при этом идут как обычно.</i>"
    )


def _transcode_progress_text(height: int, share: float, spent: str) -> str:
    return (
        f"🗜 <b>Сжимаю до {height}p</b> — {share * 100:.0f}%\n"
        f"<i>Всего {spent}. Оповещения при этом идут как обычно.</i>"
    )
