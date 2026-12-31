"""Общие Telegram-операции с устойчивостью к сетевым ошибкам."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import html
import logging
import os
from typing import Any

from aiogram import Bot
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup

from ..core import roles
from ..core.export import save_dialogue
from ..db.models import Ticket, TicketMessage, User
from ..db.repo import SupportRepository, ticket_number
from ..i18n import t


def _lang(user: Any, default: str = "ru") -> str:
    return getattr(user, "lang", default) or default

log = logging.getLogger("support.telegram")


def rating_keyboard(ticket: Ticket, lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="👍", callback_data=f"support:rate:{ticket.id}:1"),
        InlineKeyboardButton(text="👎", callback_data=f"support:rate:{ticket.id}:-1"),
    ]])


def new_ticket_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=t("faq_button", lang), callback_data="support:new")
    ]])


async def safe(coro, *, where: str = "Telegram") -> Any:
    try:
        return await coro
    except Exception as exc:  # noqa: BLE001 — ошибка доставки не отменяет запись тикета
        log.warning("%s: %s", where, exc)
        return None


def ticket_line(ticket: Ticket) -> str:
    return (f"{ticket_number(ticket)} · {ticket.status} · {ticket.priority} · "
            f"{html.escape(ticket.subject or 'Без темы')}")


async def ensure_group_topic(bot: Bot, repo: SupportRepository, ticket: Ticket,
                             group_id: int) -> Ticket:
    if not group_id or ticket.group_id == group_id and ticket.thread_id:
        return ticket
    topic = await safe(bot.create_forum_topic(
        chat_id=group_id, name=f"{ticket_number(ticket)} {ticket.subject or 'Поддержка'}"[:128]
    ), where="создание форум-топика")
    thread_id = getattr(topic, "message_thread_id", None)
    if thread_id:
        attached = await repo.attach_topic(ticket.id, group_id, thread_id)
        return attached or ticket
    return ticket


async def send_attachment(bot: Bot, chat_id: int, message: TicketMessage,
                          thread_id: int | None = None, caption: str = "") -> Any:
    kwargs: dict[str, Any] = {"chat_id": chat_id, "caption": caption[:1024]}
    if thread_id:
        kwargs["message_thread_id"] = thread_id
    file_id = message.attachment_file_id
    methods = {
        "photo": bot.send_photo, "video": bot.send_video, "animation": bot.send_animation,
        "audio": bot.send_audio, "voice": bot.send_voice, "video_note": bot.send_video_note,
        "sticker": bot.send_sticker,
    }
    method = methods.get(message.attachment_type, bot.send_document)
    parameter = "sticker" if message.attachment_type == "sticker" else (
        "photo" if message.attachment_type == "photo" else
        "video_note" if message.attachment_type == "video_note" else
        message.attachment_type if message.attachment_type in {"video", "animation", "audio", "voice"} else "document"
    )
    if message.attachment_type in {"video_note", "sticker"}:
        kwargs.pop("caption", None)
    return await safe(method(**{parameter: file_id}, **kwargs), where="пересылка вложения")


async def notify_message(bot: Bot, repo: SupportRepository, ticket: Ticket,
                         sender: User, message: TicketMessage, group_id: int,
                         mirror_group: bool = True) -> None:
    """Доставляет копию другой стороне, сохраняя исходный ticket в БД."""
    from_support_bot = message.sender_id == sender.id
    operator = roles.is_moderator(sender.role) and sender.id != ticket.author_id
    targets: list[int] = []
    if operator:
        data = await repo.export_data(ticket.id, sender.external_id)
        author_external = (data or {}).get("author", {}).get("external_id")
        if author_external and author_external != sender.external_id:
            targets.append(author_external)
    elif from_support_bot:
        # Сообщение уже пришло от автора в личный чат / топик бота поддержки:
        # возвращать его тому же отправителю и дублировать другим модераторам
        # не нужно (уведомления о новых обращениях рассылает основной бот).
        targets = []
    else:
        # Ответ панели может прийти в тикет, открытый тем же оператором:
        # доставляем его в личный чат с ботом поддержки, иначе ответ
        # останется только в базе и в панели.
        targets.append(sender.external_id)
        data = await repo.export_data(ticket.id, sender.external_id)
        assignee = (data or {}).get("assignee") or {}
        if assignee.get("external_id") and assignee["external_id"] != sender.external_id:
            targets.append(assignee["external_id"])
    text = html.escape(message.body or "")
    # Копия в личный чат с ботом поддержки нужна только для ответов из панели.
    # Сообщение, пришедшее из этого же чата, уже видно автору — дубликат
    # появлялся из-за SSL-ошибки в ответе aiogram, после которой обработчик
    # всё равно доходил до notify_message.
    for target in dict.fromkeys(targets):
        if message.kind == "attachment":
            await send_attachment(bot, target, message, caption=text)
        elif text:
            await safe(bot.send_message(target, f"{ticket_number(ticket)}\n{text}"), where="ответ клиенту")
    if not mirror_group:
        return
    # Копия в форум-топик нужна только для ответов из панели: сообщения из
    # группы уже видны в этом топике, повторная отправка даёт дубликат.
    # Уведомление о закрытии (6.1.9) доставляется наблюдателем основного
    # бота, поэтому его не дублируем здесь.
    if not from_support_bot and (ticket.group_id and ticket.thread_id):
        if message.kind == "attachment":
            await send_attachment(bot, ticket.group_id, message, ticket.thread_id, text)
        elif text:
            await safe(bot.send_message(
                ticket.group_id, text, message_thread_id=ticket.thread_id
            ), where="сообщение в топик")
    # Уведомление о закрытии (6.1.9) приходит в чат бота поддержки из
    # наблюдателя основного бота; не дублируем его здесь.
    if not from_support_bot and group_id and message.kind not in ("close", "system"):
        ticket = await ensure_group_topic(bot, repo, ticket, group_id)
        if ticket.group_id and ticket.thread_id:
            if message.kind == "attachment":
                await send_attachment(bot, ticket.group_id, message, ticket.thread_id, text)
            elif text:
                await safe(bot.send_message(
                    ticket.group_id, text, message_thread_id=ticket.thread_id
                ), where="первое сообщение в топик")


async def deliver_export(bot: Bot, repo: SupportRepository, ticket: Ticket,
                         actor_external_id: int, export_dir: str, chat_id: int,
                         thread_id: int | None = None) -> str | None:
    data = await repo.export_data(ticket.id, actor_external_id)
    if data is None:
        return None
    path = save_dialogue(data, export_dir)
    with open(path, "rb") as handle:
        payload = handle.read()
    document = BufferedInputFile(payload, filename=os.path.basename(path))
    kwargs = {"message_thread_id": thread_id} if thread_id else {}
    author_id = (data or {}).get("author", {}).get("external_id")
    author = await repo.get_user(author_id) if author_id and hasattr(repo, "get_user") else None
    caption = ticket_number(ticket) if _lang(author) == "ru" else (
        t("topic_created", "en", number=ticket_number(ticket))
    )
    await safe(bot.send_document(
        chat_id, document, caption=caption, **kwargs
    ), where="TXT-экспорт")
    return path
