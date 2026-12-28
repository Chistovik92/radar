#!/usr/bin/env python3
"""Офлайн-проверки P2 музыкального раздела (6.0.4+).

Покрывают: пагинацию избранного и истории, очереди «Слушать следующий»
для топов/избранного/истории/случайного, повторную проверку квоты перед
сохранением, ограничение синхронного yt-dlp по времени и лимит 64 байта
на callback_data. Сеть, FFmpeg и Telegram не используются.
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

from radar import features, music, music_social as social  # noqa: E402
from radar.handlers import music as local_music  # noqa: E402
from radar.handlers import music_search as search  # noqa: E402
from radar.handlers import music_social as social_h  # noqa: E402


def run(coro):
    return asyncio.run(coro)


async def _return(value):
    return value


async def _read_bytes(*args, **kwargs):
    return b"audio-bytes"


class _State:
    def __init__(self, data=None):
        self.data = dict(data or {})

    async def get_data(self):
        return dict(self.data)

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def clear(self):
        self.data.clear()


def _call(data="msc:menu", uid=42):
    call = mock.Mock(data=data, from_user=mock.Mock(id=uid))
    call.message = mock.Mock()
    call.message.chat = mock.Mock(id=uid)
    call.answer = mock.AsyncMock()
    call.bot = mock.Mock()
    call.bot.send_message = mock.AsyncMock()
    call.bot.send_audio = mock.AsyncMock()
    call.bot.send_document = mock.AsyncMock()
    return call


def _all_callbacks(markup):
    return [button.callback_data for row in markup.inline_keyboard
            for button in row if button.callback_data]


class SavedAndHistoryPagination(unittest.TestCase):
    def setUp(self):
        self._original = features.snapshot()
        features.apply({"music": True, "music_search": True})
        self.catalog = {f"t{i}": {"id": f"t{i}", "artist": "A", "title": f"Title {i}"}
                        for i in range(120)}

    def tearDown(self):
        features.apply(self._original)

    def test_saved_paginates_and_sets_queue(self):
        user = {"id": 42, "music": {"saved": [f"t{i}" for i in range(120)]}}
        call, state = _call("msc:saved"), _State()
        catalog_get = mock.AsyncMock(side_effect=lambda tid: self.catalog[tid])
        with mock.patch.object(search.musicsearch, "catalog_get", catalog_get), \
             mock.patch.object(search, "safe_edit", mock.AsyncMock()) as edit:
            run(search.saved(call, user, state))
        kb = edit.call_args.args[2]
        callbacks = _all_callbacks(kb)
        self.assertEqual(len([c for c in callbacks if c.startswith("msc:track:")]), 50)
        self.assertIn("msc:savedpage:2", callbacks)
        self.assertIn("msc:queue:saved", callbacks)
        self.assertEqual(state.data["music_queue"], [f"t{i}" for i in range(50)])
        self.assertEqual(state.data["music_queue_key"], "music_queue:saved:1")

        call2 = _call("msc:savedpage:2")
        with mock.patch.object(search.musicsearch, "catalog_get", catalog_get), \
             mock.patch.object(search, "safe_edit", mock.AsyncMock()) as edit2:
            run(search.saved_page(call2, user, state))
        callbacks2 = _all_callbacks(edit2.call_args.args[2])
        self.assertIn("msc:savedpage:1", callbacks2)
        self.assertIn("msc:savedpage:3", callbacks2)
        self.assertEqual(state.data["music_queue"], [f"t{i}" for i in range(50, 100)])
        self.assertEqual(state.data["music_saved_page"], 2)
        for payload in callbacks + callbacks2:
            self.assertLessEqual(len(payload.encode("utf-8")), 64)

    def test_history_paginates_and_sets_queue(self):
        user = {"id": 42}
        now = 1798487608
        user["music"] = {"history": [{"track_id": f"t{i}", "at": now} for i in range(105)]}
        call, state = _call("msc:history"), _State()
        catalog_get = mock.AsyncMock(side_effect=lambda tid: self.catalog[tid])
        with mock.patch.object(search.musicsearch, "catalog_get", catalog_get), \
             mock.patch.object(search, "safe_edit", mock.AsyncMock()) as edit:
            run(search.history(call, user, state))
        callbacks = _all_callbacks(edit.call_args.args[2])
        self.assertEqual(len([c for c in callbacks if c.startswith("msc:track:")]), 50)
        self.assertIn("msc:histpage:2", callbacks)
        self.assertIn("msc:queue:history", callbacks)
        self.assertEqual(state.data["music_queue_key"], "music_queue:history:1")

        call2 = _call("msc:histpage:3")
        with mock.patch.object(search.musicsearch, "catalog_get", catalog_get), \
             mock.patch.object(search, "safe_edit", mock.AsyncMock()) as edit2:
            run(search.history_page(call2, user, state))
        callbacks2 = _all_callbacks(edit2.call_args.args[2])
        self.assertIn("msc:histpage:2", callbacks2)
        self.assertNotIn("msc:histpage:4", callbacks2)
        self.assertEqual(len(state.data["music_queue"]), 5)
        for payload in callbacks + callbacks2:
            self.assertLessEqual(len(payload.encode("utf-8")), 64)

    def test_queue_play_uses_current_list_and_msc_next(self):
        state = _State({"music_queue": ["a", "b", "c"],
                        "music_queue_index": 0,
                        "music_queue_key": "music_queue:saved:1"})
        call = _call("msc:queue:saved")
        with mock.patch.object(search, "send_track", mock.AsyncMock()) as send, \
             mock.patch.object(search.musicsearch, "catalog_get",
                               mock.AsyncMock(return_value={"title": "A"})), \
             mock.patch.object(search, "track_kb",
                               mock.AsyncMock(return_value=mock.Mock())) as kb:
            run(search.play_saved_queue(call, {"id": 42}, state))
        send.assert_awaited_once()
        self.assertEqual(send.call_args.args[2], "a")
        self.assertEqual(kb.call_args.kwargs["next_cb"], "msc:next")
        self.assertIsNotNone(call.bot.send_message.call_args.kwargs["reply_markup"])

        next_call = _call("msc:next")
        with mock.patch.object(search, "send_track", mock.AsyncMock()) as send2, \
             mock.patch.object(search.musicsearch, "catalog_get",
                               mock.AsyncMock(return_value={"title": "B"})), \
             mock.patch.object(search, "track_kb",
                               mock.AsyncMock(return_value=mock.Mock())) as kb2:
            run(search.play_next(next_call, {"id": 42}, state))
        self.assertEqual(send2.call_args.args[2], "b")
        self.assertEqual(state.data["music_queue_index"], 1)
        self.assertEqual(kb2.call_args.kwargs["next_cb"], "msc:next")

    def test_tops_and_random_set_queue(self):
        state = _State()
        call = _call("mss:tops")
        tracks = [{"id": "x1", "title": "One"}, {"id": "x2", "title": "Two"}]
        with mock.patch.object(social_h.social, "top_tracks",
                               mock.AsyncMock(return_value=tracks)), \
             mock.patch.object(social_h, "_edit_or_send", mock.AsyncMock()):
            run(social_h.tops(call, state))
        self.assertEqual(state.data["music_queue"], ["x1", "x2"])
        self.assertEqual(state.data["music_queue_key"], "music_queue:tops:1")

        rnd_call, rnd_state = _call("msc:random"), _State()
        with mock.patch.object(search.social, "random_track",
                               mock.AsyncMock(return_value={"id": "r1", "title": "R"})), \
             mock.patch.object(search, "safe_edit", mock.AsyncMock()), \
             mock.patch.object(search, "track_kb",
                               mock.AsyncMock(return_value=mock.Mock())):
            run(search.random_track(rnd_call, {"id": 42}, "user", rnd_state))
        self.assertEqual(rnd_state.data["music_queue"], ["r1"])
        self.assertEqual(rnd_state.data["music_queue_key"], "music_queue:random:1")


class StorageLimitRecheck(unittest.TestCase):
    def setUp(self):
        self._original = features.snapshot()
        features.apply({"music": True, "music_search": True})

    def tearDown(self):
        features.apply(self._original)

    def test_take_track_rechecks_limit_after_download(self):
        user = {"id": 42}
        for i in range(music.FREE_TRACKS - 1):
            music.add_track(user, f"old{i}", name="Old", ext=".mp3", size=1)

        def grow_during_download(*args, **kwargs):
            music.add_track(user, "concurrent", name="Concurrent", ext=".mp3", size=1)
            return mock.Mock(read=lambda: b"audio-bytes")

        message = mock.Mock()
        message.audio = mock.Mock(file_id="fid", file_name="song.mp3",
                                  file_size=1024)
        message.from_user = mock.Mock(id=42)
        message.bot = mock.Mock()
        message.bot.get_file = mock.AsyncMock(return_value=mock.Mock(file_path="p"))
        message.bot.download_file = mock.AsyncMock(side_effect=grow_during_download)
        message.answer = mock.AsyncMock()
        with mock.patch.object(local_music.music, "store",
                               mock.AsyncMock()) as store, \
             mock.patch.object(local_music.storage, "save", mock.AsyncMock()) as save:
            run(local_music.take_track(message, user, "user"))
        store.assert_not_awaited()
        save.assert_not_awaited()
        self.assertEqual(len(music.tracks_of(user)), music.FREE_TRACKS)
        self.assertIn("Бесплатно", message.answer.call_args.args[0])

    def test_save_to_local_rechecks_limit_after_download(self):
        user = {"id": 42}
        for i in range(music.FREE_TRACKS - 1):
            music.add_track(user, f"old{i}", name="Old", ext=".mp3", size=1)

        call = _call("mss:tolocal:c1")
        async def grow(*args, **kwargs):
            music.add_track(user, "concurrent", name="Concurrent", ext=".mp3", size=1)
            return b"audio-bytes", ".mp3"

        state = _State()
        with mock.patch.object(search.musicsearch, "catalog_get",
                               mock.AsyncMock(return_value={"title": "T"})), \
             mock.patch.object(search.storage, "save", mock.AsyncMock()) as save, \
             mock.patch.object(search.music, "store", mock.AsyncMock()) as store, \
             mock.patch.object(search, "_download_track_payload", grow), \
             mock.patch.object(search.subscription, "active", side_effect=[True, True, False]):
            run(search.save_to_local(call, user, "user", state))
        store.assert_not_awaited()
        save.assert_not_awaited()
        self.assertEqual(len(music.tracks_of(user)), music.FREE_TRACKS)
        self.assertIn("Хранилище заполнено", call.message.edit_text.call_args.args[0])


class BoundedDownload(unittest.TestCase):
    def test_timeout_cancels_task_and_releases_semaphore(self):
        started = asyncio.Event()

        class StuckClient:
            async def download_track(self, track_id, *args, **kwargs):
                started.set()
                await asyncio.sleep(60)

        async def scenario():
            timeout = search.DOWNLOAD_TIMEOUT
            grace = search.YTDLP_THREAD_GRACE
            search.DOWNLOAD_TIMEOUT = 0.02
            search.YTDLP_THREAD_GRACE = 0.02
            try:
                async with search._downloads:
                    with self.assertRaises(asyncio.TimeoutError):
                        await search._bounded_download(StuckClient(), "stuck")
                await started.wait()
                return search._downloads.locked()
            finally:
                search.DOWNLOAD_TIMEOUT = timeout
                search.YTDLP_THREAD_GRACE = grace

        self.assertFalse(run(scenario()))


class MetaAtomicityOffline(unittest.TestCase):
    def test_cross_key_updates_keep_lock_free(self):
        values = {}

        async def get(key, default=None):
            return values.get(key, default)

        async def set_value(key, value):
            values[key] = value

        with mock.patch.object(social.storage, "meta_get", get), \
             mock.patch.object(social.storage, "meta_set", set_value):
            run(social.toggle_like("t1", 1))
            run(social.toggle_dislike("t1", 1))
            run(social.register_view("t1"))
            created = run(social.create_public_playlist(1, "Плейлист"))
            self.assertIsNotNone(created)
            self.assertTrue(run(social.toggle_public_track(created["id"], 1, "t1")))
            self.assertEqual(run(social.reaction_counts("t1")), (0, 1))
        self.assertFalse(social._lock.locked())
        self.assertIsNone(social._lock_owner)
        self.assertEqual(social._lock_depth, 0)


if __name__ == "__main__":
    unittest.main()
