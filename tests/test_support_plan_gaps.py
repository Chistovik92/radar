"""Офлайн-тесты закрытых пробелов плана docs/PLAN_SUPPORT.md."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from support.core.attachments import Attachment  # noqa: E402
from support.core.classify import KnowledgeBase, classify, faq_answer  # noqa: E402
from support.core.config import Settings  # noqa: E402
from support.core.export import render_dialogue, save_dialogue  # noqa: E402
from support.core.roles import at_least, is_admin, is_moderator  # noqa: E402
from support.core.sla import deadline, is_overdue  # noqa: E402
from support.db.repo import parse_number, ticket_number  # noqa: E402
from support.handlers import client, group, operator  # noqa: E402
from support.handlers.common import deliver_export, new_ticket_keyboard, rating_keyboard  # noqa: E402
from support.i18n import TEXTS, t  # noqa: E402
from support.main import sla_worker  # noqa: E402


def _installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


HAS_DB = _installed("sqlalchemy") and _installed("aiosqlite")
if HAS_DB:
    from support.db.engine import Database  # noqa: E402
    from support.db.repo import SupportRepository  # noqa: E402

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)


def _message(text: str = "", chat_type: str = "private", user_id: int = 100,
             lang: str = "ru", thread_id: int | None = None,
             bot: object | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        text=text, caption=None, chat=SimpleNamespace(id=-100500, type=chat_type),
        from_user=SimpleNamespace(id=user_id, username="client", language_code=lang),
        message_thread_id=thread_id, bot=bot,
        document=None, photo=None, video=None, animation=None,
        audio=None, voice=None, video_note=None, sticker=None,
        answer=AsyncMock(),
    )


class PlanI18nTests(unittest.TestCase):
    def test_every_text_key_has_ru_and_en(self) -> None:
        self.assertGreaterEqual(len(TEXTS), 25)
        for key, item in TEXTS.items():
            self.assertTrue(item.get("ru"), f"нет ru для {key}")
            self.assertTrue(item.get("en"), f"нет en для {key}")
            self.assertNotEqual(item["ru"], item["en"], f"en не переведён для {key}")

    def test_all_handler_keys_exist_and_translate(self) -> None:
        keys: set[str] = set()
        for path in ("support/handlers/client.py", "support/handlers/group.py",
                     "support/handlers/operator.py", "support/handlers/common.py",
                     "support/main.py"):
            with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
                keys.update(re.findall(r'\bt\("([a-z_]+)"', handle.read()))
        self.assertTrue(keys)
        for key in keys:
            self.assertIn(key, TEXTS, f"ключ {key} отсутствует в i18n")
            self.assertNotEqual(t(key, "ru"), t(key, "en"), f"ключ {key} не локализован")

    def test_settings_store_user_language_and_validate(self) -> None:
        settings = Settings(token="123:support", admin_id=900)
        settings.validate()
        self.assertEqual(settings.group_id, 0)
        self.assertEqual(settings.export_dir, "data/exports")
        self.assertEqual(settings.sla_minutes, 60)

    def test_keyboard_button_follows_language(self) -> None:
        self.assertEqual(new_ticket_keyboard("en").inline_keyboard[0][0].text, "Create ticket")
        self.assertEqual(new_ticket_keyboard("ru").inline_keyboard[0][0].text, "Создать тикет")
        self.assertEqual([b.text for b in rating_keyboard(SimpleNamespace(id=7), "en").inline_keyboard[0]],
                         ["👍", "👎"])


class PlanCoreTests(unittest.TestCase):
    def test_number_year_prefix_and_parsing(self) -> None:
        ticket = SimpleNamespace(id=123, created_at=datetime(2026, 11, 21, tzinfo=timezone.utc))
        self.assertEqual(ticket_number(ticket), "#2026-123")
        self.assertEqual(parse_number("#2026-123"), (2026, 123))
        self.assertEqual(parse_number("2026-123"), (2026, 123))
        self.assertIsNone(parse_number("not-a-number"))

    def test_faq_and_classification_with_operator_entries(self) -> None:
        entries = {"возврат": "Деньги возвращаются за 3 дня"}
        self.assertEqual(faq_answer("Как сделать возврат?", entries), "Деньги возвращаются за 3 дня")
        self.assertEqual(classify("Не проходит оплата картой"), "оплата")
        self.assertEqual(classify("Пароль не подходит"), "доступ")
        self.assertEqual(classify("VPN не подключается"), "VPN")
        self.assertEqual(classify("Что-то необычное"), "прочее")
        self.assertEqual(KnowledgeBase().answer.__name__, "answer")

    def test_roles_and_sla_deadlines(self) -> None:
        self.assertTrue(at_least("moderator", "moderator"))
        self.assertTrue(is_moderator("admin"))
        self.assertTrue(is_admin("superadmin"))
        self.assertFalse(is_moderator("user"))
        created = NOW
        due = deadline(created, 60)
        self.assertEqual(due, created + timedelta(hours=1))
        self.assertTrue(is_overdue(due, "open", None, due + timedelta(minutes=1)))
        self.assertFalse(is_overdue(due, "open", created + timedelta(minutes=30), due + timedelta(minutes=1)))
        self.assertFalse(is_overdue(due, "answered", None, due + timedelta(minutes=1)))

    def test_export_contains_attachment_and_archive(self) -> None:
        data = {
            "ticket": {
                "number": "#2026-77", "subject": "Ошибка", "category": "VPN",
                "author_id": 10,
                "created_at": datetime(2026, 11, 21, 12, 32, tzinfo=timezone.utc),
                "closed_at": datetime(2026, 11, 21, 13, 10, tzinfo=timezone.utc),
            },
            "author": {"id": 10, "external_id": 123456, "username": "client"},
            "assignee": {"id": 20, "external_id": 999, "username": "operator"},
            "messages": [
                {"kind": "attachment", "body": "[document: error.log] лог",
                 "attachment_file_id": "file_42", "attachment_type": "document",
                 "attachment_name": "error.log",
                 "sender": {"id": 10, "external_id": 123456, "username": "client"},
                 "created_at": datetime(2026, 11, 21, 12, 33, tzinfo=timezone.utc)},
                {"kind": "text", "body": "Исправлено",
                 "sender": {"id": 20, "external_id": 999, "username": "operator"},
                 "created_at": datetime(2026, 11, 21, 13, 0, tzinfo=timezone.utc)},
                {"kind": "system", "body": "тикет закрыт", "sender": None,
                 "created_at": datetime(2026, 11, 21, 13, 10, tzinfo=timezone.utc)},
            ],
        }
        text = render_dialogue(data)
        self.assertIn("Обращение #2026-77", text)
        self.assertIn("Категория: VPN", text)
        self.assertIn("Автор: @client (id 123456)", text)
        self.assertIn("Оператор: @operator", text)
        self.assertIn("15:32 (MSK)", text)
        self.assertIn("[15:33] 👤 @client: [document: error.log] лог (file_id: file_42)", text)
        self.assertIn("[16:00] 🛡 @operator: Исправлено", text)
        self.assertIn("⚙️ система: тикет закрыт", text)
        with tempfile.TemporaryDirectory() as directory:
            path = save_dialogue(data, directory)
            self.assertEqual(os.path.basename(path), "2026-77.txt")
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), text)


@unittest.skipUnless(HAS_DB, "SQLAlchemy/aiosqlite не установлены")
class PlanRepositoryAndHandlersTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = Database(
            f"sqlite+aiosqlite:///{os.path.join(self.directory.name, 'support.db')}"
        )
        await self.database.create_schema()
        self.repo = SupportRepository(self.database, sla_minutes=60)
        await self.repo.get_or_create_user(100, "alice", lang="en", superadmin_id=900)
        await self.repo.get_or_create_user(200, "bob", superadmin_id=900)
        await self.repo.get_or_create_user(300, "mod", superadmin_id=900)
        await self.repo.get_or_create_user(900, "root", superadmin_id=900)
        await self.repo.set_role(900, 300, "moderator")

    async def asyncTearDown(self):
        await self.database.close()
        self.directory.cleanup()

    async def test_full_user_scenario_with_faq_sla_export_and_privacy(self):
        # FAQ без тикета
        kb = KnowledgeBase()
        answer = await kb.answer("Забыл пароль", await self.repo.faq_entries())
        self.assertIsNotNone(answer)
        self.assertIn("пароль", answer.lower())

        ticket = await self.repo.create_ticket(100, subject="Не могу оплатить", now=NOW)
        self.assertEqual(ticket_number(ticket), "#2026-1")
        self.assertEqual(ticket.category, "оплата")
        self.assertEqual(ticket.sla_due_at, NOW + timedelta(minutes=60))
        self.assertIsNone(await self.repo.get_ticket("#2026-1", 200))
        self.assertIsNone(await self.repo.export_data("#2026-1", 200))

        item = Attachment("file-9", "document", "screen.png", "скрин")
        await self.repo.add_message(
            ticket.id, 100, "[document: screen.png] скрин", "attachment", item,
            now=NOW + timedelta(minutes=1),
        )
        await self.repo.add_message(ticket.id, 300, "Проверяем платёж", now=NOW + timedelta(minutes=10))
        data = await self.repo.export_data("#2026-1", 100)
        self.assertEqual(data["messages"][0]["attachment_file_id"], "file-9")
        self.assertIn("file-9", render_dialogue(data))
        self.assertIn("Проверяем платёж", render_dialogue(data))
        self.assertEqual(data["assignee"]["external_id"], 300)

        await self.repo.close_ticket(ticket.id, 300, NOW + timedelta(minutes=20))
        self.assertFalse(await self.repo.set_blocked(200, 100, True))
        self.assertTrue(await self.repo.set_blocked(300, 100, True))
        self.assertIsNone(await self.repo.get_ticket(ticket.id, 100))
        self.assertTrue(await self.repo.set_blocked(300, 100, False))
        self.assertTrue(await self.repo.rate_ticket(ticket.id, 100, 1))

        report = await self.repo.statistics(300)
        self.assertEqual(report["positive"], 1)
        self.assertEqual(report["sla_on_time"], 1)
        self.assertIn("оплата", report["by_category"])

    async def test_topic_roundtrip_and_sla_notification(self):
        ticket = await self.repo.create_ticket(
            100, subject="VPN", category="VPN", group_id=-100500, thread_id=77, now=NOW,
        )
        self.assertEqual((await self.repo.topic_for_ticket(ticket.id)), (-100500, 77))
        self.assertEqual((await self.repo.by_topic(-100500, 77, 100)).id, ticket.id)
        self.assertIsNone(await self.repo.by_topic(-100500, 77, 200))

        overdue = await self.repo.escalate_overdue(NOW + timedelta(minutes=61))
        self.assertEqual([row.id for row in overdue], [ticket.id])
        self.assertEqual(overdue[0].priority, "high")
        self.assertEqual(await self.repo.escalate_overdue(NOW + timedelta(minutes=62)), [])

        bot = SimpleNamespace(send_message=AsyncMock())
        config = Settings(token="x", admin_id=900)
        cancelled = False

        async def fake_sleep(_seconds):
            nonlocal cancelled
            cancelled = True
            raise asyncio.CancelledError()

        with patch("support.main.asyncio.sleep", new=fake_sleep):
            with self.assertRaises(asyncio.CancelledError):
                await sla_worker(self.repo, bot, config)
        self.assertTrue(cancelled)
        texts = [call.args[1] for call in bot.send_message.await_args_list]
        self.assertEqual(len(texts), 2)  # суперадмин + модератор
        self.assertIn("#2026-1", texts[0])
        self.assertIn("SLA", texts[0])
        group_call = bot.send_message.await_args_list[-1]
        self.assertEqual(group_call.args[0], -100500)
        self.assertEqual(group_call.kwargs["message_thread_id"], 77)

    async def test_operator_commands_accept_year_prefixed_number(self):
        ticket = await self.repo.create_ticket(100, subject="вопрос", now=NOW)
        self.assertEqual(ticket_number(ticket), "#2026-1")

        config = Settings(token="x", admin_id=900, export_dir=self.directory.name)
        bot = SimpleNamespace(
            send_message=AsyncMock(), send_document=AsyncMock(),
        )

        reply_msg = _message("/reply #2026-1 Ответ оператора", user_id=300)
        reply_msg.bot = bot
        await operator.reply(reply_msg, self.repo, config)
        self.assertIn("#2026-1", reply_msg.answer.await_args.args[0])
        self.assertEqual(bot.send_message.await_args.args[0], 100)
        self.assertIn("Ответ оператора", bot.send_message.await_args.args[1])

        priority_msg = _message("/priority #2026-1 high", user_id=300)
        await operator.priority(priority_msg, self.repo, config)
        self.assertEqual((await self.repo.get_ticket(1, 300)).priority, "high")

        export_msg = _message("/export #2026-1", user_id=300)
        export_msg.bot = bot
        await operator.export(export_msg, self.repo, config)
        bot.send_document.assert_awaited_once()
        self.assertEqual(bot.send_document.await_args.args[0], -100500)
        self.assertTrue(os.path.isfile(os.path.join(self.directory.name, "2026-1.txt")))

    async def test_en_user_gets_localized_messages_and_export_caption(self):
        config = Settings(token="x", admin_id=900, export_dir=self.directory.name)
        bot = SimpleNamespace(send_message=AsyncMock(), send_document=AsyncMock())
        posted = {}

        async def fake_deliver_export(bot_, repo_, ticket_, actor_, export_dir, chat_id,
                                      thread_id=None):
            posted["chat_id"] = chat_id
            path = save_dialogue(await repo_.export_data(ticket_.id, actor_), export_dir)
            with open(path, "rb") as handle:
                document = SimpleNamespace(payload=handle.read())
            await bot_.send_document(
                chat_id, document, caption=t("topic_created", "en", number=ticket_number(ticket_))
            )
            return path

        with patch("support.handlers.client.deliver_export", new=fake_deliver_export):
            message = _message("/support", user_id=100, lang="en")
            message.bot = bot
            await client.support(message, self.repo, config)
            self.assertIn("Ticket #2026-1 created", message.answer.await_args.args[0])

            close_msg = _message("/close", user_id=300, lang="ru")
            close_msg.bot = bot
            data = await self.repo.export_data(1, 300)
            self.assertEqual(data["author"]["external_id"], 100)
            await client.close_ticket(close_msg, self.repo, config)
            author_calls = [call for call in bot.send_message.await_args_list if call.args[0] == 100]
            self.assertTrue(author_calls)
            self.assertIn("Ticket #2026-1 closed", author_calls[0].args[1])
            self.assertEqual(posted["chat_id"], 100)
            self.assertTrue(bot.send_document.await_args.kwargs["caption"].startswith("Ticket #2026-1"))

    async def test_group_topic_closes_and_delivers_export_to_author(self):
        ticket = await self.repo.create_ticket(
            100, subject="VPN не работает", category="VPN",
            group_id=-100500, thread_id=77, now=NOW,
        )
        config = Settings(token="x", admin_id=900, group_id=-100500,
                          export_dir=self.directory.name)
        bot = SimpleNamespace(send_message=AsyncMock(), send_document=AsyncMock())
        message = _message("/close", chat_type="supergroup", user_id=300, thread_id=77, bot=bot)
        await group.close_topic(message, self.repo, config)
        self.assertEqual((await self.repo.get_ticket(ticket.id, 100)).status, "closed")
        recipients = [call.args[0] for call in bot.send_document.await_args_list]
        self.assertIn(-100500, recipients)
        self.assertIn(100, recipients)
        self.assertTrue(os.path.isfile(os.path.join(self.directory.name, "2026-1.txt")))

    async def test_plain_export_helper_uses_author_language(self):
        ticket = await self.repo.create_ticket(100, subject="вопрос", now=NOW)
        bot = SimpleNamespace(send_document=AsyncMock())
        path = await deliver_export(bot, self.repo, ticket, 100, self.directory.name, 100)
        self.assertTrue(path.endswith("2026-1.txt"))
        self.assertEqual(bot.send_document.await_args.kwargs["caption"], "Ticket #2026-1 created")


if __name__ == "__main__":
    unittest.main(verbosity=2)
