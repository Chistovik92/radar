"""Оповещения основного бота о новых обращениях в поддержку (6.1.2).

Бот поддержки живёт в отдельном контейнере с собственной базой ``support.db``
и своим токеном. Модераторы и выше в основной базе ``radar`` не получают
известий от него (у них нет чата с этим ботом). Дополнительный наблюдатель
читает ``support.db`` в WAL-режиме и рассылает уведомления через основной
бот (``radar.tg.send_html``) всем модераторам и выше.

Последний увиденный ``ticket_messages.id`` хранится в ``meta`` support-базы:
это переживает перезапуск и не требует отдельной таблицы в radar-базе.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import html
import logging

from sqlalchemy import select

from radar import roles, storage

log = logging.getLogger("radar.support_notifier")

META_KEY = "radar_support_notified_message"
POLL_INTERVAL = 5.0
MAX_BODY = 400


def text_of(row) -> str:
    """Текст уведомления для одного сообщения заявителя."""
    body = " ".join(str(getattr(row, "body", "") or "").split())
    if not body:
        name = str(getattr(row, "attachment_name", "") or "")
        if not name:
            return ""
        body = f"📎 {name}"
    return body[:MAX_BODY] + ("…" if len(body) > MAX_BODY else "")


def notification_text(number: str, subject: str, body: str) -> str:
    return (
        "📨 <b>Обращение в поддержку</b>\n"
        f"Тикет: <code>{html.escape(number)}</code>\n"
        f"Тема: {html.escape(subject[:120] or 'Без темы')}\n\n"
        f"{html.escape(body)}\n\n"
        "<i>Ответить можно в панели → «Поддержка».</i>"
    )


def recipient_ids() -> list[str]:
    """Модератор и выше из основной базы, не заблокированные."""
    return [
        uid for uid, user in list(storage.users().items())
        if roles.is_moderator(user.get("role")) and not user.get("blocked")
        and str(uid).isdigit()
    ]


async def _last_id(repo) -> int:
    from support.db.models import Meta

    async with repo.db.session() as active:
        row = await active.get(Meta, META_KEY)
        return int((row.value or {}).get("last_id", 0)) if row else 0


async def _save_last_id(repo, value: int) -> None:
    from support.db.models import Meta

    async with repo.db.session() as active:
        row = await active.get(Meta, META_KEY)
        if row is None:
            active.add(Meta(key=META_KEY, value={"last_id": value}))
        else:
            row.value = {"last_id": value}


async def _unnotified(repo, after_id: int) -> list[tuple[object, object]]:
    """Сообщения от заявителей, пришедшие после ``after_id``.

    Первое сообщение новых тикетов часто пишется в тот же момент, что и сам
    тикет, поэтому уведомление привязано к сообщению, а не к create_ticket.
    Пропускаем системные записи и ответы операторов (sender != author).
    """
    from sqlalchemy.orm import selectinload
    from support.db.models import TicketMessage

    async with repo.db.session() as active:
        rows = (await active.scalars(
            select(TicketMessage)
            .where(TicketMessage.id > after_id, TicketMessage.kind != "system")
            .options(selectinload(TicketMessage.ticket))
            .order_by(TicketMessage.id)
            .limit(50)
        )).all()
        result = []
        for row in rows:
            ticket = row.ticket
            if ticket is not None and row.sender_id == ticket.author_id:
                result.append((row, ticket))
        return result


async def poll_once(repo, send=None) -> int:
    """Один проход: разослать новые обращения модераторам. Возвращает число."""
    from support.db.repo import ticket_number

    if send is None:
        from radar.tg import send_html as send

    last = await _last_id(repo)
    rows = await _unnotified(repo, last)
    if not rows:
        return 0
    recipients = recipient_ids()
    sent = 0
    for row, ticket in rows:
        last = max(last, int(row.id))
        body = text_of(row)
        if not body or not recipients:
            continue
        message = notification_text(ticket_number(ticket), ticket.subject or "", body)
        for uid in recipients:
            try:
                if await send(uid, message):
                    sent += 1
            except Exception:  # noqa: BLE001 — один адресат не роняет рассылку
                log.warning("Не удалось уведомить модератора %s о тикете", uid,
                            exc_info=True)
        await asyncio.sleep(0.05)
    await _save_last_id(repo, last)
    return sent


async def run() -> None:
    """Фоновый цикл; молчит, если слой поддержки не сконфигурирован."""
    from radar.web import support_tickets

    if not support_tickets.available():
        return
    try:
        repo = await support_tickets._repo()
    except Exception:  # noqa: BLE001
        log.warning("Наблюдатель поддержки не запущен: база недоступна", exc_info=True)
        return
    while True:
        try:
            await poll_once(repo)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.warning("Ошибка опроса support.db для уведомлений", exc_info=True)
        await asyncio.sleep(POLL_INTERVAL)
