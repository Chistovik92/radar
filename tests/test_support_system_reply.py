#!/usr/bin/env python3
"""Регрессионные тесты 6.1.7/6.1.8: системные ответы и транскрибация голоса."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from datetime import datetime, timezone
import asyncio
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))

from radar import support_notifier, support_store


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def run(coro):
    return asyncio.run(coro)


class PanelSystemReplyTest(unittest.TestCase):
    """Системный ответ панели пишется от системы и уходит в чат бота поддержки."""

    def test_add_reply_is_system_and_not_picked_up_as_operator_reply(self):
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
                            await active.execute(support_store.tickets.insert().values(
                                id=1, author_id=1, status="open", priority="normal",
                                subject="Ku", category="other", created_at=NOW,
                                updated_at=NOW,
                            ))
                    run(seed())
                    sent = []
                    async def fake_send(uid, text):
                        sent.append((uid, text))
                        return True
                    # Первый вызов инициализирует курсор по существующим записям
                    self.assertEqual(run(support_notifier.advance_panel_replies()), 0)
                    result = run(support_store.add_reply("1", 97361649, "Ответ системы"))
                    self.assertEqual(result, "")
                    async def read():
                        async with support_store.engine().begin() as active:
                            return list((await active.execute(
                                support_store.select(support_store.messages)
                            )).mappings().all())
                    rows = run(read())
                    self.assertEqual(len(rows), 1)
                    self.assertIsNone(rows[0]["sender_id"])
                    self.assertEqual(rows[0]["kind"], "system")
                    self.assertEqual(rows[0]["body"], "Ответ системы")
                    self.assertTrue(rows[0]["delivered"])

                    count = run(support_notifier.advance_panel_replies())
                    self.assertEqual(count, 1)
                    self.assertEqual(sent, [])
                    self.assertEqual(run(support_notifier.advance_panel_replies()), 0)
                finally:
                    if support_store._engine is not None:
                        run(support_store._engine.dispose())
                    support_store._engine = None

    def test_panel_delivery_skips_system_sla_and_close_records(self):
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
                    # Инициализируем курсор на пустой базе, чтобы проверить
                    # именно фильтрацию SLA/закрытия, а не инициализацию.
                    self.assertEqual(run(support_notifier.advance_panel_replies()), 0)
                    async def seed():
                        async with support_store.engine().begin() as active:
                            await active.execute(support_store.users.insert().values(
                                id=1, external_id=97361649, username="admin",
                                role="superadmin", lang="ru", blocked=False,
                            ))
                            await active.execute(support_store.tickets.insert().values(
                                id=1, author_id=1, status="open", priority="normal",
                                subject="Ku", category="other", created_at=NOW,
                                updated_at=NOW,
                            ))
                            for mid, body in ((1, "SLA первого ответа просрочен"),
                                              (2, "тикет закрыт пользователем id 97361649")):
                                await active.execute(support_store.messages.insert().values(
                                    id=mid, ticket_id=1, sender_id=None, kind="system",
                                    body=body, created_at=NOW,
                                    attachment_file_id="", attachment_type="", attachment_name="",
                                    delivered=True,
                                ))
                            await active.execute(support_store.messages.insert().values(
                                id=3, ticket_id=1, sender_id=1, kind="text", body="Ответ оператора",
                                created_at=NOW,
                                attachment_file_id="", attachment_type="", attachment_name="",
                                delivered=False,
                            ))
                    run(seed())
                    sent = []
                    async def fake_send(uid, text):
                        sent.append(text)
                        return True
                    # Курсор инициализируется по существующим записям; SLA и
                    # закрытие не считаются системными ответами панели.
                    self.assertEqual(run(support_notifier.advance_panel_replies()), 0)
                    self.assertEqual(sent, [])
                    result = run(support_store.add_reply("1", 97361649, "Ответ системы после SLA"))
                    self.assertEqual(result, "")
                    self.assertEqual(run(support_notifier.advance_panel_replies()), 1)
                    self.assertEqual(run(support_notifier.advance_panel_replies()), 0)
                    self.assertEqual(sent, [])
                finally:
                    if support_store._engine is not None:
                        run(support_store._engine.dispose())
                    support_store._engine = None


class SupportSTTTest(unittest.TestCase):
    """Голосовое скачивается и отправляется на /audio/transcriptions."""

    def test_ogg_to_wav_uses_ffmpeg_when_available(self):
        from support.core import stt
        with mock.patch("shutil.which", return_value="/usr/bin/ffmpeg"), \
             mock.patch("subprocess.run", return_value=SimpleNamespace(
                 returncode=0, stdout=b"RIFFxxxxWAVEpayload")):
            self.assertEqual(stt.ogg_to_wav(b"OggS"), b"RIFFxxxxWAVEpayload")
        with mock.patch("shutil.which", return_value=None):
            self.assertEqual(stt.ogg_to_wav(b"OggS"), b"OggS")

    def test_transcribe_posts_audio_and_returns_text(self):
        from support.core import stt

        class FakeResponse:
            status = 200
            def __init__(self, payload):
                self._payload = payload
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            async def text(self):
                return ""
            async def json(self, content_type=None):
                return self._payload

        class FakeSession:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def post(self, url, headers=None, data=None):
                self.url = url
                self.headers = headers
                self.data = data
                return FakeResponse({"text": "  Помогите с водой  "})

        bot = SimpleNamespace(
            get_file=mock.AsyncMock(return_value="file-1"),
            download=mock.AsyncMock(return_value=SimpleNamespace(read=lambda: b"OggSdata")),
        )
        with mock.patch("aiohttp.ClientSession", FakeSession) as _unused, \
             mock.patch("shutil.which", return_value=None):
            result = run(stt.transcribe(bot, "file-1", "https://ai.starimg.ru/v1/", "sk-test"))
        self.assertEqual(result, "Помогите с водой")
        bot.get_file.assert_awaited_once_with("file-1")

    def test_transcribe_disabled_without_credentials(self):
        from support.core import stt
        bot = SimpleNamespace(get_file=mock.AsyncMock(), download=mock.AsyncMock())
        self.assertEqual(run(stt.transcribe(bot, "f", "", "")), "")
        bot.get_file.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
