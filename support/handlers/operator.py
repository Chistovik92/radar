"""Команды операторов: очередь, ответы, SLA, экспорт, статистика и FAQ."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import html
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from ..core import roles
from ..core.attachments import describe, from_message
from ..core.classify import KnowledgeBase
from ..core.config import Settings
from ..db.repo import SupportRepository, TicketClosed, parse_number, ticket_number
from .common import deliver_export, notify_message, safe, ticket_line
from ..i18n import t


def _lang(user: Any, default: str = "ru") -> str:
    return getattr(user, "lang", default) or default


router = Router(name="support_operator")


async def _moderator(message: Message, repo: SupportRepository, config: Settings):
    user = await repo.get_or_create_user(
        message.from_user.id, message.from_user.username or "", superadmin_id=config.admin_id
    )
    if not roles.is_moderator(user.role):
        await message.answer(t("denied", _lang(user)))
        return None
    return user


def _argument(message: Message) -> str:
    parts = (message.text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) == 2 else ""


@router.message(F.chat.type == "private", Command("queue"))
async def queue(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if user:
        rows = await repo.list_tickets(user.external_id)
        await message.answer("\n".join(ticket_line(row) for row in rows) if rows else t("queue_empty", _lang(user)))


async def open_ticket_history(message: Message, repo: SupportRepository,
                              config: Settings, actor=None) -> bool:
    """Показывает оператору любой тикет по номеру с полной историей.

    Вызывается из клиентского `/open`, чтобы не перехватывать `/open` без
    аргумента: у пользователя он показывает активный тикет, у модератора с
    номером — всю переписку тикета без усечения до 20 сообщений.
    """
    if actor is None:
        actor = await repo.get_or_create_user(
            message.from_user.id, message.from_user.username or "",
            superadmin_id=config.admin_id,
        )
    if actor.blocked or not roles.is_moderator(actor.role):
        return False
    reference = _argument(message)
    ticket = await repo.get_ticket(reference, actor.external_id) if reference else None
    if ticket is None:
        return False
    history = await repo.history(ticket.id, actor.external_id)
    header = ticket_line(ticket)
    await message.answer(header + (("\n\n" + history) if history else ""))
    return True


@router.message(F.chat.type == "private", Command("reply"))
async def reply(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    argument = _argument(message)
    reference, _, text = argument.partition(" ")
    if not reference or not text.strip():
        await message.answer(t("reply_format", _lang(user)))
        return
    parsed = parse_number(reference)
    ticket_ref: str | int = parsed[1] if parsed else reference
    try:
        result = await repo.add_message(ticket_ref, user.external_id, text.strip())
    except TicketClosed:
        result = None
    if result is None:
        await message.answer(t("reply_not_found", _lang(user)))
        return
    ticket, stored = result
    await notify_message(message.bot, repo, ticket, user, stored, config.group_id)
    await message.answer(t("reply_added", _lang(user), number=ticket_number(ticket)))


@router.message(F.chat.type == "private", Command("draft"))
async def draft(message: Message, repo: SupportRepository, config: Settings,
                knowledge: KnowledgeBase) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    if knowledge.ai is None or not knowledge.ai.enabled:
        await message.answer("Gemini выключен: задайте SUPPORT_AI=1 и GEMINI_API_KEY.")
        return
    data = await repo.export_data(_argument(message), user.external_id)
    if data is None:
        await message.answer(t("not_found", _lang(user)))
        return
    questions = [row["body"] for row in (data or {}).get("messages", [])
                 if row["kind"] != "system" and row.get("sender", {})
                 and row["sender"].get("id") == (data or {}).get("ticket", {}).get("author_id")]
    answer = await knowledge.ai.ask(questions[-1] if questions else "") if questions else None
    await message.answer(
        "Черновик:\n" + html.escape(answer) if answer
        else "Gemini не дал ответ; используйте обычный /reply."
    )


@router.message(F.chat.type == "private", Command("priority"))
async def priority(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    reference, _, value = _argument(message).partition(" ")
    parsed = parse_number(reference)
    ticket = await repo.set_priority(parsed[1] if parsed else reference, user.external_id, value)
    await message.answer(
        t("priority_changed", _lang(user), number=ticket_number(ticket), priority=ticket.priority)
        if ticket else t("priority_format", _lang(user))
    )


@router.message(F.chat.type == "private", Command("export"))
async def export(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    reference = _argument(message)
    parsed = parse_number(reference)
    ticket = await repo.get_ticket(parsed[1] if parsed else reference, user.external_id)
    if ticket is None:
        await message.answer(t("not_found", _lang(user)))
        return
    path = await deliver_export(message.bot, repo, ticket, user.external_id, config.export_dir, message.chat.id)
    if path is None:
        await message.answer(t("export_failed", _lang(user)))


def _format_sla_report(report: dict[str, Any]) -> str:
    lines = ["Отчёт по SLA первого ответа:"]
    overdue = report.get("overdue", [])
    if overdue:
        lines.append(f"Просрочено ({len(overdue)}):")
        for row in overdue[:20]:
            lines.append(
                f"  {row['number']} · {row['category']} · {row['operator']} "
                f"· +{row['minutes_late']} мин · {row['priority']}"
            )
        if len(overdue) > 20:
            lines.append(f"  … и ещё {len(overdue) - 20}")
    else:
        lines.append("Просроченных нет.")
    for title, key in (("По операторам", "by_operator"), ("По категориям", "by_category")):
        lines.append(f"{title}:")
        for name, counts in sorted(report.get(key, {}).items()):
            lines.append(
                f"  {html.escape(str(name))}: всего {counts['total']}, "
                f"вовремя {counts['on_time']}, просрочено {counts['overdue']}"
            )
    return "\n".join(lines)


@router.message(F.chat.type == "private", Command("stats"))
async def stats(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    report = await repo.statistics(user.external_id)
    satisfaction = f"{report['satisfaction']}%" if report["satisfaction"] is not None else "нет оценок"
    lines = [
        f"Тикетов: {report['total']}",
        f"Статусы: {report['statuses']}",
        f"Оценки: 👍 {report['positive']}, 👎 {report['negative']} ({satisfaction})",
        f"SLA: вовремя {report['sla_on_time']}/{report['sla_responded']}, просрочено открытых {report['sla_overdue_open']}",
        f"По операторам: {html.escape(str(report['by_operator']))}",
        f"По категориям: {html.escape(str(report['by_category']))}",
        "",
        _format_sla_report(report.get("sla_report") or {}),
    ]
    await message.answer("\n".join(lines))


@router.message(F.chat.type == "private", Command("sla"))
async def sla_report_command(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    report = await repo.sla_report(user.external_id)
    if report is None:
        await message.answer("Недостаточно прав.")
        return
    await message.answer(_format_sla_report(report))


@router.message(F.chat.type == "private", Command("block"))
async def block_user(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    try:
        target = int(_argument(message))
    except ValueError:
        await message.answer(t("block_format", _lang(user)))
        return
    changed = await repo.set_blocked(user.external_id, target, True)
    await message.answer(t("blocked_done", _lang(user)) if changed else t("blocked_fail", _lang(user)))


@router.message(F.chat.type == "private", Command("unblock"))
async def unblock_user(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    try:
        target = int(_argument(message))
    except ValueError:
        await message.answer(t("unblock_format", _lang(user)))
        return
    changed = await repo.set_blocked(user.external_id, target, False)
    await message.answer(t("unblocked_done", _lang(user)) if changed else t("unblocked_fail", _lang(user)))


@router.message(F.chat.type == "private", Command("role"))
async def role(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await repo.get_or_create_user(message.from_user.id, superadmin_id=config.admin_id)
    reference, _, value = _argument(message).partition(" ")
    try:
        target = int(reference)
    except ValueError:
        target = 0
    changed = await repo.set_role(user.external_id, target, value)
    await message.answer("Роль изменена." if changed else "Нельзя назначить эту роль. /role ID moderator")


@router.message(F.chat.type == "private", Command("faq_add"))
async def faq_add(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if not user:
        return
    keyword, separator, answer = _argument(message).partition("|")
    changed = bool(separator) and await repo.set_faq(user.external_id, keyword, answer)
    await message.answer("FAQ сохранён." if changed else "Формат: /faq_add ключевое слово | ответ")


@router.message(F.chat.type == "private", Command("faq_del"))
async def faq_del(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await _moderator(message, repo, config)
    if user:
        changed = await repo.delete_faq(user.external_id, _argument(message))
        await message.answer("Удалено." if changed else "Запись не найдена или недостаточно прав.")


@router.message(F.chat.type == "private", Command("delete_ticket"))
async def delete_ticket(message: Message, repo: SupportRepository, config: Settings) -> None:
    user = await repo.get_or_create_user(message.from_user.id, superadmin_id=config.admin_id)
    reference = _argument(message)
    parsed = parse_number(reference)
    changed = await repo.delete_ticket(parsed[1] if parsed else reference, user.external_id)
    await message.answer("Тикет удалён; номер не будет переиспользован." if changed else "Нужна роль admin и существующий номер.")
