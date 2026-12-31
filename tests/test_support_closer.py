#!/usr/bin/env python3
"""Регрессионные тесты 6.1.9: уведомления о закрытии тикета поддержки."""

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
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))

from radar import support_closer, support_notifier, support_store


def run(coro):
    return asyncio.run(coro)


class TicketCloseNotificationTest(unittest.TestCase):
    """Закрытие тикета из панели/бота/пользователя уведомляет всех."""

    def test_close_notifies_staff_author_and_support_chat_once(self):
        if (getattr(sys.modules.get("sqlalchemy.ext.asyncio"), "create_async_engine", None).__class__.__name__
                == "Any"):
            self.skipTest("sqlalchemy.ext.asyncio заменён заглушкой stubcheck")
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "support.db")
            url = f"sqlite+aiosqlite:///{db}"
            with mock.patch.dict(os.environ, {"SUPPORT_DATABASE_URL": url, "SUPPORT_DB_FILE": ""}):
                support_store._engine = None
                try:
                    run(support_store.ensure_schema())

                    async def seed():
                        async with support_store.engine().begin() as active:
                            await active.execute(support_store.users.insert().values(
                                id=1, external_id=97361649, username="admin",
                                role="superadmin", lang="ru", blocked=False,
                            ))
                            await active.execute(support_store.users.insert().values(
                                id=2, external_id=555000111, username="client",
                                role="user", lang="ru", blocked=False,
                            ))
                            await active.execute(support_store.tickets.insert().values(
                                id=1, author_id=2, status="open", priority="normal",
                                subject="Вопрос по VPN", category="other",
                                created_at=datetime.now(timezone.utc),
                                updated_at=datetime.now(timezone.utc),
                            ))
                    run(seed())

                    # Инициализируем оба курсора на текущем состоянии
                    self.assertEqual(run(support_notifier.advance_panel_replies()), 0)
                    self.assertEqual(run(support_closer.poll_closes(
                        support_store, send=mock.AsyncMock(), support_send=mock.AsyncMock())), 0)

                    staff_sent = []
                    support_sent = []

                    async def fake_send(uid, text):
                        staff_sent.append((uid, text))
                        return True

                    async def fake_support_send(uid, text):
                        support_sent.append((uid, text))
                        return True

                    with mock.patch.object(support_closer, "_staff_ids", return_value=["97361649", "2089343380"]):
                        result = run(support_store.close_ticket("1", 97361649))
                        self.assertEqual(result["status"], "closed")
                        # Закрытие не уходит как обычный системный ответ панели
                        self.assertEqual(run(support_notifier.advance_panel_replies()), 0)
                        self.assertEqual(run(support_closer.poll_closes(
                            support_store, send=fake_send, support_send=fake_support_send)), 4)
                        # Повторно ничего не рассылается
                        self.assertEqual(run(support_closer.poll_closes(
                            support_store, send=fake_send, support_send=fake_support_send)), 0)

                    staff_texts = [text for _uid, text in staff_sent]
                    self.assertEqual(len(staff_texts), 3)
                    self.assertTrue(all("<code>#2026-1</code>" in t for t in staff_texts))
                    self.assertEqual(staff_texts[:2], [
                        support_closer.close_text("#2026-1", "Вопрос по VPN"),
                        support_closer.close_text("#2026-1", "Вопрос по VPN"),
                    ])
                    self.assertTrue(all("#2026-1" in t for t in staff_texts))
                    self.assertEqual([uid for uid, _ in support_sent], [555000111])
                    self.assertIn("Решено: тикет закрыт", support_sent[0][1])
                    # Автор получил персональное уведомление из основного бота
                    self.assertIn("Ваше обращение закрыто", staff_texts[-1])
                finally:
                    if support_store._engine is not None:
                        run(support_store._engine.dispose())
                    support_store._engine = None

    def test_close_by_author_does_not_notify_support_chat_twice(self):
        if (getattr(sys.modules.get("sqlalchemy.ext.asyncio"), "create_async_engine", None).__class__.__name__
                == "Any"):
            self.skipTest("sqlalchemy.ext.asyncio заменён заглушкой stubcheck")
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "support.db")
            url = f"sqlite+aiosqlite:///{db}"
            with mock.patch.dict(os.environ, {"SUPPORT_DATABASE_URL": url, "SUPPORT_DB_FILE": ""}):
                support_store._engine = None
                try:
                    run(support_store.ensure_schema())

                    async def seed():
                        async with support_store.engine().begin() as active:
                            await active.execute(support_store.users.insert().values(
                                id=1, external_id=555000111, username="client",
                                role="user", lang="ru", blocked=False,
                            ))
                            await active.execute(support_store.tickets.insert().values(
                                id=1, author_id=1, status="open", priority="normal",
                                subject="Закрою сам", category="other",
                                created_at=datetime.now(timezone.utc),
                                updated_at=datetime.now(timezone.utc),
                            ))
                    run(seed())
                    self.assertEqual(run(support_closer.poll_closes(
                        support_store, send=mock.AsyncMock(), support_send=mock.AsyncMock())), 0)
                    sent = []
                    support_sent = []

                    async def fake_send(uid, text):
                        sent.append((uid, text))
                        return True

                    async def fake_support_send(uid, text):
                        support_sent.append((uid, text))
                        return True

                    with mock.patch.object(support_closer, "_staff_ids", return_value=["97361649"]):
                        run(support_store.close_ticket("1", 555000111))
                        self.assertEqual(run(support_closer.poll_closes(
                            support_store, send=fake_send, support_send=fake_support_send)), 1)
                    self.assertEqual([uid for uid, _ in sent], ["97361649"])
                    self.assertEqual(support_sent, [])
                finally:
                    if support_store._engine is not None:
                        run(support_store._engine.dispose())
                    support_store._engine = None


if __name__ == "__main__":
    unittest.main()
