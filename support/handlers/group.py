"""Форум-группа: одна тема строго соответствует одному тикету."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from ..core import stt
from ..core.attachments import describe, from_message
from ..core.classify import KnowledgeBase
from ..core.config import Settings
from ..db.repo import (
    ActiveLimitReached, SpamLimitReached, SupportRepository, TicketClosed,
    UserBlocked, ticket_number,
)
from .common import deliver_export, notify_message, rating_keyboard, safe
from ..i18n import t


def _lang(user: Any, default: str = "ru") -> str:
    return getattr(user, "lang", default) or default


router = Router(name="support_group")


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("close"))
async def close_topic(message: Message, repo: SupportRepository, config: Settings) -> None:
    if message.chat.id != config.group_id or not message.message_thread_id:
        return
    user = await repo.get_or_create_user(message.from_user.id, superadmin_id=config.admin_id)
    ticket = await repo.by_topic(message.chat.id, message.message_thread_id, user.external_id)
    if ticket is None:
        await message.answer(t("not_found", _lang(user)), message_thread_id=message.message_thread_id)
        return
    ticket = await repo.close_ticket(ticket.id, user.external_id)
    await safe(message.answer(
        t("topic_closed", _lang(user), number=ticket_number(ticket)),
        message_thread_id=message.message_thread_id,
    ), where="подтверждение закрытия топика")
    await deliver_export(
        message.bot, repo, ticket, user.external_id, config.export_dir,
        message.chat.id, message.message_thread_id,
    )
    data = await repo.export_data(ticket.id, user.external_id)
    author_id = (data or {}).get("author", {}).get("external_id")
    author = await repo.get_user(author_id) if author_id and hasattr(repo, "get_user") else None
    if author_id:
        await safe(message.bot.send_message(
            author_id, t("closed", _lang(author), number=ticket_number(ticket)),
            reply_markup=rating_keyboard(ticket, _lang(author)),
        ), where="оценка после закрытия топика")
        await deliver_export(
            message.bot, repo, ticket, user.external_id, config.export_dir, author_id,
        )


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


@router.message(F.chat.type.in_({"group", "supergroup"}))
async def topic_dialogue(message: Message, repo: SupportRepository, config: Settings,
                         knowledge: KnowledgeBase) -> None:
    if not config.group_id or message.chat.id != config.group_id or not message.from_user:
        return
    attachment = from_message(message)
    text = await _incoming_text(message, getattr(message, "bot", None), config)
    if not text and attachment:
        text = describe(attachment)
    if not text or text.startswith("/"):
        return
    thread_id = message.message_thread_id
    user = await repo.get_or_create_user(
        message.from_user.id, message.from_user.username or "",
        (message.from_user.language_code or "ru")[:2], config.admin_id,
    )
    if user.blocked:
        await safe(message.answer(t("blocked", _lang(user)),
                                  message_thread_id=thread_id), where="блокировка в группе")
        return
    ticket = await repo.by_topic(message.chat.id, thread_id, user.external_id) if thread_id else None
    if ticket is None:
        # Существующий чужой топик не превращается в новый тикет и не раскрывается.
        if thread_id:
            existing = await repo.by_topic_any(message.chat.id, thread_id)
            if existing is not None:
                await safe(message.answer(t("not_found", _lang(user)), message_thread_id=thread_id),
                           where="чужой топик")
                return
        category = await knowledge.category(text)
        try:
            ticket = await repo.create_ticket(
                user.external_id, subject=text, category=category,
                group_id=config.group_id, thread_id=thread_id,
            )
        except UserBlocked:
            await safe(message.answer(t("blocked", _lang(user)),
                                      message_thread_id=thread_id), where="блокировка в группе")
            return
        except ActiveLimitReached:
            await safe(message.answer(t("topic_limit", _lang(user)),
                                      message_thread_id=thread_id), where="лимит тикетов в группе")
            return
        if not thread_id:
            topic = await safe(message.bot.create_forum_topic(
                chat_id=config.group_id, name=f"{ticket_number(ticket)} Поддержка",
            ), where="создание форум-топика")
            thread_id = getattr(topic, "message_thread_id", None)
            if thread_id:
                ticket = await repo.attach_topic(ticket.id, config.group_id, thread_id)
        # Первое сообщение уже сохранено как subject тикета — дублировать его
        # в новый топик нельзя, иначе пользователь видит текст дважды.
        await safe(message.bot.send_message(
            config.group_id, t("topic_created", _lang(user), number=ticket_number(ticket)),
            message_thread_id=thread_id,
        ), where="уведомление о новом обращении")
        return
    try:
        result = await repo.add_message(
            ticket.id, user.external_id, text,
            "attachment" if attachment and not (attachment.kind == "voice" and text != "[voice: voice.ogg]") else "text",
            attachment,
        )
    except (UserBlocked, SpamLimitReached):
        await safe(message.answer(t("topic_rejected", _lang(user)), message_thread_id=thread_id),
                   where="антиспам в группе")
        return
    except TicketClosed:
        await safe(message.answer(t("topic_ticket_closed", _lang(user)), message_thread_id=thread_id),
                   where="закрытый тикет в группе")
        return
    if result is not None:
        ticket, stored = result
        await notify_message(
            message.bot, repo, ticket, user, stored, config.group_id, mirror_group=False,
        )
