#!/usr/bin/env python3
"""Регрессионные тесты по P1-проблемам автономного бота поддержки."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import importlib.util
import asyncio
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from support.core.config import DEFAULT_GEMINI_MODEL, Settings  # noqa: E402
from support.core.classify import KnowledgeBase  # noqa: E402
from support.db.repo import (  # noqa: E402
    ActiveLimitReached, MAX_ACTIVE_TICKETS, SpamLimitReached, UserBlocked, ticket_number,
)
from support.handlers import client, group, operator  # noqa: E402

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def _installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


HAS_DB = _installed("sqlalchemy") and _installed("aiosqlite")

if HAS_DB:
    from support.db.engine import Database  # noqa: E402
    from support.db.repo import SupportRepository  # noqa: E402


@unittest.skipUnless(HAS_DB, "SQLAlchemy/aiosqlite не установлены")
class P1RepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = Database(
            f"sqlite+aiosqlite:///{os.path.join(self.directory.name, 'support.db')}"
        )
        await self.database.create_schema()
        self.repo = SupportRepository(self.database, sla_minutes=60)
        await self.repo.get_or_create_user(100, "client", superadmin_id=900)
        await self.repo.get_or_create_user(200, "other", superadmin_id=900)
        await self.repo.get_or_create_user(300, "mod", superadmin_id=900)
        await self.repo.get_or_create_user(900, "root", superadmin_id=900)
        await self.repo.set_role(900, 300, "moderator")

    async def asyncTearDown(self):
        await self.database.close()
        self.directory.cleanup()

    async def test_blocked_user_cannot_read_write_rate_or_create(self):
        ticket = await self.repo.create_ticket(100, now=NOW)
        await self.repo.add_message(ticket.id, 100, "вопрос", now=NOW)
        await self.repo.close_ticket(ticket.id, 100, NOW + timedelta(minutes=5))

        self.assertTrue(await self.repo.set_blocked(300, 100, True))
        with self.assertRaises(UserBlocked):
            await self.repo.create_ticket(100, now=NOW)
        with self.assertRaises(UserBlocked):
            await self.repo.add_message(ticket.id, 100, "ещё", now=NOW + timedelta(minutes=6))
        self.assertIsNone(await self.repo.get_ticket(ticket.id, 100))
        self.assertIsNone(await self.repo.active_ticket(100))
        self.assertIsNone(await self.repo.list_tickets(100, include_closed=True))
        self.assertIsNone(await self.repo.set_active(ticket.id, 100))
        self.assertIsNone(await self.repo.close_ticket(ticket.id, 100, NOW + timedelta(minutes=6)))
        self.assertFalse(await self.repo.rate_ticket(ticket.id, 100, 1))
        self.assertIsNone(await self.repo.export_data(ticket.id, 100))
        self.assertIsNone(await self.repo.sla_report(100))

        # Разблокировка возвращает доступ; суперадмин не блокируется.
        self.assertTrue(await self.repo.set_blocked(300, 100, False))
        self.assertTrue(await self.repo.rate_ticket(ticket.id, 100, 1))
        self.assertFalse(await self.repo.set_blocked(300, 900, True))
        self.assertFalse(await self.repo.set_blocked(200, 100, True))

    async def test_active_ticket_limit_and_moderator_exemption(self):
        for _ in range(MAX_ACTIVE_TICKETS):
            await self.repo.create_ticket(100, now=NOW)
        self.assertEqual(await self.repo.active_count(100), MAX_ACTIVE_TICKETS)
        with self.assertRaises(ActiveLimitReached):
            await self.repo.create_ticket(100, now=NOW)
        # Закрытие одного тикета освобождает слот.
        await self.repo.close_ticket(1, 100, NOW + timedelta(minutes=1))
        created = await self.repo.create_ticket(100, now=NOW + timedelta(minutes=2))
        self.assertGreater(created.id, MAX_ACTIVE_TICKETS)
        # Модератор не ограничен лимитом активных тикетов.
        for _ in range(MAX_ACTIVE_TICKETS + 1):
            await self.repo.create_ticket(300, now=NOW)

    async def test_antispam_limits_rapid_messages_and_allows_moderator(self):
        ticket = await self.repo.create_ticket(100, now=NOW)
        for index in range(5):
            await self.repo.add_message(
                ticket.id, 100, f"сообщение {index}",
                now=NOW + timedelta(seconds=index),
            )
        with self.assertRaises(SpamLimitReached):
            await self.repo.add_message(ticket.id, 100, "шестое", now=NOW + timedelta(seconds=4))
        # Окно прошло — снова можно писать; наивный datetime тоже поддерживается.
        naive = (NOW + timedelta(seconds=20)).replace(tzinfo=None)
        await self.repo.add_message(ticket.id, 100, "после паузы", now=naive)
        # Модератор от антиспама освобождён.
        for index in range(7):
            await self.repo.add_message(
                ticket.id, 300, f"ответ {index}",
                now=NOW + timedelta(seconds=index),
            )

    async def test_sla_report_lists_overdue_and_breaks_down_by_operator_and_category(self):
        late = await self.repo.create_ticket(100, subject="оплата", category="оплата", now=NOW)
        await self.repo.add_message(late.id, 300, "ответ", now=NOW + timedelta(minutes=90))
        on_time = await self.repo.create_ticket(100, subject="vpn", category="VPN", now=NOW)
        await self.repo.add_message(on_time.id, 300, "ответ", now=NOW + timedelta(minutes=10))
        await self.repo.create_ticket(100, subject="прочее", category="прочее", now=NOW)

        current = NOW + timedelta(minutes=120)
        report = await self.repo.sla_report(300, now=current)
        self.assertIsNotNone(report)
        self.assertEqual([row["number"] for row in report["overdue"]],
                         [ticket_number(late), "#2026-3"])
        self.assertEqual(report["overdue"][0]["minutes_late"], 60)
        self.assertEqual(report["by_operator"]["mod"]["total"], 3)
        self.assertEqual(report["by_operator"]["mod"]["on_time"], 1)
        self.assertEqual(report["by_operator"]["mod"]["overdue"], 2)
        self.assertEqual(report["by_category"]["оплата"]["overdue"], 1)
        self.assertEqual(report["by_category"]["VPN"]["on_time"], 1)
        self.assertEqual(report["by_category"]["прочее"]["overdue"], 1)

        combined = await self.repo.statistics(300)
        self.assertEqual(combined["sla_report"], report)
        self.assertIsNone(await self.repo.sla_report(200))

    async def test_operator_history_returns_full_dialogue(self):
        ticket = await self.repo.create_ticket(100, now=NOW)
        for index in range(25):
            await self.repo.add_message(
                ticket.id, 100 if index % 2 == 0 else 300, f"строка {index}",
                now=NOW + timedelta(seconds=index),
            )
        history = await self.repo.history(ticket.id, 300)
        self.assertIsNotNone(history)
        self.assertIn("строка 0", history)
        self.assertIn("строка 24", history)
        self.assertIsNone(await self.repo.history(ticket.id, 200))


class P1HandlersTests(unittest.IsolatedAsyncioTestCase):
    def _message(self, text="", chat_type="private", user_id=100, role="user", blocked=False):
        return SimpleNamespace(
            text=text, caption=None, chat=SimpleNamespace(id=-100, type=chat_type),
            from_user=SimpleNamespace(id=user_id, username="client", language_code="ru"),
            message_thread_id=None, answer=AsyncMock(),
        )

    async def test_client_create_reports_blocked_and_limit(self):
        config = Settings(token="x", admin_id=900)

        class Repo:
            def __init__(self, error):
                self.error = error

            async def get_or_create_user(self, *args, **kwargs):
                return SimpleNamespace(external_id=100, lang="ru", blocked=False)

            async def create_ticket(self, *args, **kwargs):
                raise self.error

        for error, fragment in ((UserBlocked(), "заблокирован"),
                                (ActiveLimitReached(), "активных обращений")):
            message = self._message("/support")
            result = await client.create(message, Repo(error), config)
            self.assertIsNone(result)
            self.assertIn(fragment, message.answer.await_args.args[0])

    async def test_blocked_user_gets_no_faq_or_dialogue_answer(self):
        config = Settings(token="x", admin_id=900)

        class Repo:
            async def get_or_create_user(self, *args, **kwargs):
                return SimpleNamespace(external_id=100, lang="ru", blocked=True)

            async def active_ticket(self, *args):
                raise AssertionError("Заблокированный не должен получать диалог")

        class KB:
            async def answer(self, *args):
                raise AssertionError("Заблокированный не должен получать FAQ")

        message = self._message("забыл пароль")
        await client.dialogue(message, Repo(), config, KB())
        self.assertIn("заблокирован", message.answer.await_args.args[0])

    async def test_topic_dialogue_does_not_duplicate_first_message_and_survives_topic_error(self):
        config = Settings(token="x", admin_id=900, group_id=-100)
        created = []

        class Repo:
            async def get_or_create_user(self, *args, **kwargs):
                return SimpleNamespace(external_id=100, lang="ru", blocked=False, role="user")

            async def by_topic(self, *args):
                return None

            async def by_topic_any(self, *args):
                return None

            async def create_ticket(self, *args, **kwargs):
                created.append(kwargs)
                return SimpleNamespace(
                    id=1, created_at=NOW, subject=kwargs["subject"],
                    group_id=-100, thread_id=None,
                )

            async def attach_topic(self, *args):
                return SimpleNamespace(id=1, created_at=NOW)

            async def add_message(self, *args, **kwargs):
                raise AssertionError("Первое сообщение не должно дублироваться в add_message")

        bot = SimpleNamespace(
            create_forum_topic=AsyncMock(side_effect=RuntimeError("Telegram unavailable")),
            send_message=AsyncMock(),
        )
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-100, type="supergroup"),
            from_user=SimpleNamespace(id=100, username="client", language_code="ru"),
            text="Не могу оплатить", caption=None, document=None, photo=None,
            video=None, animation=None, audio=None, voice=None,
            video_note=None, sticker=None, message_thread_id=None,
            bot=bot, answer=AsyncMock(),
        )
        await group.topic_dialogue(message, Repo(), config, KnowledgeBase())
        self.assertEqual(len(created), 1)
        bot.create_forum_topic.assert_awaited_once()
        # Отправляется только служебное уведомление о создании тикета.
        self.assertEqual(bot.send_message.await_count, 1)
        self.assertIn("создано", bot.send_message.await_args.args[1])
        self.assertNotIn("Не могу оплатить", bot.send_message.await_args.args[1])

    async def test_operator_open_history_and_client_open_remain_separate(self):
        config = Settings(token="x", admin_id=900)
        ticket = SimpleNamespace(
            id=1, created_at=NOW, status="open", priority="normal",
            subject="вопрос", category="прочее",
        )

        class Repo:
            def __init__(self, role):
                self.role = role
                self.history_calls = 0
                self.active_calls = 0

            async def get_or_create_user(self, *args, **kwargs):
                return SimpleNamespace(external_id=300, role=self.role, blocked=False, lang="ru")

            async def get_ticket(self, reference, actor_external_id):
                return ticket if reference == "#2026-1" else None

            async def history(self, reference, actor_external_id):
                self.history_calls += 1
                return "@client: вопрос"

            async def set_active(self, reference, actor_external_id):
                self.active_calls += 1
                return ticket

            async def export_data(self, *args):
                return {"messages": [{"body": "вопрос"}]}

        # Модератор с номером видит полную историю через клиентский /open.
        message = self._message("/open #2026-1", user_id=300)
        moderator_repo = Repo("moderator")
        await client.open_ticket(message, moderator_repo, config)
        self.assertEqual(moderator_repo.history_calls, 1)
        self.assertEqual(moderator_repo.active_calls, 0)
        self.assertIn("@client: вопрос", message.answer.await_args.args[0])

        # У клиента /open без номера по-прежнему открывает активный тикет.
        message = self._message("/open", user_id=100)
        client_repo = Repo("user")
        client_message = self._message("/open #2026-1", user_id=100)
        await client.open_ticket(client_message, client_repo, config)
        self.assertEqual(client_repo.active_calls, 1)
        self.assertNotIn("@client: вопрос", client_message.answer.await_args.args[0])

        # Обычный пользователь не может читать чужую историю по номеру.
        message = self._message("/open #2026-1", user_id=100)
        await operator.open_ticket_history(message, Repo("user"), config)
        message.answer.assert_not_awaited()

    async def test_stats_and_sla_command_show_overdue_and_breakdown(self):
        config = Settings(token="x", admin_id=900)
        report = {
            "overdue": [{"number": "#2026-1", "category": "оплата", "operator": "mod",
                         "minutes_late": 60, "priority": "high"}],
            "by_operator": {"mod": {"total": 2, "on_time": 1, "overdue": 1}},
            "by_category": {"оплата": {"total": 1, "on_time": 0, "overdue": 1}},
        }

        class Repo:
            async def get_or_create_user(self, *args, **kwargs):
                return SimpleNamespace(external_id=300, role="moderator", blocked=False)

            async def statistics(self, *args):
                return {
                    "total": 2, "statuses": {"open": 1, "answered": 1, "closed": 0},
                    "positive": 0, "negative": 0, "satisfaction": None,
                    "by_operator": {}, "by_category": {},
                    "sla_responded": 1, "sla_on_time": 1, "sla_overdue_open": 1,
                    "sla_report": report,
                }

            async def sla_report(self, *args):
                return report

        message = self._message("/stats", user_id=300)
        await operator.stats(message, Repo(), config)
        text = message.answer.await_args.args[0]
        self.assertIn("Отчёт по SLA", text)
        self.assertIn("#2026-1", text)
        self.assertIn("По операторам", text)
        self.assertIn("По категориям", text)

        message = self._message("/sla", user_id=300)
        await operator.sla_report_command(message, Repo(), config)
        self.assertIn("#2026-1", message.answer.await_args.args[0])


class P1ConfigAndDoctorTests(unittest.TestCase):
    def test_default_gemini_model_is_not_closed_2_5_flash(self):
        self.assertNotEqual(DEFAULT_GEMINI_MODEL, "gemini-2.5-flash")
        self.assertEqual(Settings(token="x", admin_id=1).effective_model(), DEFAULT_GEMINI_MODEL)
        self.assertEqual(
            Settings(token="x", admin_id=1, gemini_model="gemini-2.5-flash").effective_model(),
            DEFAULT_GEMINI_MODEL,
        )
        self.assertEqual(
            Settings(token="x", admin_id=1, gemini_model="models/gemini-3.5-flash").effective_model(),
            "gemini-3.5-flash",
        )

    def test_ai_validation_requires_key_and_sdk(self):
        with patch.dict(os.environ, {"BOT_TOKEN": ""}, clear=False):
            with self.assertRaisesRegex(ValueError, "GEMINI_API_KEY"):
                Settings(token="x", admin_id=1, ai_enabled=True).validate()
            with patch("support.core.config.importlib.util.find_spec", return_value=None):
                with self.assertRaisesRegex(ValueError, "google-genai"):
                    Settings(token="x", admin_id=1, ai_enabled=True,
                             gemini_api_key="key").validate()
            with patch("support.core.config.importlib.util.find_spec",
                       side_effect=ModuleNotFoundError("google")):
                with self.assertRaisesRegex(ValueError, "google-genai"):
                    Settings(token="x", admin_id=1, ai_enabled=True,
                             gemini_api_key="key").validate()
            Settings(token="x", admin_id=1, ai_enabled=False).validate()

    def test_doctor_checks_both_containers(self):
        from tools import doctor

        def run(output, returncode=0):
            return SimpleNamespace(stdout=output, stderr="", returncode=returncode)

        doctor.report.checks.clear()
        with patch("subprocess.run", return_value=run("radar_container\nsupport_container\n")):
            doctor.check_containers()
        self.assertEqual(doctor.report.checks[-1].status, doctor.OK)
        self.assertIn("radar_container", doctor.report.checks[-1].message)
        self.assertIn("support_container", doctor.report.checks[-1].message)

        doctor.report.checks.clear()
        with patch.dict(os.environ, {"SUPPORT_BOT_TOKEN": "123:x"}, clear=False):
            with patch("subprocess.run", return_value=run("radar_container\n")):
                doctor.check_containers()
        self.assertEqual(doctor.report.checks[-1].status, doctor.ERROR)
        self.assertIn("support_container", doctor.report.checks[-1].message)

        doctor.report.checks.clear()
        with patch("subprocess.run", return_value=run("support_container\n")):
            doctor.check_containers()
        self.assertEqual(doctor.report.checks[-1].status, doctor.ERROR)
        self.assertIn("radar_container", doctor.report.checks[-1].message)

    def test_postgres_schema_migration_uses_information_schema(self):
        from support.db.engine import Database

        self.assertTrue(Database("postgresql+asyncpg://u:p@h/db").is_postgres)
        self.assertFalse(Database("sqlite+aiosqlite:///support.db").is_postgres)
        with open(os.path.join(ROOT, "support", "db", "engine.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("information_schema.columns", source)
        self.assertIn("ALTER TABLE ticket_messages ADD COLUMN delivered", source)

    def test_doctor_entrypoint_runs_without_crashing(self):
        from tools import doctor

        doctor.report.checks.clear()
        with patch("subprocess.run", return_value=SimpleNamespace(
            stdout="radar_container\nsupport_container\n", stderr="", returncode=0,
        )), patch.object(doctor, "check_imports", return_value=True), \
                patch.object(doctor, "check_config", return_value=True), \
                patch.object(doctor, "check_database", new=AsyncMock(return_value=True)), \
                patch.object(doctor, "check_import_file", new=AsyncMock()), \
                patch.object(doctor, "check_telegram", new=AsyncMock()), \
                patch("radar.db.engine.dispose", new=AsyncMock()):
            asyncio.run(doctor.run(quick=True))
        statuses = {item.name: item.status for item in doctor.report.checks}
        self.assertEqual(statuses["Контейнеры"], doctor.OK)
        self.assertEqual(doctor.report.code(), 0)

    def test_ai_startup_rejects_disabled_gemini_when_enabled(self):
        import support.main as main

        config = Settings(token="123:support", admin_id=1, ai_enabled=True, gemini_api_key="key")
        db = MagicMock()
        db.create_schema = AsyncMock()
        with patch.object(main.Settings, "from_env", return_value=config), \
                patch.object(Settings, "validate"), \
                patch.object(main, "Database", return_value=db), patch.object(main, "Bot"), \
                patch.object(main, "Dispatcher"), patch.object(main.asyncio, "create_task"), \
                patch.object(main, "GeminiAssistant") as assistant:
            assistant.return_value.enabled = False
            coroutine = main.run()
            with self.assertRaisesRegex(ValueError, "Gemini не запустился"):
                coroutine.send(None)
            coroutine.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
