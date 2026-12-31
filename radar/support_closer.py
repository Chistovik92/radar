# -*- coding: utf-8 -*-
"""Оповещения о закрытии тикетов поддержки (6.1.9).

Все три пути закрытия тикета — панель «Радар», бот поддержки
(личный чат / форум-топик) и сам пользователь через /close — пишут
в ``ticket_messages`` системную запись ``тикет закрыт пользователем id …``.

Раньше такие записи игнорировались: в чате бота поддержки не приходило
сообщение о закрытии, а основной бот не уведомлял модераторов и выше.
Наблюдатель читает новые записи по отдельному курсору в ``meta`` и:
* рассылает «Решено: тикет … закрыт» всем модераторам и выше из основной
  базы через ``radar.tg.send_html`` (основной бот «Радар»);
* отправляет автору тикета уведомление о закрытии из основного бота
  (если у автора есть чат с «Радаром»), чтобы закрытие было видно и тому,
  кто открыл обращение;
* отправляет подтверждение в чат бота поддержки (заявителю), если тот
  не является автором закрытия.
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

log = logging.getLogger("radar.support_closer")

CLOSE_META_KEY = "radar_support_close_notified"
POLL_INTERVAL = 5.0
CLOSE_PREFIX = "тикет закрыт пользователем id "


def close_text(number: str, subject: str = "") -> str:
    """Текст уведомления о закрытии тикета для модераторов основного бота."""
    head = f"✅ <b>Решено: тикет закрыт</b> <code>{html.escape(number)}</code>"
    if subject:
        head += f"\nТема: {html.escape(subject[:120])}"
    return head + "\n\n<i>Открыть раздел «Поддержка» в панели для деталей.</i>"


def author_close_text(number: str) -> str:
    """Уведомление автору обращения из основного бота «Радар»."""
    return (
        f"✅ <b>Ваше обращение закрыто</b> <code>{html.escape(number)}</code>\n"
        "<i>Если вопрос остался — создайте новое обращение в поддержке.</i>"
    )


def support_chat_text(number: str) -> str:
    """Подтверждение в чате бота поддержки, где ведётся диалог по тикету."""
    return f"✅ <b>Решено: тикет закрыт</b> <code>{html.escape(number)}</code>"


async def _meta(repo) -> dict:
    async with support_store.engine().begin() as active:
        row = (await active.execute(
            support_store.select(support_store.meta)
            .where(support_store.meta.c.key == CLOSE_META_KEY)
        )).mappings().first()
    return dict(row["value"]) if row and isinstance(row["value"], dict) else {}


async def _save_meta(repo, value: dict) -> None:
    async with support_store.engine().begin() as active:
        row = (await active.execute(
            support_store.select(support_store.meta)
            .where(support_store.meta.c.key == CLOSE_META_KEY)
        )).mappings().first()
        if row:
            await active.execute(
                support_store.meta.update()
                .where(support_store.meta.c.key == CLOSE_META_KEY)
                .values(value=value)
            )
        else:
            await active.execute(
                support_store.meta.insert().values(key=CLOSE_META_KEY, value=value)
            )


async def _close_records(repo, after_id: int) -> list[dict]:
    async with support_store.engine().begin() as active:
        rows = (await active.execute(
            support_store.select(support_store.messages, support_store.tickets)
            .select_from(support_store.messages.join(
                support_store.tickets,
                support_store.messages.c.ticket_id == support_store.tickets.c.id,
            ))
            .where(
                support_store.messages.c.id > after_id,
                support_store.messages.c.kind.in_(("close", "system")),
                support_store.messages.c.body.startswith(CLOSE_PREFIX),
            )
            .order_by(support_store.messages.c.id)
            .limit(50)
        )).mappings().all()
    result = []
    for row in rows:
        message = {key: row[key] for key in support_store.messages.c.keys()}
        ticket = {key: row[key] for key in support_store.tickets.c.keys()}
        try:
            actor_id = int(str(message.get("body") or "").split()[-1])
        except (IndexError, ValueError):
            actor_id = 0
        result.append({"message": message, "ticket": ticket, "actor_id": actor_id})
    return result


def _staff_ids() -> list[str]:
    return [
        uid for uid, user in list(storage.users().items())
        if roles.is_moderator(user.get("role")) and not user.get("blocked")
        and str(uid).isdigit()
    ]


async def _author_external_id(ticket: dict) -> int | None:
    async with support_store.engine().begin() as active:
        row = (await active.execute(
            support_store.select(support_store.users.c.external_id)
            .where(support_store.users.c.id == ticket["author_id"])
        )).scalar()
        return int(row) if row else None


async def _support_bot_send(bot, target: int, text: str) -> bool:
    from aiogram import Bot
    from aiogram.client.default import DefaultBotProperties
    from aiogram.enums import ParseMode
    import os

    token = os.getenv("SUPPORT_BOT_TOKEN") or ""
    if not token:
        return False
    own = isinstance(bot, Bot)
    client = bot if own else Bot(token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        await client.send_message(target, text)
        return True
    except Exception:  # noqa: BLE001 — один получатель не роняет рассылку
        log.warning("Не удалось доставить закрытие в чат бота поддержки %s", target,
                    exc_info=True)
        return False
    finally:
        if not own:
            await client.session.close()


async def poll_closes(repo, send=None, support_send=None) -> int:
    """Один проход: разослать уведомления о всех новых закрытиях тикетов."""
    if send is None:
        from radar.tg import send_html as send
    if support_send is None:
        support_send = _support_bot_send

    state = await _meta(repo)
    if "last_id" not in state:
        async with support_store.engine().begin() as active:
            initial = (await active.execute(
                support_store.select(support_store.messages.c.id)
                .order_by(support_store.messages.c.id.desc()).limit(1)
            )).scalar() or 0
        await _save_meta(repo, {"last_id": initial})
        return 0
    last = int(state["last_id"])
    records = await _close_records(repo, last)
    if not records:
        return 0
    staff = _staff_ids()
    sent = 0
    for item in records:
        message, ticket = item["message"], item["ticket"]
        last = max(last, int(message["id"]))
        number = support_store.ticket_number(ticket)
        author_id = await _author_external_id(ticket)
        # 1. Всем модераторам и выше — из основного бота «Радар».
        for uid in dict.fromkeys(staff):
            try:
                if await send(uid, close_text(number, ticket.get("subject") or "")):
                    sent += 1
            except Exception:  # noqa: BLE001 — один адресат не роняет рассылку
                log.warning("Не удалось уведомить %s о закрытии тикета %s",
                            uid, number, exc_info=True)
        # 2. Автору, открывшему обращение, — из основного бота «Радар».
        if author_id and str(author_id) not in staff and item["actor_id"] != author_id:
            try:
                if await send(str(author_id), author_close_text(number)):
                    sent += 1
            except Exception:  # noqa: BLE001
                log.warning("Не удалось уведомить автора %s о закрытии %s",
                            author_id, number, exc_info=True)
        # 3. В чат бота поддержки — подтверждение о закрытии по тикету.
        if support_send is not None and author_id and item["actor_id"] != author_id:
            if await support_send(author_id, support_chat_text(number)):
                sent += 1
        await asyncio.sleep(0.05)
    await _save_meta(repo, {"last_id": last})
    return sent


async def run() -> None:
    """Фоновый цикл; молчит, если слой поддержки не сконфигурирован."""
    if not support_store.available():
        return
    try:
        await support_store.ensure_schema()
        repo = support_store
    except Exception:  # noqa: BLE001
        log.warning("Наблюдатель закрытий не запущен: база недоступна", exc_info=True)
        return
    while True:
        try:
            await poll_closes(repo)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.warning("Ошибка опроса support.db о закрытиях", exc_info=True)
        await asyncio.sleep(POLL_INTERVAL)
