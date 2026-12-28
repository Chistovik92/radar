#!/usr/bin/env python3
"""Офлайн-тесты чистых хелперов обработчиков загрузки медиа.

Ни сети, ни Telegram, ни yt-dlp: проверяем форматирование, клавиатуры,
расчёт пределов загрузки, каскад клиентов и выбор файла после склейки.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import media  # noqa: E402
from radar.handlers import media_format as fmt  # noqa: E402
from radar.handlers import media_helpers as helpers  # noqa: E402
from radar.handlers import media as handlers_media  # noqa: E402


class ReexportTests(unittest.TestCase):
    """`from radar.handlers.media import ...` продолжает работать."""

    def test_helpers_reexported(self):
        for name in ("_allowed", "_keyboard", "_cleanup_pending", "_swallow_result",
                     "_drop_note", "_size_worst_case", "_download_limit_mb",
                     "_probe_cascade", "_probe_cookies", "_download_clients",
                     "_pick_download_path", "_is_probe_timeout"):
            with self.subTest(name=name):
                self.assertTrue(hasattr(handlers_media, name))

    def test_format_helpers_reexported(self):
        for name in ("_size_mb", "_photo_caption", "_document_caption",
                     "_subscription_kb", "_subscription_prompt_text",
                     "_oversize_subscription_text", "_offer_link_text",
                     "_transcode_start_text", "_transcode_progress_text"):
            with self.subTest(name=name):
                self.assertTrue(hasattr(handlers_media, name))

    def test_protected_functions_kept_in_media(self):
        for name in ("_compression_offer", "_drop_note", "apply_media_payment"):
            with self.subTest(name=name):
                self.assertEqual(getattr(handlers_media, name).__module__,
                                 "radar.handlers.media")

    def test_drop_note_signature_compatible(self):
        self.assertEqual(handlers_media._drop_note(), helpers._drop_note())


class CleanupPendingTests(unittest.TestCase):
    def test_expired_removed_and_fresh_kept(self):
        pending = {
            "old": {"created": 100.0},
            "new": {"created": 500.0},
        }
        with mock.patch.object(helpers.time, "time", return_value=600.0):
            helpers._cleanup_pending(pending, ttl=200)
        self.assertNotIn("old", pending)
        self.assertIn("new", pending)


class KeyboardTests(unittest.TestCase):
    def test_warning_mark_for_oversize(self):
        formats = [
            media.Format(label="720p", height=720, size_mb=30.0),
            media.Format(label="1080p", height=1080, size_mb=80.0),
        ]
        kb = helpers._keyboard("tok123", formats, 50)
        rows = kb.inline_keyboard
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][0].callback_data, "med:get:tok123:0")
        self.assertEqual(rows[0][0].text, "720p · ~30 МБ")
        self.assertIn("⚠️", rows[1][0].text)
        self.assertEqual(rows[1][0].callback_data, "med:get:tok123:1")
        self.assertEqual(rows[2][0].callback_data, "med:drop:tok123")

    def test_text_button_and_cancel(self):
        formats = [media.Format(label="720p", height=720)]
        kb = helpers._keyboard("tok", formats, 50, has_text=True)
        self.assertEqual(kb.inline_keyboard[1][0].callback_data, "med:txt:tok")
        self.assertEqual(kb.inline_keyboard[2][0].callback_data, "med:drop:tok")


class DownloadParamsTests(unittest.TestCase):
    def test_size_worst_case_baseline(self):
        chosen = media.Format(label="720p", height=720, size_mb=42.0)
        self.assertEqual(helpers._size_worst_case(chosen, transcode_allowed=True), 42.0)

    def test_size_worst_case_full_source(self):
        chosen = media.Format(label="720p", height=720, size_mb=10.0)
        for kwargs in ({"compress": True}, {"full": True}, {"transcode_allowed": False}):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(
                    helpers._size_worst_case(chosen, **kwargs), 1024.0
                )

    def test_size_worst_case_respects_known_huge_size(self):
        chosen = media.Format(label="1080p", height=1080, size_mb=1800.0)
        self.assertEqual(
            helpers._size_worst_case(chosen, full=True, transcode_allowed=True),
            1800.0,
        )

    def test_download_limit_mb(self):
        self.assertEqual(helpers._download_limit_mb(50, transcode_allowed=True), 50)
        for kwargs in ({"compress": True}, {"full": True}, {"transcode_allowed": False}):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(
                    helpers._download_limit_mb(50, **kwargs), 0
                )

    def test_download_clients(self):
        self.assertIsNone(helpers._download_clients("default"))
        self.assertEqual(helpers._download_clients("cookieless"),
                         media.YOUTUBE_COOKIELESS)
        self.assertEqual(helpers._download_clients(None), media.YOUTUBE_COOKIELESS)

    def test_probe_cascade_order(self):
        cascade = helpers._probe_cascade()
        self.assertEqual([step for step, _ in cascade], ["cookieless", "default"])
        self.assertEqual(cascade[0][1], media.YOUTUBE_COOKIELESS)
        self.assertIsNone(cascade[1][1])

    def test_probe_cookies_first_step_is_cookieless(self):
        self.assertEqual(helpers._probe_cookies("cookieless", "/tmp/cookies.txt"), "")
        self.assertEqual(helpers._probe_cookies("default", "/tmp/cookies.txt"),
                         "/tmp/cookies.txt")

    def test_is_probe_timeout(self):
        self.assertTrue(helpers._is_probe_timeout(TimeoutError()))
        self.assertTrue(helpers._is_probe_timeout(
            RuntimeError("Площадка не ответила вовремя")
        ))
        self.assertFalse(helpers._is_probe_timeout(ValueError("другая ошибка")))

    def test_swallow_result_consumes_exception(self):
        import asyncio

        loop = asyncio.new_event_loop()
        try:
            future = loop.create_future()
            future.set_exception(RuntimeError("ignored"))
            helpers._swallow_result(future)
            self.assertTrue(future.done())
        finally:
            loop.close()


class PickDownloadPathTests(unittest.TestCase):
    def test_existing_direct_path_wins(self):
        exists = lambda path: path == "/tmp/a.webm"
        self.assertEqual(
            helpers._pick_download_path("/tmp/a.webm", "/tmp/b.mp4", exists),
            "/tmp/a.webm",
        )

    def test_hook_path_fallback(self):
        exists = lambda path: path == "/tmp/hook.mp4"
        self.assertEqual(
            helpers._pick_download_path("/tmp/missing.webm", "/tmp/hook.mp4", exists),
            "/tmp/hook.mp4",
        )

    def test_merged_mp4_fallback(self):
        exists = lambda path: path == "/tmp/a.mp4"
        self.assertEqual(
            helpers._pick_download_path("/tmp/a.webm", None, exists),
            "/tmp/a.mp4",
        )

    def test_nothing_exists(self):
        self.assertIsNone(
            helpers._pick_download_path("/tmp/a.webm", "/tmp/b.mp4", lambda _: False)
        )


class FormattingTests(unittest.TestCase):
    def test_size_mb(self):
        self.assertAlmostEqual(fmt._size_mb(2 * 1024 * 1024), 2.0)
        self.assertAlmostEqual(fmt._size_mb(512 * 1024), 0.5)

    def test_photo_caption_escapes_name(self):
        self.assertEqual(fmt._photo_caption("<b>фото</b>", 1024), "🖼 &lt;b&gt;фото&lt;/b&gt;")

    def test_document_caption(self):
        caption = fmt._document_caption("a.jpg", 11 * 1024 * 1024)
        self.assertIn("11.0 МБ", caption)
        self.assertIn("без предпросмотра", caption)

    def test_subscription_kb_callbacks(self):
        kb = fmt._subscription_kb("tok")
        callbacks = [b.callback_data for row in kb.inline_keyboard for b in row]
        self.assertEqual(callbacks, ["sub:menu", "med:back:tok"])
        self.assertEqual(
            [b.callback_data for row in fmt._subscription_kb().inline_keyboard
             for b in row],
            ["sub:menu"],
        )

    def test_compression_back_kb(self):
        kb = fmt._compression_back_kb("tok", [
            [SimpleNamespace(text="x", callback_data="med:zip:tok:0")]
        ])
        self.assertEqual(len(kb.inline_keyboard), 2)
        self.assertEqual(kb.inline_keyboard[1][0].callback_data, "med:back:tok")

    def test_buy_unlimited_kb(self):
        self.assertEqual(fmt._buy_unlimited_kb().inline_keyboard[0][0].callback_data,
                         "sub:menu")

    def test_subscription_prompt_text(self):
        chosen = media.Format(label="1080p", height=1080)
        text = fmt._subscription_prompt_text(chosen, 5, 24)
        self.assertIn("1080p", text)
        self.assertIn("до 5 ГБ на 24 ч", text)

    def test_oversize_subscription_text(self):
        self.assertIn("до 5 ГБ на 24 ч", fmt._oversize_subscription_text(5, 24))

    def test_offer_link_text_escapes(self):
        drop = SimpleNamespace(size_mb=120.0, hours_left=24.0)
        text = fmt._offer_link_text(drop, "<title>", "https://example.com/?a=1&b=2")
        self.assertIn("&lt;title&gt;", text)
        self.assertIn("120 МБ", text)
        self.assertIn("https://example.com/?a=1&amp;b=2", text)

    def test_transcode_texts(self):
        self.assertIn("720p", fmt._transcode_start_text(720, "5 мин"))
        self.assertIn("50%", fmt._transcode_progress_text(720, 0.5, "5 мин"))
        self.assertIn("5 мин", fmt._transcode_progress_text(720, 0.5, "5 мин"))


class MenuTextTests(unittest.TestCase):
    def test_media_menu_text_contains_limit_and_hint(self):
        with mock.patch.object(helpers.config, "uses_local_api", return_value=False):
            text = helpers._media_menu_text()
        self.assertIn(media.SUPPORTED_HINT, text)
        self.assertIn("50 МБ", text)
        self.assertIn("api.telegram.org", text)

    def test_buy_unlimited_and_payment_texts(self):
        self.assertIn("подборки", helpers._buy_unlimited_text())
        self.assertIn("дневного предела", helpers._payment_done_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
