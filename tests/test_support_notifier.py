#!/usr/bin/env python3
"""Регрессионные тесты 6.1.2: доступ модератора и уведомления о поддержке."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from radar import support_notifier


class _MetaRow:
    """Заглушка ORM-модели Meta при работе без установленного SQLAlchemy."""

    def __init__(self, key: str = "", value: dict | None = None) -> None:
        self.key = key
        self.value = value if value is not None else {}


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
        from support.db.models import Meta

        meta_seen = {}

        class FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

            async def get(self, _model, key):
                return meta_seen.get(key)

            def add(self, row):
                meta_seen[row.key] = row

        class FakeRepo:
            class db:
                @staticmethod
                def session():
                    return FakeSession()

        ticket = SimpleNamespace(subject="Помогите", id=7, created_at=None)
        message = SimpleNamespace(id=42, body="Здравствуйте", kind="text",
                                  attachment_name="", sender_id=101, ticket=ticket)
        sent = []

        async def fake_send(uid, text):
            sent.append((uid, text))
            return True

        with mock.patch("support.db.models.Meta", _MetaRow, create=True), \
             mock.patch.object(support_notifier, "_last_id", return_value=0), \
             mock.patch.object(support_notifier, "_unnotified", return_value=[(message, ticket)]), \
             mock.patch.object(support_notifier, "recipient_ids", return_value=["2", "3"]), \
             mock.patch("support.db.repo.ticket_number", return_value="#2026-7"):
            count = asyncio.run(support_notifier.poll_once(FakeRepo(), fake_send))

        self.assertEqual(count, 2)
        self.assertEqual([uid for uid, _text in sent], ["2", "3"])
        self.assertIn("#2026-7", sent[0][1])
        self.assertIn("Здравствуйте", sent[0][1])


class PanelModeratorTest(unittest.TestCase):
    def test_support_db_path_prefers_shared_support_dir(self) -> None:
        from radar.web import support_tickets

        with mock.patch.dict(os.environ, {"SUPPORT_DATABASE_URL": "", "SUPPORT_DB_FILE": "data/support.db"}, clear=False), \
             mock.patch.object(support_tickets.os.path, "isfile", side_effect=lambda p: p.replace("\\", "/").endswith("data/support/support.db")):
            self.assertTrue(support_tickets.available())
            self.assertTrue(support_tickets._support_url().replace("\\", "/").endswith("data/support/support.db"))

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
