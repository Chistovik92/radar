# -*- coding: utf-8 -*-
"""Операции с тикетами; проверка доступа выполняется в каждом публичном методе."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, select

from ..core import config, roles, sla
from .engine import Database
from .models import Meta, Ticket, TicketMessage, User, utcnow

NUMBER_RE = re.compile(r"^#?(\d{4})-(\d+)$")
ACTIVE_PREFIX = "active_ticket:"
FAQ_KEY = "faq"
SPAM_KEY = "spam:"
MAX_ACTIVE_TICKETS = 3
SPAM_WINDOW_SECONDS = 5
SPAM_MAX_MESSAGES = 5


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _utc_str(value: str) -> datetime:
    try:
        return _utc(datetime.fromisoformat(value))
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=timezone.utc)


def ticket_number(ticket: Ticket) -> str:
    return f"#{_utc(ticket.created_at).year}-{ticket.id}"


def parse_number(value: str) -> tuple[int, int] | None:
    match = NUMBER_RE.fullmatch((value or "").strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def subject_from(text: str) -> str:
    clean = " ".join((text or "").split())
    return clean[:197] + "…" if len(clean) > 197 else clean


class TicketClosed(RuntimeError):
    pass


class UserBlocked(RuntimeError):
    """Заблокированный пользователь не может работать с тикетами."""


class ActiveLimitReached(RuntimeError):
    """Достигнут лимит одновременно открытых обращений пользователя."""


class SpamLimitReached(RuntimeError):
    """Слишком частые сообщения: антиспам-защита."""


class SupportRepository:
    def __init__(self, database: Database, sla_minutes: int = 60) -> None:
        self.db = database
        self.sla_minutes = sla_minutes

    async def _user(self, active, external_id: int) -> User | None:
        return await active.scalar(select(User).where(User.external_id == external_id))

    async def get_or_create_user(self, external_id: int, username: str = "", lang: str = "ru",
                                 superadmin_id: int = 0) -> User:
        async with self.db.session() as active:
            user = await self._user(active, external_id)
            if user is None:
                user = User(
                    external_id=external_id,
                    username=(username or "")[:64],
                    lang=lang if lang in {"ru", "en"} else "ru",
                    role=roles.SUPERADMIN if external_id == superadmin_id else roles.USER,
                )
                active.add(user)
            else:
                user.username = (username or "")[:64]
                if external_id == superadmin_id:
                    user.role = roles.SUPERADMIN
                    user.blocked = False
            await active.flush()
            return user

    async def set_blocked(self, actor_external_id: int, target_external_id: int,
                          blocked: bool) -> bool:
        """Блокировка/разблокировка пользователя (только для модератор+)."""
        async with self.db.session() as active:
            actor = await self._user(active, actor_external_id)
            target = await self._user(active, target_external_id)
            if (actor is None or target is None
                    or not roles.is_moderator(actor.role)
                    or target.role == roles.SUPERADMIN):
                return False
            target.blocked = bool(blocked)
            return True

    async def get_user(self, external_id: int) -> User | None:
        async with self.db.session() as active:
            return await self._user(active, external_id)

    async def active_count(self, user_id: int) -> int:
        """Число незакрытых тикетов пользователя (для базового лимита)."""
        async with self.db.session() as active:
            return int((await active.scalar(
                select(func.count(Ticket.id)).where(
                    Ticket.author_id == user_id, Ticket.status != "closed"
                )
            )) or 0)

    async def create_ticket(self, author_external_id: int, subject: str = "", category: str = "",
                            group_id: int | None = None, thread_id: int | None = None,
                            now: datetime | None = None,
                            max_active: int = MAX_ACTIVE_TICKETS) -> Ticket:
        created = now or utcnow()
        async with self.db.session() as active:
            author = await self._user(active, author_external_id)
            if author is None:
                raise ValueError("Сначала зарегистрируйте пользователя")
            if author.blocked:
                raise UserBlocked("Пользователь заблокирован")
            if not roles.is_moderator(author.role) and max_active > 0:
                opened = await active.scalar(select(func.count(Ticket.id)).where(
                    Ticket.author_id == author.id, Ticket.status != "closed"
                ))
                if (opened or 0) >= max_active:
                    raise ActiveLimitReached("Достигнут лимит активных обращений")
            ticket = Ticket(
                author_id=author.id,
                subject=subject_from(subject),
                category=category,
                sla_due_at=sla.deadline(created, self.sla_minutes),
                created_at=created,
                updated_at=created,
                group_id=group_id,
                thread_id=thread_id,
            )
            active.add(ticket)
            await active.flush()
            await self._set_active(active, author.id, ticket.id)
            return ticket

    async def _set_active(self, active, user_id: int, ticket_id: int) -> None:
        key = ACTIVE_PREFIX + str(user_id)
        meta = await active.get(Meta, key)
        if meta is None:
            active.add(Meta(key=key, value={"id": ticket_id}))
        else:
            meta.value = {"id": ticket_id}

    @staticmethod
    def _can_read(user: User, ticket: Ticket) -> bool:
        return ticket.author_id == user.id or roles.is_moderator(user.role)

    async def _accessible(self, active, reference: str | int, actor_external_id: int) -> tuple[User, Ticket] | None:
        if isinstance(reference, int):
            ticket_id, year = reference, None
        else:
            parsed = parse_number(str(reference))
            if parsed is None:
                return None
            year, ticket_id = parsed
        user = await self._user(active, actor_external_id)
        ticket = await active.get(Ticket, ticket_id)
        if user is None or user.blocked or ticket is None or not self._can_read(user, ticket):
            return None
        if year is not None and _utc(ticket.created_at).year != year:
            return None
        return user, ticket

    async def get_ticket(self, reference: str | int, actor_external_id: int) -> Ticket | None:
        async with self.db.session() as active:
            found = await self._accessible(active, reference, actor_external_id)
            return found[1] if found else None

    async def set_active(self, reference: str | int, actor_external_id: int) -> Ticket | None:
        async with self.db.session() as active:
            found = await self._accessible(active, reference, actor_external_id)
            if found is None:
                return None
            user, ticket = found
            await self._set_active(active, user.id, ticket.id)
            return ticket

    async def active_ticket(self, actor_external_id: int) -> Ticket | None:
        async with self.db.session() as active:
            user = await self._user(active, actor_external_id)
            if user is None or user.blocked:
                return None
            meta = await active.get(Meta, ACTIVE_PREFIX + str(user.id))
            ticket_id = int((meta.value if meta else {}).get("id", 0) or 0)
            ticket = await active.get(Ticket, ticket_id) if ticket_id else None
            if ticket is None or not self._can_read(user, ticket):
                return None
            return ticket

    async def by_topic(self, group_id: int, thread_id: int, actor_external_id: int) -> Ticket | None:
        async with self.db.session() as active:
            user = await self._user(active, actor_external_id)
            ticket = await active.scalar(select(Ticket).where(
                Ticket.group_id == group_id, Ticket.thread_id == thread_id
            ))
            if user is None or user.blocked or ticket is None or not self._can_read(user, ticket):
                return None
            return ticket

    async def list_tickets(self, actor_external_id: int, include_closed: bool = False,
                           limit: int = 50) -> list[Ticket]:
        async with self.db.session() as active:
            user = await self._user(active, actor_external_id)
            if user is None or user.blocked:
                return []
            query = select(Ticket)
            if not roles.is_moderator(user.role):
                query = query.where(Ticket.author_id == user.id)
            if not include_closed:
                query = query.where(Ticket.status != "closed")
            query = query.order_by(Ticket.updated_at.desc()).limit(max(1, min(limit, 200)))
            return list((await active.scalars(query)).all())

    async def topic_for_ticket(self, ticket_id: int) -> tuple[int, int] | None:
        """Возвращает (group_id, thread_id) тикета вне сессии (для фоновых воркеров)."""
        async with self.db.session() as active:
            row = await active.get(Ticket, ticket_id)
            if row is None or not row.group_id or not row.thread_id:
                return None
            return row.group_id, row.thread_id

    async def by_topic_any(self, group_id: int, thread_id: int) -> Ticket | None:
        """Технический lookup для группы; чтение содержимого всё равно требует доступа."""
        async with self.db.session() as active:
            return await active.scalar(select(Ticket).where(
                Ticket.group_id == group_id, Ticket.thread_id == thread_id
            ))

    async def add_message(self, reference: str | int, sender_external_id: int, body: str = "",
                          kind: str = "text", attachment: Any = None,
                          now: datetime | None = None) -> tuple[Ticket, TicketMessage] | None:
        created = now or utcnow()
        async with self.db.session() as active:
            found = await self._accessible(active, reference, sender_external_id)
            if found is None:
                return None
            sender, ticket = found
            if sender.blocked:
                raise UserBlocked("Пользователь заблокирован")
            if not roles.is_moderator(sender.role) and not await self._allow_message(
                active, sender.id, created
            ):
                raise SpamLimitReached("Слишком много сообщений подряд")
            if ticket.status == "closed":
                raise TicketClosed(ticket_number(ticket))
            operator = roles.is_moderator(sender.role) and sender.id != ticket.author_id
            if operator:
                ticket.status = "answered"
                ticket.assignee_id = sender.id
                if ticket.first_response_at is None:
                    ticket.first_response_at = created
            elif sender.id == ticket.author_id and ticket.status == "answered":
                ticket.status = "open"
            if not ticket.subject and body:
                ticket.subject = subject_from(body)
            if not ticket.category and body:
                from ..core.classify import classify
                ticket.category = classify(body)
            message = TicketMessage(
                ticket_id=ticket.id,
                sender_id=sender.id,
                kind=kind,
                body=body or "",
                attachment_file_id=getattr(attachment, "file_id", "") or "",
                attachment_type=getattr(attachment, "kind", "") or "",
                attachment_name=getattr(attachment, "name", "") or "",
                created_at=created,
            )
            ticket.updated_at = created
            active.add(message)
            await active.flush()
            return ticket, message

    @staticmethod
    async def _allow_message(active, user_id: int, created: datetime) -> bool:
        """Простой антиспам: не больше SPAM_MAX_MESSAGES за SPAM_WINDOW_SECONDS."""
        created = _utc(created)
        key = SPAM_KEY + str(user_id)
        meta = await active.get(Meta, key)
        stamps = [item for item in (meta.value if meta else {}).get("at", []) if item]
        recent = [item for item in stamps
                  if 0 <= (created - _utc_str(item)).total_seconds() <= SPAM_WINDOW_SECONDS]
        if len(recent) >= SPAM_MAX_MESSAGES:
            return False
        recent.append(created.isoformat())
        if meta is None:
            active.add(Meta(key=key, value={"at": recent[-SPAM_MAX_MESSAGES:]}))
        else:
            meta.value = {"at": recent[-SPAM_MAX_MESSAGES:]}
        return True

    async def add_system_message(self, ticket_id: int, body: str,
                                 now: datetime | None = None) -> TicketMessage:
        async with self.db.session() as active:
            message = TicketMessage(
                ticket_id=ticket_id, sender_id=None, kind="system", body=body,
                created_at=now or utcnow(),
            )
            active.add(message)
            await active.flush()
            return message

    async def close_ticket(self, reference: str | int, actor_external_id: int,
                           now: datetime | None = None) -> Ticket | None:
        closed = now or utcnow()
        async with self.db.session() as active:
            found = await self._accessible(active, reference, actor_external_id)
            if found is None:
                return None
            user, ticket = found
            if ticket.status == "closed":
                return ticket
            ticket.status = "closed"
            ticket.closed_at = closed
            ticket.updated_at = closed
            active.add(TicketMessage(
                ticket_id=ticket.id, sender_id=None, kind="close",
                body=f"тикет закрыт пользователем id {user.external_id}", created_at=closed,
            ))
            await active.flush()
            return ticket

    async def rate_ticket(self, reference: str | int, author_external_id: int,
                          rating: int, now: datetime | None = None) -> bool:
        if rating not in {-1, 1}:
            return False
        async with self.db.session() as active:
            found = await self._accessible(active, reference, author_external_id)
            if found is None:
                return False
            user, ticket = found
            if ticket.author_id != user.id or ticket.status != "closed":
                return False
            ticket.rating = rating
            ticket.rated_at = now or utcnow()
            return True

    async def set_priority(self, reference: str | int, actor_external_id: int,
                           priority: str) -> Ticket | None:
        if priority not in {"low", "normal", "high"}:
            return None
        async with self.db.session() as active:
            found = await self._accessible(active, reference, actor_external_id)
            if found is None or not roles.is_moderator(found[0].role):
                return None
            found[1].priority = priority
            return found[1]

    async def bind_topic(self, reference: str | int, actor_external_id: int,
                         group_id: int, thread_id: int) -> Ticket | None:
        async with self.db.session() as active:
            found = await self._accessible(active, reference, actor_external_id)
            if found is None or not roles.is_moderator(found[0].role):
                return None
            found[1].group_id = group_id
            found[1].thread_id = thread_id
            return found[1]

    async def attach_topic(self, ticket_id: int, group_id: int, thread_id: int) -> Ticket | None:
        """Внутренняя привязка после успешного createForumTopic."""
        async with self.db.session() as active:
            ticket = await active.get(Ticket, ticket_id)
            if ticket is None:
                return None
            ticket.group_id = group_id
            ticket.thread_id = thread_id
            return ticket

    async def set_role(self, actor_external_id: int, target_external_id: int,
                       new_role: str) -> bool:
        async with self.db.session() as active:
            actor = await self._user(active, actor_external_id)
            target = await self._user(active, target_external_id)
            if actor is None or target is None or not roles.can_assign(actor.role, target.role, new_role):
                return False
            target.role = new_role
            return True

    async def set_role_direct(self, external_id: int, new_role: str) -> bool:
        """Задать роль напрямую, без проверки роли актора.

        Используется веб-панелью для синхронизации роли из основной базы
        ``radar``: там право уже проверено отдельно, а здесь роль просто
        приводится в соответствие. Суперадмин не трогается.
        """
        if new_role not in roles.ORDER:
            return False
        async with self.db.session() as active:
            user = await self._user(active, external_id)
            if user is None:
                return False
            if user.role == roles.SUPERADMIN:
                # Суперадмин support-базы задаётся SUPPORT_ADMIN_ID и не
                # понижается синхронизацией из radar.
                return True
            user.role = new_role
            return True

    async def faq_entries(self) -> dict[str, str]:
        async with self.db.session() as active:
            meta = await active.get(Meta, FAQ_KEY)
            return dict((meta.value if meta else {}).get("entries", {}))

    async def set_faq(self, actor_external_id: int, keyword: str, answer: str) -> bool:
        keyword, answer = keyword.strip().lower(), answer.strip()
        if not keyword or not answer:
            return False
        async with self.db.session() as active:
            actor = await self._user(active, actor_external_id)
            if actor is None or not roles.is_moderator(actor.role):
                return False
            meta = await active.get(Meta, FAQ_KEY)
            entries = dict((meta.value if meta else {}).get("entries", {}))
            entries[keyword] = answer
            if meta is None:
                active.add(Meta(key=FAQ_KEY, value={"entries": entries}))
            else:
                meta.value = {"entries": entries}
            return True

    async def delete_faq(self, actor_external_id: int, keyword: str) -> bool:
        async with self.db.session() as active:
            actor = await self._user(active, actor_external_id)
            if actor is None or not roles.is_moderator(actor.role):
                return False
            meta = await active.get(Meta, FAQ_KEY)
            entries = dict((meta.value if meta else {}).get("entries", {}))
            if keyword.strip().lower() not in entries:
                return False
            del entries[keyword.strip().lower()]
            meta.value = {"entries": entries}
            return True

    async def escalate_overdue(self, now: datetime | None = None) -> list[Ticket]:
        current = now or utcnow()
        async with self.db.session() as active:
            rows = list((await active.scalars(select(Ticket).where(
                Ticket.status == "open",
                Ticket.first_response_at.is_(None),
                Ticket.escalated_at.is_(None),
                Ticket.sla_due_at <= current,
            ))).all())
            for ticket in rows:
                ticket.priority = "high"
                ticket.escalated_at = current
                active.add(TicketMessage(
                    ticket_id=ticket.id, kind="system", sender_id=None,
                    body="SLA первого ответа просрочен; приоритет повышен до high",
                    created_at=current,
                ))
            await active.flush()
            return rows

    async def moderators(self) -> list[User]:
        async with self.db.session() as active:
            return list((await active.scalars(select(User).where(User.role.in_(
                [roles.MODERATOR, roles.ADMIN, roles.SUPERADMIN]
            )))).all())

    async def author_external_id(self, ticket_id: int) -> int | None:
        """Telegram ID автора тикета вне сессии (для уведомлений о закрытии)."""
        async with self.db.session() as active:
            ticket = await active.get(Ticket, ticket_id)
            if ticket is None:
                return None
            author = await active.get(User, ticket.author_id)
            return author.external_id if author else None

    async def panel_reply_cursor(self) -> int:
        """Курсор доставки системных ответов панели (0 = ещё не инициализирован)."""
        async with self.db.session() as active:
            row = await active.get(Meta, config.PANEL_DELIVERY_KEY)
            if row is None:
                return 0
            value = row.value if isinstance(row.value, dict) else {}
            try:
                return int(value.get("last_id", 0))
            except (TypeError, ValueError):
                return 0

    async def save_panel_reply_cursor(self, value: int) -> None:
        async with self.db.session() as active:
            row = await active.get(Meta, config.PANEL_DELIVERY_KEY)
            if row is None:
                active.add(Meta(key=config.PANEL_DELIVERY_KEY, value={"last_id": value}))
            else:
                row.value = {"last_id": value}

    async def pending_panel_replies(self, limit: int = 50) -> list[tuple[Ticket, TicketMessage]]:
        """Системные ответы панели, которые ещё не доставлены в чат поддержки."""
        last = await self.panel_reply_cursor()
        if not last:
            async with self.db.session() as active:
                latest = await active.scalar(select(TicketMessage.id).order_by(TicketMessage.id.desc()).limit(1))
            await self.save_panel_reply_cursor(latest or 0)
            return []
        async with self.db.session() as active:
            rows = list((await active.scalars(
                select(TicketMessage).where(
                    TicketMessage.id > last,
                    TicketMessage.kind == "system",
                    TicketMessage.body != "",
                ).order_by(TicketMessage.id).limit(max(1, min(limit, 200)))
            )).all())
            result: list[tuple[Ticket, TicketMessage]] = []
            for message in rows:
                body = " ".join((message.body or "").split())
                if body.startswith("тикет закрыт пользователем id "):
                    continue  # закрытие отправляется отдельным наблюдателем 6.1.9
                if body.startswith("SLA ") or "SLA первого ответа просрочен" in body:
                    continue  # служебная запись SLA, а не ответ оператора
                ticket = await active.get(Ticket, message.ticket_id)
                if ticket is not None:
                    result.append((ticket, message))
        return result

    async def pending_deliveries(self, limit: int = 50) -> list[tuple[Ticket, User, TicketMessage]]:
        """Ответы операторов, которые ещё не доставлены автору в Telegram.

        Используется delivery_worker в support/main.py: ответы, записанные
        веб-панелью напрямую в базу (минуя бота), не доходят до автора, пока
        фоновый цикл их не отправит.

        В 6.1.7 снято ограничение ``sender.id != ticket.author_id``: заявка
        может быть создана самим оператором (например, тестовое обращение
        суперадминистратора), и ответ из панели всё равно должен быть
        доставлен в его чат с ботом поддержки.
        """
        async with self.db.session() as active:
            messages = list((await active.scalars(
                select(TicketMessage).where(
                    TicketMessage.delivered.is_(False),
                    TicketMessage.sender_id.isnot(None),
                    TicketMessage.kind != "system",
                ).order_by(TicketMessage.id).limit(max(1, min(limit, 200)))
            )).all())
            result: list[tuple[Ticket, User, TicketMessage]] = []
            for message in messages:
                sender = await active.get(User, message.sender_id)
                ticket = await active.get(Ticket, message.ticket_id)
                if sender is not None and ticket is not None and roles.is_moderator(sender.role):
                    result.append((ticket, sender, message))
            return result

    async def mark_delivered(self, message_id: int) -> None:
        async with self.db.session() as active:
            message = await active.get(TicketMessage, message_id)
            if message is not None:
                message.delivered = True

    @staticmethod
    def _user_dict(user: User | None) -> dict[str, Any] | None:
        if user is None:
            return None
        return {"id": user.id, "external_id": user.external_id, "username": user.username}

    @staticmethod
    def _ticket_dict(ticket: Ticket) -> dict[str, Any]:
        return {
            "id": ticket.id, "number": ticket_number(ticket), "author_id": ticket.author_id,
            "subject": ticket.subject, "category": ticket.category, "status": ticket.status,
            "priority": ticket.priority, "created_at": ticket.created_at,
            "updated_at": ticket.updated_at, "closed_at": ticket.closed_at,
            "sla_due_at": ticket.sla_due_at,
            "first_response_at": ticket.first_response_at, "rating": ticket.rating,
        }

    async def export_data(self, reference: str | int, actor_external_id: int) -> dict[str, Any] | None:
        async with self.db.session() as active:
            found = await self._accessible(active, reference, actor_external_id)
            if found is None:
                return None
            _, ticket = found
            author = await active.get(User, ticket.author_id)
            assignee = await active.get(User, ticket.assignee_id) if ticket.assignee_id else None
            rows = list((await active.scalars(select(TicketMessage).where(
                TicketMessage.ticket_id == ticket.id
            ).order_by(TicketMessage.created_at, TicketMessage.id))).all())
            sender_ids = {row.sender_id for row in rows if row.sender_id is not None}
            senders = {}
            if sender_ids:
                senders = {user.id: user for user in (await active.scalars(
                    select(User).where(User.id.in_(sender_ids))
                )).all()}
            messages = [{
                "kind": row.kind, "body": row.body, "created_at": row.created_at,
                "sender": self._user_dict(senders.get(row.sender_id)),
                "attachment_file_id": row.attachment_file_id,
                "attachment_type": row.attachment_type,
                "attachment_name": row.attachment_name,
            } for row in rows]
            return {
                "ticket": self._ticket_dict(ticket), "author": self._user_dict(author),
                "assignee": self._user_dict(assignee), "messages": messages,
            }

    async def statistics(self, actor_external_id: int) -> dict[str, Any] | None:
        async with self.db.session() as active:
            actor = await self._user(active, actor_external_id)
            if actor is None or actor.blocked or not roles.is_moderator(actor.role):
                return None
            tickets = list((await active.scalars(select(Ticket))).all())
            users = list((await active.scalars(select(User))).all())
            by_id = {user.id: user for user in users}
            rated = [ticket for ticket in tickets if ticket.rating in {-1, 1}]
            positive = sum(ticket.rating == 1 for ticket in rated)
            by_operator: dict[str, list[int]] = {}
            by_category: dict[str, list[int]] = {}
            for ticket in rated:
                operator = self._user_dict(by_id.get(ticket.assignee_id))
                name = (operator or {}).get("username") or str((operator or {}).get("external_id", "не назначен"))
                by_operator.setdefault(name, [0, 0])[0 if ticket.rating == 1 else 1] += 1
                by_category.setdefault(ticket.category or "прочее", [0, 0])[0 if ticket.rating == 1 else 1] += 1
            responded = [ticket for ticket in tickets if ticket.first_response_at is not None]
            on_time = sum(
                _utc(ticket.first_response_at) <= _utc(ticket.sla_due_at)
                for ticket in responded
            )
            current = utcnow()
            overdue = sum(sla.is_overdue(
                _utc(ticket.sla_due_at), ticket.status,
                _utc(ticket.first_response_at) if ticket.first_response_at else None, current
            ) for ticket in tickets)
            report: dict[str, Any] = {
                "total": len(tickets),
                "statuses": {status: sum(ticket.status == status for ticket in tickets)
                             for status in ("open", "answered", "closed")},
                "rated": len(rated), "positive": positive, "negative": len(rated) - positive,
                "satisfaction": round(100 * positive / len(rated), 1) if rated else None,
                "by_operator": by_operator, "by_category": by_category,
                "sla_responded": len(responded), "sla_on_time": on_time, "sla_overdue_open": overdue,
            }
            report["sla_report"] = self._build_sla_report(tickets, by_id, current)
            return report

    def _build_sla_report(self, tickets: list[Ticket], by_id: dict[int, User],
                          current: datetime) -> dict[str, Any]:
        """Детальный отчёт по SLA: просроченные, разбивка по операторам и категориям."""
        overdue_rows: list[dict[str, Any]] = []
        by_operator: dict[str, dict[str, int]] = {}
        by_category: dict[str, dict[str, int]] = {}
        for ticket in tickets:
            responded = ticket.first_response_at is not None
            on_time = responded and _utc(ticket.first_response_at) <= _utc(ticket.sla_due_at)
            is_overdue = sla.is_overdue(
                _utc(ticket.sla_due_at), ticket.status,
                _utc(ticket.first_response_at) if ticket.first_response_at else None, current,
            )
            operator = self._user_dict(by_id.get(ticket.assignee_id)) if ticket.assignee_id else None
            op_name = (operator or {}).get("username") or str((operator or {}).get("external_id", "не назначен"))
            category = ticket.category or "прочее"
            op_bucket = by_operator.setdefault(op_name, {"total": 0, "on_time": 0, "overdue": 0})
            cat_bucket = by_category.setdefault(category, {"total": 0, "on_time": 0, "overdue": 0})
            op_bucket["total"] += 1
            cat_bucket["total"] += 1
            if on_time:
                op_bucket["on_time"] += 1
                cat_bucket["on_time"] += 1
            if is_overdue:
                op_bucket["overdue"] += 1
                cat_bucket["overdue"] += 1
                overdue_rows.append({
                    "number": ticket_number(ticket), "subject": ticket.subject,
                    "category": category, "operator": op_name,
                    "minutes_late": max(0, int((current - _utc(ticket.sla_due_at)).total_seconds() // 60)),
                    "priority": ticket.priority,
                })
        overdue_rows.sort(key=lambda row: -row["minutes_late"])
        return {"overdue": overdue_rows, "by_operator": by_operator, "by_category": by_category}

    async def sla_report(self, actor_external_id: int, now: datetime | None = None) -> dict[str, Any] | None:
        async with self.db.session() as active:
            actor = await self._user(active, actor_external_id)
            if actor is None or actor.blocked or not roles.is_moderator(actor.role):
                return None
            tickets = list((await active.scalars(select(Ticket))).all())
            users = list((await active.scalars(select(User))).all())
            return self._build_sla_report(tickets, {user.id: user for user in users}, now or utcnow())

    async def history(self, reference: str | int, actor_external_id: int) -> str | None:
        """Полная история тикета для оператора (без усечения до 20 сообщений)."""
        data = await self.export_data(reference, actor_external_id)
        if data is None:
            return None
        lines: list[str] = []
        for row in data.get("messages", []):
            if not row.get("body"):
                continue
            sender = row.get("sender") or {}
            label = ("⚙️ система" if row["kind"] == "system"
                     else "@" + str(sender.get("username") or sender.get("external_id") or "?"))
            lines.append(f"{label}: {html.escape(row['body'])}")
        return "\n".join(lines)

    async def delete_ticket(self, reference: str | int, actor_external_id: int) -> bool:
        async with self.db.session() as active:
            found = await self._accessible(active, reference, actor_external_id)
            if found is None or not roles.is_admin(found[0].role):
                return False
            ticket = found[1]
            await active.execute(delete(TicketMessage).where(TicketMessage.ticket_id == ticket.id))
            await active.delete(ticket)
            return True
