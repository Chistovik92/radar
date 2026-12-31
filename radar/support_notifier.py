"""Оповещения основного бота о новых обращениях в поддержку (6.1.2, фикс 6.1.3).

Бот поддержки живёт в отдельном контейнере с собственной базой ``support.db``
и своим токеном. Модераторы и выше в основной базе ``radar`` не получают
известий от него (у них нет чата с этим ботом). Дополнительный наблюдатель
читает ``support.db`` в WAL-режиме через ``radar.support_store`` и рассылает
уведомления через основной бот (``radar.tg.send_html``) всем модераторам и выше.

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
from typing import Any

from radar import roles, storage, support_store

log = logging.getLogger("radar.support_notifier")

META_KEY = "radar_support_notified_message"
PANEL_DELIVERY_KEY = "radar_support_panel_delivery"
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
    return await repo.last_notified_id()


async def _save_last_id(repo, value: int) -> None:
    await repo.save_notified_id(value)


async def _unnotified(repo, after_id: int) -> list[tuple[object, object]]:
    """Сообщения от заявителей, пришедшие после ``after_id``."""
    from types import SimpleNamespace

    rows = await repo.unnotified_messages(after_id)
    return [
        (SimpleNamespace(**item["message"]), SimpleNamespace(**item["ticket"]))
        for item in rows
    ]


async def _panel_meta(repo) -> dict[str, Any]:
    async with support_store.engine().begin() as active:
        row = (await active.execute(
            support_store.select(support_store.meta)
            .where(support_store.meta.c.key == PANEL_DELIVERY_KEY)
        )).mappings().first()
    return dict(row["value"]) if row and isinstance(row["value"], dict) else {}


async def _save_panel_meta(repo, value: dict[str, Any]) -> None:
    async with support_store.engine().begin() as active:
        row = (await active.execute(
            support_store.select(support_store.meta)
            .where(support_store.meta.c.key == PANEL_DELIVERY_KEY)
        )).mappings().first()
        if row:
            await active.execute(
                support_store.meta.update()
                .where(support_store.meta.c.key == PANEL_DELIVERY_KEY)
                .values(value=value)
            )
        else:
            await active.execute(
                support_store.meta.insert().values(key=PANEL_DELIVERY_KEY, value=value)
            )


async def _panel_replies(repo, after_id: int) -> list[dict[str, Any]]:
    """Системные ответы панели, которые ещё не доставлены в бот поддержки."""
    async with support_store.engine().begin() as active:
        rows = (await active.execute(
            support_store.select(support_store.messages, support_store.tickets)
            .select_from(support_store.messages.join(
                support_store.tickets,
                support_store.messages.c.ticket_id == support_store.tickets.c.id,
            ))
            .where(
                support_store.messages.c.id > after_id,
                support_store.messages.c.kind == "system",
                support_store.messages.c.body != "",
            )
            .order_by(support_store.messages.c.id)
            .limit(50)
        )).mappings().all()
    result = []
    for row in rows:
        message = {key: row[key] for key in support_store.messages.c.keys()}
        ticket = {key: row[key] for key in support_store.tickets.c.keys()}
        body = " ".join(str(message.get("body") or "").split())
        if body.startswith("тикет закрыт пользователем id "):
            continue  # закрытие уже отправляется ботом поддержки
        result.append({"message": message, "ticket": ticket, "body": body})
    return result


async def deliver_panel_replies(repo=None, send=None) -> int:
    """Доставляет системные ответы панели в чат бота поддержки по тикету.

    Бот поддержки не видит сообщения с ``sender_id=NULL`` (его
    ``pending_deliveries`` работает только с ответами операторов), поэтому
    доставку берёт на себя основной бот: он знает Telegram ID модераторов
    и может писать в личный чат с ботом поддержки, где ведётся диалог по
    тикету. Ведёт курсор по ``ticket_messages.id`` в ``meta`` support-базы.
    """
    repo = repo or support_store
    if send is None:
        from radar.tg import send_html as send

    state = await _panel_meta(repo)
    if "last_id" not in state:
        async with support_store.engine().begin() as active:
            initial = (await active.execute(
                support_store.select(support_store.messages.c.id)
                .order_by(support_store.messages.c.id.desc()).limit(1)
            )).scalar() or 0
        await _save_panel_meta(repo, {"last_id": initial})
        return 0
    last = int(state["last_id"])
    rows = await _panel_replies(repo, last)
    if not rows:
        return 0
    recipients = recipient_ids()
    sent = 0
    for item in rows:
        message = item["message"]
        ticket = item["ticket"]
        last = max(last, int(message["id"]))
        body = item["body"][:MAX_BODY] + ("…" if len(item["body"]) > MAX_BODY else "")
        text = (
            f"✅ <b>Системный ответ по тикету</b> "
            f"<code>{html.escape(support_store.ticket_number(ticket))}</code>\n"
            f"{html.escape(body)}"
        )
        for uid in recipients:
            try:
                if await send(uid, text):
                    sent += 1
            except Exception:  # noqa: BLE001 — один адресат не роняет рассылку
                log.warning("Не удалось доставить системный ответ модератору %s", uid,
                            exc_info=True)
        await asyncio.sleep(0.05)
    await _save_panel_meta(repo, {"last_id": last})
    return sent


async def poll_once(repo, send=None) -> int:
    """Один проход: разослать новые обращения модераторам. Возвращает число."""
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
        message = notification_text(support_store.ticket_number(ticket),
                                    ticket.subject or "", body)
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
    if not support_store.available():
        return
    try:
        await support_store.ensure_schema()
        repo = support_store
    except Exception:  # noqa: BLE001
        log.warning("Наблюдатель поддержки не запущен: база недоступна", exc_info=True)
        return
    while True:
        try:
            await poll_once(repo)
            await deliver_panel_replies(repo)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.warning("Ошибка опроса support.db для уведомлений", exc_info=True)
        await asyncio.sleep(POLL_INTERVAL)
