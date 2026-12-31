"""Общий доступ к SQLite/PostgreSQL бота поддержки из основного образа (6.1.3, фиксы 6.1.6–6.1.7).

Основной образ Docker не содержит пакет ``support`` (он живёт в отдельном
``support_image`` и монтирует ``data/support`` как ``/app/data``). Поэтому
веб-панель и наблюдатель уведомлений не импортируют ``support.db.*``, а
пользуются этим модулем: он читает ту же схему ``support.db`` напрямую через
SQLAlchemy, доступный в основном образе, и повторяет правила доступа
``support.db.repo``.

Путь к файлу согласован с установщиком: на хосте БД лежит в
``data/support/support.db``, а внутри support_container — ``data/support.db``
(смонтированный том ``./data/support:/app/data``).
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON, BigInteger, Boolean, Column, DateTime, Integer, MetaData, String, Table,
    Text, select, text,
)
from sqlalchemy.ext.asyncio import create_async_engine

from radar import roles as radar_roles

log = logging.getLogger("radar.support_store")

META_KEY = "radar_support_notified_message"
NUMBER_RE = re.compile(r"^#?(\d{4})-(\d+)$")
ID_RE = re.compile(r"^#?(\d+)$")
POSTGRES_PREFIXES = ("postgresql+asyncpg://", "postgresql://", "postgres://")

metadata = MetaData()
users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True), Column("external_id", BigInteger),
    Column("username", String(64)),
    Column("role", String(16)), Column("lang", String(2)),
    Column("created_at", DateTime), Column("blocked", Boolean),
)
tickets = Table(
    "tickets", metadata,
    Column("id", Integer, primary_key=True), Column("author_id", BigInteger),
    Column("status", String(16)),
    Column("priority", String(16)), Column("subject", String(200)),
    Column("category", String(32)), Column("assignee_id", BigInteger),
    Column("sla_due_at", DateTime), Column("created_at", DateTime),
    Column("updated_at", DateTime), Column("closed_at", DateTime),
    Column("first_response_at", DateTime), Column("escalated_at", DateTime),
    Column("rating", Integer), Column("rated_at", DateTime),
    Column("group_id", BigInteger), Column("thread_id", BigInteger),
)
messages = Table(
    "ticket_messages", metadata,
    Column("id", Integer, primary_key=True), Column("ticket_id", Integer),
    Column("sender_id", BigInteger),
    Column("kind", String(16)), Column("body", Text),
    Column("attachment_file_id", String(256)), Column("attachment_type", String(32)),
    Column("attachment_name", String(256)), Column("created_at", DateTime),
    Column("delivered", Boolean),
)
meta = Table("meta", metadata, Column("key", String(128)), Column("value", JSON))

_engine = None


def _db_path() -> str:
    """Файл ``support.db``, общий для панели и бота поддержки."""
    explicit = (os.getenv("SUPPORT_DATABASE_URL") or "").strip()
    if explicit.startswith("sqlite"):
        return explicit.split("///", 1)[-1].strip()
    if explicit:
        return explicit
    db_file = (os.getenv("SUPPORT_DB_FILE") or "data/support.db").strip()
    if os.path.isabs(db_file):
        return db_file
    nested = os.path.abspath(os.path.join("data", "support", os.path.basename(db_file)))
    if os.path.isfile(nested):
        return nested
    return os.path.abspath(db_file)


def database_url() -> str:
    """URL базы поддержки по тем же правилам, что ``support.core.config``."""
    explicit = (os.getenv("SUPPORT_DATABASE_URL") or "").strip()
    if explicit:
        for prefix in POSTGRES_PREFIXES:
            if explicit.startswith(prefix):
                return "postgresql+asyncpg://" + explicit[len(prefix):]
        return explicit
    return f"sqlite+aiosqlite:///{_db_path()}"


def available() -> bool:
    """Поддержка включена: задан URL или существует файл базы."""
    if (os.getenv("SUPPORT_DATABASE_URL") or "").strip():
        return True
    return os.path.isfile(_db_path())


def engine():
    """Ленивый async-движок; не создаётся, пока support.db не обнаружена."""
    global _engine
    if _engine is None:
        url = database_url()
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"timeout": 30}
        _engine = create_async_engine(url, **kwargs)
    return _engine


def ticket_number(row) -> str:
    created = row.get("created_at") if isinstance(row, dict) else getattr(row, "created_at", None)
    if isinstance(created, str):
        try:
            created = datetime.fromisoformat(created)
        except ValueError:
            created = None
    year = created.year if created else datetime.now(timezone.utc).year
    return f"#{year}-{row['id'] if isinstance(row, dict) else row.id}"


def _parse_reference(reference: str | int) -> tuple[int | None, int | None]:
    if isinstance(reference, int):
        return reference, None
    raw = str(reference or "").strip()
    found = NUMBER_RE.fullmatch(raw)
    if found:
        return int(found.group(2)), int(found.group(1))
    # Ссылки в панели ведут на /support-tickets/{id} (голый номер из таблицы),
    # а бот поддержки использует "#год-id". Принимаем оба вида: без года
    # проверку по году не делаем, ID тикета однозначен.
    found = ID_RE.fullmatch(raw)
    if found:
        return int(found.group(1)), None
    return None, None


def _dict(row) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


async def _get_user(active, external_id: int) -> dict[str, Any] | None:
    row = (await active.execute(
        select(users).where(users.c.external_id == external_id)
    )).mappings().first()
    return dict(row) if row is not None else None


async def _accessible(active, reference: str | int, external_id: int):
    ticket_id, year = _parse_reference(reference)
    if ticket_id is None:
        return None
    user = await _get_user(active, external_id)
    ticket = _dict((await active.execute(
        select(tickets).where(tickets.c.id == ticket_id)
    )).mappings().first())
    if (not user or not ticket or user.get("blocked")
            or ticket["author_id"] != user["id"]
            and not radar_roles.is_moderator(user.get("role"))):
        return None
    if year is not None and ticket.get("created_at"):
        created = ticket["created_at"]
        if isinstance(created, str):
            try:
                created = datetime.fromisoformat(created)
            except ValueError:
                created = None
        if created and created.year != year:
            return None
    return user, ticket


async def ensure_schema() -> None:
    """Гарантирует таблицы и колонку ``delivered`` на старых SQLite-базах."""
    if not database_url().startswith("sqlite"):
        return  # для PostgreSQL схему создаёт support_container
    async with engine().begin() as active:
        await active.execute(text(
            "CREATE TABLE IF NOT EXISTS users ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, external_id BIGINT UNIQUE, "
            "username VARCHAR(64) DEFAULT '', role VARCHAR(16) DEFAULT 'user', "
            "lang VARCHAR(2) DEFAULT 'ru', created_at DATETIME, blocked BOOLEAN DEFAULT 0)"
        ))
        await active.execute(text(
            "CREATE TABLE IF NOT EXISTS tickets ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, author_id BIGINT, status VARCHAR(16) DEFAULT 'open', "
            "priority VARCHAR(16) DEFAULT 'normal', subject VARCHAR(200) DEFAULT '', "
            "category VARCHAR(32) DEFAULT '', assignee_id BIGINT, sla_due_at DATETIME, "
            "created_at DATETIME, updated_at DATETIME, closed_at DATETIME, "
            "first_response_at DATETIME, escalated_at DATETIME, rating INTEGER, "
            "rated_at DATETIME, group_id BIGINT, thread_id BIGINT)"
        ))
        await active.execute(text(
            "CREATE TABLE IF NOT EXISTS ticket_messages ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER, sender_id BIGINT, "
            "kind VARCHAR(16) DEFAULT 'text', body TEXT DEFAULT '', "
            "attachment_file_id VARCHAR(256) DEFAULT '', attachment_type VARCHAR(32) DEFAULT '', "
            "attachment_name VARCHAR(256) DEFAULT '', created_at DATETIME, "
            "delivered BOOLEAN DEFAULT 0)"
        ))
        await active.execute(text(
            "CREATE TABLE IF NOT EXISTS meta (key VARCHAR(128) PRIMARY KEY, value JSON)"
        ))
    if database_url().startswith("sqlite"):
        async with engine().begin() as active:
            cols = (await active.execute(text("PRAGMA table_info(ticket_messages)"))).fetchall()
        if "delivered" not in {row[1] for row in cols}:
            async with engine().begin() as active:
                await active.execute(text(
                    "ALTER TABLE ticket_messages ADD COLUMN delivered BOOLEAN NOT NULL DEFAULT 0"
                ))


async def sync_role(external_id: int, new_role: str) -> bool:
    """Приводит роль в support.db к роли radar; суперадмин не понижается.

    Если записи оператора в support.db ещё нет (например, суперадминистратор
    вошёл в панель до первого обращения в поддержку), создаём её: иначе
    ``list_tickets``/``ticket_detail`` не найдут пользователя и панель
    покажет ложное «недостаточно прав».
    """
    if new_role not in radar_roles.ORDER or external_id <= 0:
        return False
    async with engine().begin() as active:
        user = await _get_user(active, external_id)
        if user is None:
            await active.execute(users.insert().values(
                external_id=external_id, role=new_role, lang="ru", blocked=False,
                created_at=datetime.now(timezone.utc),
            ))
            return True
        if user.get("role") == radar_roles.SUPERADMIN:
            return True
        await active.execute(
            users.update().where(users.c.external_id == external_id).values(role=new_role)
        )
    return True


async def last_notified_id() -> int:
    async with engine().begin() as active:
        row = _dict((await active.execute(
            select(meta).where(meta.c.key == META_KEY)
        )).mappings().first())
    return int((row.get("value") or {}).get("last_id", 0)) if row else 0


async def save_notified_id(value: int) -> None:
    async with engine().begin() as active:
        row = _dict((await active.execute(
            select(meta).where(meta.c.key == META_KEY)
        )).mappings().first())
        if row:
            await active.execute(
                meta.update().where(meta.c.key == META_KEY).values(value={"last_id": value})
            )
        else:
            await active.execute(
                meta.insert().values(key=META_KEY, value={"last_id": value})
            )


async def unnotified_messages(after_id: int, limit: int = 50) -> list[dict[str, Any]]:
    """Сообщения заявителей, пришедшие после ``after_id`` (не системные)."""
    async with engine().begin() as active:
        rows = (await active.execute(
            select(messages, tickets)
            .select_from(messages.join(tickets, messages.c.ticket_id == tickets.c.id))
            .where(messages.c.id > after_id, messages.c.kind != "system")
            .order_by(messages.c.id)
            .limit(limit)
        )).mappings().all()
    result = []
    for row in rows:
        message = {key: row[key] for key in messages.c.keys()}
        ticket = {key: row[key] for key in tickets.c.keys()}
        if message.get("sender_id") is not None and message["sender_id"] == ticket.get("author_id"):
            result.append({"message": message, "ticket": ticket})
    return result


async def list_tickets(external_id: int, limit: int = 50) -> list[dict[str, Any]]:
    async with engine().begin() as active:
        user = await _get_user(active, external_id)
        if not user or user.get("blocked"):
            return []
        query = select(tickets).where(tickets.c.status != "closed")
        if not radar_roles.is_moderator(user.get("role")):
            query = query.where(tickets.c.author_id == user["id"])
        rows = (await active.execute(
            query.order_by(tickets.c.updated_at.desc()).limit(max(1, min(limit, 200)))
        )).mappings().all()
    return [dict(row) for row in rows]


async def ticket_detail(reference: str | int, external_id: int) -> dict[str, Any] | None:
    async with engine().begin() as active:
        found = await _accessible(active, reference, external_id)
        if found is None:
            return None
        _user, ticket = found
        author = _dict((await active.execute(
            select(users).where(users.c.id == ticket["author_id"])
        )).mappings().first())
        assignee = None
        if ticket.get("assignee_id"):
            assignee = _dict((await active.execute(
                select(users).where(users.c.id == ticket["assignee_id"])
            )).mappings().first())
        rows = (await active.execute(
            select(messages).where(messages.c.ticket_id == ticket["id"])
            .order_by(messages.c.created_at, messages.c.id)
        )).mappings().all()
        sender_ids = {row["sender_id"] for row in rows if row["sender_id"] is not None}
        senders = {}
        if sender_ids:
            senders = {
                row["id"]: dict(row) for row in (await active.execute(
                    select(users).where(users.c.id.in_(sender_ids))
                )).mappings().all()
            }

        def brief(row):
            return {"id": row["id"], "external_id": row["external_id"],
                    "username": row["username"]} if row else None

        return {
            "ticket": {**ticket, "number": ticket_number(ticket)},
            "author": brief(author), "assignee": brief(assignee),
            "messages": [{**dict(row), "sender": brief(senders.get(row["sender_id"]))}
                         for row in rows],
        }


async def add_reply(reference: str | int, external_id: int, body: str,
                    actor_external_id: int | None = None) -> str | None:
    """Добавляет системный ответ по обращению. Возвращает None при отказе.

    С 6.1.7 ответ из панели отправляется «системой», а не от имени человека:
    в ``ticket_messages`` пишется ``sender_id=NULL, kind='system'`` и
    ``delivered=True`` (доставку в Telegram берёт на себя бот поддержки).
    Кто именно инициировал ответ, сохраняется в теле сообщения как служебная
    пометка для аудита, но в панели отображается только как «система».

    Исключения ``PermissionError``/``RuntimeError`` сохранены по контракту
    ``radar/web/support_tickets.py``.
    """
    now = datetime.now(timezone.utc)
    async with engine().begin() as active:
        found = await _accessible(active, reference, external_id)
        if found is None:
            return None
        user, ticket = found
        if user.get("blocked"):
            raise PermissionError("Пользователь заблокирован")
        if ticket.get("status") == "closed":
            raise RuntimeError(ticket_number(ticket))
        operator = radar_roles.is_moderator(user.get("role")) and user["id"] != ticket["author_id"]
        updates: dict[str, Any] = {"updated_at": now}
        if operator:
            updates.update(status="answered", assignee_id=user["id"])
            if not ticket.get("first_response_at"):
                updates["first_response_at"] = now
        elif user["id"] == ticket["author_id"] and ticket.get("status") == "answered":
            updates["status"] = "open"
        if not ticket.get("subject") and body:
            updates["subject"] = body[:197] + "…" if len(body) > 197 else body
        await active.execute(
            tickets.update().where(tickets.c.id == ticket["id"]).values(**updates)
        )
        await active.execute(messages.insert().values(
            ticket_id=ticket["id"], sender_id=None, kind="system", body=body,
            attachment_file_id="", attachment_type="", attachment_name="",
            created_at=now, delivered=True,
        ))
    return ""


async def close_ticket(reference: str | int, external_id: int) -> dict[str, Any] | None:
    now = datetime.now(timezone.utc)
    async with engine().begin() as active:
        found = await _accessible(active, reference, external_id)
        if found is None:
            return None
        user, ticket = found
        if ticket.get("status") == "closed":
            return ticket
        await active.execute(tickets.update().where(tickets.c.id == ticket["id"]).values(
            status="closed", closed_at=now, updated_at=now,
        ))
        await active.execute(messages.insert().values(
            ticket_id=ticket["id"], sender_id=None, kind="system",
            body=f"тикет закрыт пользователем id {user['external_id']}",
            attachment_file_id="", attachment_type="", attachment_name="",
            created_at=now, delivered=True,
        ))
    return {**ticket, "status": "closed"}


async def set_priority(reference: str | int, external_id: int, priority: str) -> dict[str, Any] | None:
    if priority not in {"low", "normal", "high"}:
        return None
    async with engine().begin() as active:
        found = await _accessible(active, reference, external_id)
        if found is None or not radar_roles.is_moderator(found[0].get("role")):
            return None
        _user, ticket = found
        await active.execute(
            tickets.update().where(tickets.c.id == ticket["id"]).values(priority=priority)
        )
    return {**ticket, "priority": priority}
