"""Личный чат: создание, переписка, вложения, закрытие и оценка."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from typing import Any

import html

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from ..core import roles
from ..core import stt
from ..core.attachments import describe, from_message
from ..core import roles
from ..core.classify import KnowledgeBase, classify
from ..core.config import Settings
from ..db.models import Ticket
from ..db.repo import (
    ActiveLimitReached, MAX_ACTIVE_TICKETS, SpamLimitReached, SupportRepository,
    TicketClosed, UserBlocked, ticket_number,
)
from ..i18n import t

from .common import (
    deliver_export, new_ticket_keyboard, notify_message, rating_keyboard, safe, ticket_line,
)
from . import operator


def _lang(user: Any, default: str = "ru") -> str:
    return getattr(user, "lang", default) or default

router = Router(name="support_client")


async def _user(repo: SupportRepository, message: Message, config: Settings):
    return await repo.get_or_create_user(
        message.from_user.id, message.from_user.username or "",
        (message.from_user.language_code or "ru")[:2], config.admin_id,
    )


@router.message(F.chat.type == "private", CommandStart())
async def start(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _user(repo, message, config)
    await message.answer(t("start", _lang(user)), reply_markup=new_ticket_keyboard())


async def create(message: Message, repo: SupportRepository, config: Settings, actor=None) -> Ticket:
    if actor is None:
        user = await _user(repo, message, config)
    else:
        user = await repo.get_or_create_user(
            actor.id, actor.username or "", (actor.language_code or "ru")[:2], config.admin_id,
        )
    try:
        ticket = await repo.create_ticket(user.external_id)
    except UserBlocked:
        await message.answer(t("blocked", _lang(user)))
        return None
    except ActiveLimitReached:
        await message.answer(t("limit", _lang(user), limit=MAX_ACTIVE_TICKETS))
        return None
    await message.answer(t("created", _lang(user), number=ticket_number(ticket)))
    return ticket


@router.message(F.chat.type == "private", Command("support"))
async def support(message: Message, repo: SupportRepository, config: Settings) -> None:
    await create(message, repo, config)


@router.callback_query(F.data == "support:new")
async def support_callback(query: CallbackQuery, repo: SupportRepository, config: Settings) -> None:
    await query.answer()
    if query.message and query.message.chat.type == "private":
        await create(query.message, repo, config, actor=query.from_user)


@router.message(F.chat.type == "private", Command("tickets"))
async def tickets(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _user(repo, message, config)
    rows = await repo.list_tickets(user.external_id, include_closed=True)
    await message.answer("\n".join(ticket_line(row) for row in rows) if rows else t("no_tickets", _lang(user)))


@router.message(F.chat.type == "private", Command("open"))
async def open_ticket(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _user(repo, message, config)
    if user.blocked:
        await message.answer(t("blocked", _lang(user)))
        return
    if await operator.open_ticket_history(message, repo, config, actor=user):
        return
    parts = (message.text or "").split(maxsplit=1)
    ticket = await repo.set_active(parts[1], user.external_id) if len(parts) == 2 else None
    if ticket is None:
        await message.answer(t("not_found", _lang(user)))
        return
    data = await repo.export_data(ticket.id, user.external_id)
    history = "\n".join(
        html.escape(item["body"])
        for item in (data or {}).get("messages", [])[-20:] if item["body"]
    )
    await message.answer(ticket_line(ticket) + (("\n\n" + history) if history else ""))


@router.message(F.chat.type == "private", Command("close"))
async def close_ticket(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _user(repo, message, config)
    parts = (message.text or "").split(maxsplit=1)
    ticket = await repo.active_ticket(user.external_id) if len(parts) == 1 else await repo.get_ticket(parts[1], user.external_id)
    if ticket is None:
        await message.answer(t("not_found", _lang(user)))
        return
    if not roles.is_moderator(user.role) and ticket.author_id != user.id:
        await message.answer(t("not_found", _lang(user)))
        return
    ticket = await repo.close_ticket(ticket.id, user.external_id)
    await message.answer(t("closed", _lang(user), number=ticket_number(ticket)), reply_markup=rating_keyboard(ticket, _lang(user)))
    await deliver_export(message.bot, repo, ticket, user.external_id, config.export_dir, message.chat.id)
    data = await repo.export_data(ticket.id, user.external_id)
    author_id = (data or {}).get("author", {}).get("external_id")
    author = await repo.get_user(author_id) if author_id and hasattr(repo, "get_user") else None
    if author_id and author_id != user.external_id:
        await safe(message.bot.send_message(
            author_id, t("closed", _lang(author), number=ticket_number(ticket)),
            reply_markup=rating_keyboard(ticket, _lang(author)),
        ), where="уведомление автора о закрытии")
        await deliver_export(message.bot, repo, ticket, user.external_id, config.export_dir, author_id)
    if ticket.group_id and ticket.thread_id:
        await safe(message.bot.send_message(
            ticket.group_id, t("topic_closed", _lang(user), number=ticket_number(ticket)),
            message_thread_id=ticket.thread_id,
        ), where="закрытие топика")


@router.callback_query(F.data.startswith("support:rate:"))
async def rate(query: CallbackQuery, repo: SupportRepository) -> None:
    user = await repo.get_user(query.from_user.id)
    lang = _lang(user) if user else "ru"
    try:
        _, _, raw_id, raw_rating = (query.data or "").split(":")
        reference, rating = int(raw_id), int(raw_rating)
    except (ValueError, TypeError):
        await query.answer(t("bad_rating", lang), show_alert=True)
        return
    accepted = await repo.rate_ticket(reference, query.from_user.id, rating)
    await query.answer(
        t("rate_thanks", lang) if accepted else t("rate_denied", lang),
        show_alert=not accepted,
    )
    if accepted and query.message:
        await safe(query.message.edit_reply_markup(reply_markup=None))


async def _incoming_text(message: Message, bot: Any, config: Settings) -> str:
    """Текст входящего сообщения: обычный текст, подпись или расшифровка голоса."""
    if getattr(message, "voice", None) and config.stt_api_url and config.stt_api_key:
        transcript = await stt.transcribe(
            bot, message.voice.file_id, config.stt_api_url,
            config.stt_api_key, config.stt_model,
        )
        if transcript:
            return transcript
    return (message.text or message.caption or "").strip()


@router.message(F.chat.type == "private")
async def dialogue(message: Message, repo: SupportRepository, config: Settings,
                   knowledge: KnowledgeBase) -> None:
    user = await _user(repo, message, config)
    if user.blocked:
        await message.answer(t("blocked", _lang(user)))
        return
    ticket = await repo.active_ticket(user.external_id)
    raw_text = await _incoming_text(message, getattr(message, "bot", None), config)
    if ticket is None or ticket.status == "closed":
        text = raw_text or ""
        answer = await knowledge.answer(text, await repo.faq_entries())
        if answer:
            await message.answer(
                html.escape(answer) + "\n\n" + t("faq_hint", _lang(user)),
                reply_markup=new_ticket_keyboard(_lang(user)),
            )
        else:
            await message.answer(t("create_hint", _lang(user)))
        return
    attachment = from_message(message)
    raw_text = await _incoming_text(message, getattr(message, "bot", None), config)
    text = describe(attachment) if attachment else raw_text
    # Голосовое сохраняем текстом расшифровки, а не служебным "[voice: voice.ogg]":
    # оператор в панели и уведомлениях должен видеть сказанное.
    if attachment and attachment.kind == "voice" and raw_text:
        text = raw_text
    if not text:
        return
    try:
        result = await repo.add_message(
            ticket.id, user.external_id, text,
            "attachment" if attachment and not (attachment.kind == "voice" and raw_text) else "text",
            attachment,
        )
    except UserBlocked:
        await message.answer(t("blocked", _lang(user)))
        return
    except SpamLimitReached:
        await message.answer(t("spam", _lang(user)))
        return
    except TicketClosed:
        await message.answer(t("topic_ticket_closed_ru", _lang(user)))
        return
    if result is None:
        await message.answer(t("not_found", _lang(user)))
        return
    ticket, stored = result
    await notify_message(message.bot, repo, ticket, user, stored, config.group_id)
