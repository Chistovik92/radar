#!/usr/bin/env python3
"""Регрессионные тесты 6.1.2/6.1.3/6.1.8: доступ модератора, уведомления и общий слой support.db."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

from radar import support_notifier, support_store


class NotifierTest(unittest.TestCase):
    def test_notification_text_escapes_html(self) -> None:
        text = support_notifier.notification_text("#2026-7", "<b>Тема</b>", "<script>")
        self.assertIn("&lt;script&gt;", text)
        self.assertNotIn("<script>", text)

    def test_text_of_truncates_long_body(self) -> None:
        row = SimpleNamespace(body="x" * 500, attachment_name="")
        self.assertEqual(len(support_notifier.text_of(row)), 401)

    def test_recipient_ids_only_moderators_and_not_blocked(self) -> None:
        users = {
            "1": {"role": "user"},
            "2": {"role": "moderator"},
            "3": {"role": "admin"},
            "4": {"role": "superadmin"},
            "5": {"role": "moderator", "blocked": True},
            "vk:10": {"role": "moderator"},
        }
        with mock.patch.object(support_notifier.storage, "users", return_value=users):
            self.assertEqual(support_notifier.recipient_ids(), ["2", "3", "4"])

    def test_poll_once_marks_last_id_and_sends_to_moderators(self) -> None:
        ticket = SimpleNamespace(subject="Помогите", id=7, created_at=None)
        message = SimpleNamespace(id=42, body="Здравствуйте", kind="text",
                                  attachment_name="", sender_id=101, ticket=ticket)
        sent = []
        saved = []

        async def fake_send(uid, text):
            sent.append((uid, text))
            return True

        class FakeRepo:
            async def last_notified_id(self):
                return 0

            async def save_notified_id(self, value):
                saved.append(value)

        with mock.patch.object(support_notifier, "_unnotified", return_value=[(message, ticket)]), \
             mock.patch.object(support_notifier, "recipient_ids", return_value=["2", "3"]), \
             mock.patch.object(support_notifier.support_store, "ticket_number", return_value="#2026-7"):
            count = asyncio.run(support_notifier.poll_once(FakeRepo(), fake_send))

        self.assertEqual(count, 2)
        self.assertEqual(saved, [42])
        self.assertEqual([uid for uid, _text in sent], ["2", "3"])
        self.assertIn("#2026-7", sent[0][1])
        self.assertIn("Здравствуйте", sent[0][1])


class SupportStoreTest(unittest.TestCase):
    """Реальный SQLite-прогон: панель и уведомления работают без пакета support."""

    def test_full_ticket_flow_in_main_image(self) -> None:
        try:
            import sqlalchemy  # noqa: F401
            import aiosqlite  # noqa: F401
        except ImportError:
            self.skipTest("SQLAlchemy/aiosqlite не установлены")
        if "sqlalchemy" in sys.modules and not hasattr(sys.modules["sqlalchemy"], "MetaData"):
            self.skipTest("sqlalchemy заменён заглушкой stubcheck")
        if "sqlalchemy.ext.asyncio" in sys.modules and not hasattr(
            sys.modules["sqlalchemy.ext.asyncio"], "create_async_engine"
        ) or (
            "sqlalchemy.ext.asyncio" in sys.modules
            and getattr(sys.modules["sqlalchemy.ext.asyncio"].create_async_engine, "__class__", None).__name__ == "Any"
        ):
            self.skipTest("sqlalchemy.ext.asyncio заменён заглушкой stubcheck")
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "support.db")
            url = f"sqlite+aiosqlite:///{db_path}"
            with mock.patch.dict(os.environ, {"SUPPORT_DATABASE_URL": url, "SUPPORT_DB_FILE": ""}):
                support_store._engine = None
                try:
                    # Реальная схема support_container создаёт NOT NULL-колонки
                    # вложений; тест обязан ловить их отсутствие в INSERT.
                    import contextlib
                    import sqlite3
                    with contextlib.closing(sqlite3.connect(db_path)) as raw:
                        with raw:
                            raw.execute("CREATE TABLE ticket_messages ("
                                    "id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "
                                    "ticket_id INTEGER NOT NULL, sender_id INTEGER, "
                                    "kind VARCHAR(16) NOT NULL, body TEXT NOT NULL, "
                                    "attachment_file_id VARCHAR(256) NOT NULL, "
                                    "attachment_type VARCHAR(32) NOT NULL, "
                                    "attachment_name VARCHAR(256) NOT NULL, "
                                    "created_at DATETIME NOT NULL, delivered BOOLEAN NOT NULL DEFAULT 0)")
                    async def flow():
                        await support_store.ensure_schema()
                        from radar.web import support_tickets
                        # Заявитель пишет первое сообщение
                        now = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
                        due = datetime(2026, 12, 31, 11, 0, tzinfo=timezone.utc)
                        async with support_store.engine().begin() as active:
                            await active.execute(support_store.users.insert().values(
                                external_id=111, username="client", role="user"))
                            author_id = (await active.execute(
                                support_store.select(support_store.users.c.id)
                                .where(support_store.users.c.external_id == 111)
                            )).scalar_one()
                            await active.execute(support_store.tickets.insert().values(
                                id=7, author_id=author_id,
                                subject="Помогите", status="open", priority="normal",
                                created_at=now, updated_at=now, sla_due_at=due,
                            ))
                            await active.execute(support_store.messages.insert().values(
                                ticket_id=7, sender_id=author_id,
                                kind="text", body="Здравствуйте", created_at=now,
                                attachment_file_id="", attachment_type="", attachment_name="",
                            ))
                        rows = await support_store.unnotified_messages(0)
                        self.assertEqual(len(rows), 1)
                        self.assertEqual(rows[0]["message"]["body"], "Здравствуйте")
                        ticket = rows[0]["ticket"]
                        ticket["id"] = 7
                        self.assertEqual(support_store.ticket_number(ticket), "#2026-7")
                        await support_store.save_notified_id(rows[0]["message"]["id"])
                        self.assertEqual(await support_store.last_notified_id(), rows[0]["message"]["id"])
                        self.assertEqual(await support_store.unnotified_messages(rows[0]["message"]["id"]), [])

                        # Добавляем модератора в БД поддержи (как это делает бот поддержки)
                        async with support_store.engine().begin() as active:
                            await active.execute(support_store.users.insert().values(
                                external_id=2089343380, username="moder", role="moderator"))
                        session = SimpleNamespace(user_key="tg:2089343380", role="moderator")
                        self.assertEqual(len(await support_tickets.list_tickets(session)), 1)
                        ref = support_store.ticket_number(
                            (await support_tickets.list_tickets(session))[0])
                        self.assertEqual(ref, "#2026-7")
                        # Суперадминистратор без записи в support.db получает её
                        # при синхронизации и видит чужие тикеты.
                        super_session = SimpleNamespace(user_key="tg:97361649", role="superadmin")
                        await support_tickets.sync_role(super_session)
                        self.assertEqual(len(await support_tickets.list_tickets(super_session)), 1)
                        self.assertIsNotNone(await support_tickets.ticket_detail(super_session, "7"))
                        detail = await support_tickets.ticket_detail(session, ref)
                        self.assertEqual(detail["ticket"]["subject"], "Помогите")
                        # Ссылка в таблице панели ведёт на голый ID (/support-tickets/7),
                        # а не на #2026-1: '#' в URL браузер трактует как якорь.
                        from radar.web import panel
                        listing = await panel._support_list_body(session)
                        self.assertIn('href="/support-tickets/7"', listing)
                        self.assertNotIn('href="/support-tickets/#', listing)
                        detail = await support_tickets.ticket_detail(session, "7")
                        self.assertEqual(detail["ticket"]["id"], 7)
                        self.assertEqual(detail["ticket"]["number"], "#2026-7")
                        ok, _msg = await support_tickets.reply(session, "7", "Ответили по ID")
                        self.assertTrue(ok)
                        ok, _msg = await support_tickets.reply(session, ref, "Ответили")
                        self.assertTrue(ok)
                        ok, _msg = await support_tickets.set_priority(session, ref, "high")
                        self.assertTrue(ok)
                        detail = await support_tickets.ticket_detail(session, ref)
                        self.assertEqual(detail["ticket"]["priority"], "high")
                        self.assertEqual(len(detail["messages"]), 3)
                        ok, _msg = await support_tickets.close_ticket(session, ref)
                        self.assertTrue(ok)
                    asyncio.run(flow())
                finally:
                    if support_store._engine is not None:
                        asyncio.run(support_store._engine.dispose())
                        support_store._engine = None


class PanelModeratorTest(unittest.TestCase):
    def test_support_db_path_prefers_shared_support_dir(self) -> None:
        from radar.web import support_tickets

        with mock.patch.dict(os.environ, {"SUPPORT_DATABASE_URL": "", "SUPPORT_DB_FILE": "data/support.db"}, clear=False), \
             mock.patch.object(support_tickets.store.os.path, "isfile", side_effect=lambda p: p.replace("\\", "/").endswith("data/support/support.db")):
            self.assertTrue(support_tickets.available())
            self.assertTrue(support_tickets.store.database_url().replace("\\", "/").endswith("data/support/support.db"))

    def test_aistar_section_hides_secret_forms_from_moderator(self) -> None:
        from radar.web import panel

        with mock.patch("radar.aistar.api_key", return_value=""), \
             mock.patch("radar.aistar.access_code", return_value=""), \
             mock.patch("radar.aistar.selected_model", return_value=""), \
             mock.patch("radar.aistar.catalog", return_value=SimpleNamespace(
                 source="", detail="", agents=[])), \
             mock.patch("radar.provider.current", return_value="gemini"), \
             mock.patch("radar.web.panel.auth.csrf_token", return_value="tok"):
            html = asyncio.run(panel._aistar_section(SimpleNamespace(role="moderator")))
        self.assertNotIn("/agents/aistar/activate", html)
        self.assertNotIn("/agents/aistar/key", html)
        self.assertIn("/agents/aistar/check", html)
        self.assertIn("/agents/aistar/models", html)
