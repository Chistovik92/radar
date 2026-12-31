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

from radar import roles, storage, support_store

log = logging.getLogger("radar.support_notifier")

META_KEY = support_store.META_KEY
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
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.warning("Ошибка опроса support.db для уведомлений", exc_info=True)
        await asyncio.sleep(POLL_INTERVAL)
