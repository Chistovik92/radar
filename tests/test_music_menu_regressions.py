#!/usr/bin/env python3
"""Регрессионные проверки маршрутов меню и музыкальных сценариев (6.0.4+).

Закрепляет: разрыв цикла mus:menu ↔ msc:menu, фильтр callback_query по
приватному чату, отсутствие перехвата /vpn партнёрками, лимит 64 байта
на callback_data для кириллических запросов, кнопки «Слушать следующий»
и «Слушать всё», учёт лайков в топе и флаги по умолчанию.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import features, keyboards  # noqa: E402
from radar.handlers import music_social, music_search  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def read(*parts: str) -> str:
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


class MenuRouting(unittest.TestCase):
    def setUp(self) -> None:
        self._original = features.snapshot()

    def tearDown(self) -> None:
        features.apply(self._original)

    def test_callbacks_are_private_only(self):
        """CallbackQuery.chat не существует: фильтр обязан смотреть в message.chat.

        В 6.0.4–6.0.5 стояло F.chat.type == "private" и отсекало все кнопки
        меню без единой ошибки в логах.
        """
        source = read("radar", "handlers", "__init__.py")
        self.assertIn('module.router.callback_query.filter(lambda event: _chat_type(event) == "private")',
                      source)
        self.assertNotIn('callback_query.filter(F.chat.type', source)
        self.assertIn('group.router.callback_query.filter(', source)
        self.assertIn("def _chat_type(event: Any)", source)

    def test_vpn_command_is_not_claimed_by_partners(self):
        self.assertIn('Command("partner", "partners")',
                      read("radar", "handlers", "partners.py"))

    def test_vpn_command_has_own_handler(self):
        self.assertIn('Command("vpn")', read("radar", "handlers", "vpn.py"))

    def test_music_button_reaches_local_library_when_both_flags_on(self):
        features.apply({"music": True, "music_search": True})
        buttons = [b.callback_data for row in keyboards.main_menu("user").inline_keyboard
                   for b in row]
        self.assertIn("mus:menu", buttons)
        self.assertIn('if features.enabled("music"):',
                      read("radar", "handlers", "music.py"))

    def test_promo_row_respects_promo_button_flag(self):
        features.apply({"partners": True, "promo_button": False})
        self.assertEqual(keyboards.promo_row(), [])
        features.apply({"partners": True, "promo_button": True})
        self.assertEqual(keyboards.promo_row()[0].callback_data, "menu:partners")

    def test_music_flags_on_by_default(self):
        fresh = {f.key: f.default for f in features.FLAGS}
        for key in ("music", "music_search", "media_download", "music_meta",
                    "music_cloud"):
            self.assertTrue(fresh[key], key)


class MusicCatalog(unittest.TestCase):
    def test_recent_query_callback_fits_telegram_limit(self):
        call = mock.Mock()
        call.answer = mock.AsyncMock()
        with mock.patch.object(music_search.social, "recent_queries",
                               return_value=["привет мир " * 20]), \
             mock.patch.object(music_search, "safe_edit", mock.AsyncMock()) as edit:
            run(music_search.ask_query(call, {"id": 42}))
        kb = edit.call_args.args[2]
        payloads = [b.callback_data for row in kb.inline_keyboard for b in row
                    if (b.callback_data or "").startswith("msc:q:")]
        self.assertTrue(payloads)
        for payload in payloads:
            self.assertLessEqual(len(payload.encode("utf-8")), 64)

    def test_track_card_offers_next_button_when_queue_has_more(self):
        user = {"id": 42}
        call = mock.Mock(data="msc:track:one", from_user=mock.Mock(id=42))
        call.answer = mock.AsyncMock()
        state = mock.Mock()
        state.get_data = mock.AsyncMock(return_value={
            "music_queue": ["one", "two"], "music_queue_index": 0,
        })
        state.update_data = mock.AsyncMock()
        with mock.patch.object(music_search.musicsearch, "catalog_get",
                               mock.AsyncMock(return_value={"id": "one", "title": "A"})), \
             mock.patch.object(music_search.social, "reaction_state",
                               mock.AsyncMock(return_value={"likes": 0, "dislikes": 0,
                                                            "views": 0, "liked": 0,
                                                            "disliked": 0})), \
             mock.patch.object(music_search, "safe_edit", mock.AsyncMock()) as edit:
            run(music_search.track_card(call, user, "user", state))
        kb = edit.call_args.args[2]
        payloads = [b.callback_data for row in kb.inline_keyboard for b in row]
        self.assertIn("msc:next", payloads)
        edit.assert_awaited_once()

    def test_playlist_play_all_uses_queue(self):
        user = {"id": 42}
        call = mock.Mock(data="mss:playall:pl1", from_user=mock.Mock(id=42))
        call.answer = mock.AsyncMock()
        state = mock.Mock()
        state.update_data = mock.AsyncMock()
        with mock.patch.object(music_social.social, "public_playlist_view",
                               mock.AsyncMock(return_value={
                                   "id": "pl1", "tracks": ["a", "b"],
                               })), \
             mock.patch.object(music_social.search, "send_track", mock.AsyncMock()) as send, \
             mock.patch.object(music_social.musicsearch, "catalog_get",
                               mock.AsyncMock(return_value=None)):
            run(music_social.playlist_play_all(call, user, state))
        self.assertEqual(state.update_data.call_args.kwargs["music_queue"], ["a", "b"])
        send.assert_awaited_once()
        self.assertEqual(send.call_args.args[2], "a")

    def test_playlist_like_reports_missing(self):
        call = mock.Mock(data="mss:pllike:missing", from_user=mock.Mock(id=42))
        call.answer = mock.AsyncMock()
        with mock.patch.object(music_social.social, "toggle_playlist_like",
                               mock.AsyncMock(return_value=None)):
            run(music_social.playlist_like(call))
        self.assertEqual(call.answer.call_args.args[0], "Плейлист недоступен.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
