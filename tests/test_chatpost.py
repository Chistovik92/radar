#!/usr/bin/env python3
"""Объявления в группы: что проверяется до отправки (с 4.9.8.14).

Сообщение уходит от имени бота и не отзывается, поэтому все проверки,
которые можно сделать заранее, сделаны заранее — и проверены здесь.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import chatpost, features, roles  # noqa: E402
from radar.handlers import chats  # noqa: E402


class ValidationTests(unittest.TestCase):
    def test_empty_rejected(self):
        ok, reason = chatpost.validate("   ")
        self.assertFalse(ok)
        self.assertIn("Пустое", reason)

    def test_too_long_rejected(self):
        ok, reason = chatpost.validate("а" * (chatpost.MAX_LENGTH + 1))
        self.assertFalse(ok)
        self.assertIn("Слишком длинно", reason)

    def test_plain_text_accepted(self):
        self.assertEqual(chatpost.validate("Завтра отключат воду"), (True, ""))

    def test_telegram_markup_accepted(self):
        text = '<b>Важно</b>: <a href="https://example.com">подробности</a>'
        self.assertEqual(chatpost.validate(text), (True, ""))

    def test_unknown_markup_rejected(self):
        """Тег, которого Telegram не знает, — это не разметка, а отказ
        на отправке: объявление не уйдёт совсем."""
        ok, reason = chatpost.validate("<marquee>бегущая строка</marquee>")
        self.assertFalse(ok)
        self.assertIn("marquee", reason)

    def test_event_handler_attribute_rejected(self):
        """Атрибуты не проверялись вовсе — XSS в превью панели."""
        ok, reason = chatpost.validate(
            '<b onmouseover="alert(1)">Вода</b>'
        )
        self.assertFalse(ok)
        self.assertIn("onmouseover", reason)

    def test_javascript_href_rejected(self):
        self.assertFalse(chatpost.validate(
            '<a href="javascript:alert(1)">ссылка</a>')[0])

    def test_safe_href_and_spoiler_accepted(self):
        self.assertTrue(chatpost.validate(
            '<a href="https://example.com">ссылка</a> '
            '<span class="tg-spoiler">секрет</span>')[0])

    def test_closing_tags_counted_once(self):
        self.assertEqual(chatpost.unsupported_tags("<b>x</b><i>y</i>"), [])

    def test_slash_in_tag_name_vectors_rejected(self):
        """<svg/onload=…> и <img/src=…/onerror=…> не должны проходить
        проверку: старая регулярка требовала пробел перед атрибутами."""
        for payload in ("<svg/onload=alert(1)>",
                        "<img/src=x/onerror=alert(1)>"):
            with self.subTest(payload=payload):
                ok, reason = chatpost.validate(payload)
                self.assertFalse(ok)
                self.assertIn("svg" if "svg" in payload else "img", reason)
                shown = chatpost.preview(chatpost.Draft(
                    chat_id=-100, title="Двор", text=payload))
                self.assertIn("&lt;", shown)
                self.assertNotIn("<svg", shown)
                self.assertNotIn("<img", shown)

    def test_slash_before_attribute_vector_rejected(self):
        """<a/href="javascript:alert(1)"> и <a href="https://t.me/x"/onclick=…>
        обходили проверку атрибутов через слеш вместо пробела."""
        for payload, expected in (
            ('<a/href="javascript:alert(1)">x</a>', "href"),
            ('<a href="https://t.me/x"/onclick="alert(1)">', "onclick"),
        ):
            with self.subTest(payload=payload):
                ok, reason = chatpost.validate(payload)
                self.assertFalse(ok)
                self.assertIn(expected, reason)
                shown = chatpost.preview(chatpost.Draft(
                    chat_id=-100, title="Двор", text=payload))
                self.assertIn("&lt;a", shown)
                self.assertNotIn("<a", shown)
                self.assertNotIn("<a/", shown)


class DraftTests(unittest.TestCase):
    def test_preview_shows_text_as_is(self):
        draft = chatpost.Draft(chat_id=-100, title="Двор", text="<b>Вода</b>")
        shown = chatpost.preview(draft)
        self.assertIn("<b>Вода</b>", shown)
        self.assertIn("Двор", shown)
        self.assertIn("не отзывается", shown)

    def test_preview_escapes_chat_title(self):
        draft = chatpost.Draft(
            chat_id=-100, title='<img src=x onerror="alert(1)">',
            text="<b>Вода</b>",
        )
        shown = chatpost.preview(draft)
        self.assertNotIn("<img", shown)
        self.assertIn("&lt;img", shown)

    def test_forgotten_draft_expires(self):
        """Забытый черновик не должен уйти в группу через сутки."""
        draft = chatpost.Draft(chat_id=-100, title="Двор", text="текст",
                               created=time.time() - chatpost.DRAFT_TTL - 1)
        self.assertTrue(draft.expired())
        self.assertFalse(chatpost.Draft(chat_id=-100, title="Двор",
                                        text="текст").expired())


class AccessTests(unittest.TestCase):
    """Право писать в группы — только у суперадминистратора и по флагу."""

    def setUp(self) -> None:
        features.set_local("chat_post", True)

    def tearDown(self) -> None:
        features.apply({})

    def test_superadmin_allowed(self):
        self.assertTrue(chats.can_post(roles.SUPERADMIN))

    def test_admin_denied(self):
        self.assertFalse(chats.can_post(roles.ADMIN))

    def test_user_denied(self):
        self.assertFalse(chats.can_post(roles.USER))

    def test_flag_off_denies_everyone(self):
        features.set_local("chat_post", False)
        self.assertFalse(chats.can_post(roles.SUPERADMIN))


if __name__ == "__main__":
    unittest.main()
