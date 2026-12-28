#!/usr/bin/env python3
"""Офлайн-проверки жёсткого таймаута синхронного yt-dlp в musicsearch.

Покрывают первопричину зависания: ``run_in_executor`` не прерывается отменой
корутины, поэтому таймаут выставляется внутри ``musicsearch`` с ограничением
времени жизни потока, отменой poller и исключением ``TrackUnavailable("TIMEOUT")``.
Сеть, FFmpeg и Telegram не используются.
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
import threading
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import musicsearch as ms  # noqa: E402


def run(coro):
    return asyncio.run(coro)


class _TimeoutScope:
    def __init__(self, timeout: float, grace: float):
        self.timeout = timeout
        self.grace = grace

    def __enter__(self):
        self._old = (ms.DOWNLOAD_TIMEOUT, ms.YTDLP_THREAD_GRACE)
        ms.DOWNLOAD_TIMEOUT = self.timeout
        ms.YTDLP_THREAD_GRACE = self.grace
        return self

    def __exit__(self, *args):
        ms.DOWNLOAD_TIMEOUT, ms.YTDLP_THREAD_GRACE = self._old
        return False


def _fake_ytdlp(on_download=None, on_init=None):
    """Миниатюрная заглушка yt_dlp без сети и реального модуля."""
    class YoutubeDL:
        def __init__(self, opts):
            self.opts = opts
            if on_init is not None:
                on_init(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def download(self, urls):
            if on_download is not None:
                return on_download(self, urls)
            return 0

    mod = types.ModuleType("yt_dlp")
    mod.YoutubeDL = YoutubeDL
    return mod, YoutubeDL


class BoundedExecutorTests(unittest.TestCase):
    def test_stuck_sync_call_raises_timeout_and_cancels_future(self):
        started = threading.Event()
        release = threading.Event()
        cancelled = threading.Event()

        def stuck():
            started.set()
            release.wait(5)
            return 0

        class TrackableFuture:
            """Обертка future, фиксирующая вызов cancel() после grace."""
            def __init__(self, inner):
                self._inner = inner

            def cancel(self):
                cancelled.set()
                return self._inner.cancel()

            def done(self):
                return self._inner.done()

            def __await__(self):
                return self._inner.__await__()

        async def scenario():
            loop = asyncio.get_running_loop()
            real_run = loop.run_in_executor
            holder = {}

            def fake_run(executor, func, *args):
                fut = real_run(executor, func, *args)
                holder["future"] = fut
                return TrackableFuture(fut)

            with mock.patch.object(loop, "run_in_executor", side_effect=fake_run):
                try:
                    with self.assertRaises(ms.TrackUnavailable) as ctx:
                        await ms.MusicSearchClient._bounded_executor(
                            loop, stuck, timeout=0.02, grace=0.02, state={}
                        )
                    self.assertEqual(str(ctx.exception), "TIMEOUT")
                finally:
                    release.set()
                    try:
                        await holder["future"]
                    except asyncio.CancelledError:
                        pass

        started_at = time.monotonic()
        run(scenario())
        elapsed = time.monotonic() - started_at
        self.assertTrue(started.is_set())
        self.assertLess(elapsed, 2.0)
        self.assertTrue(cancelled.is_set())

    def test_sync_call_finishes_in_time(self):
        async def scenario():
            loop = asyncio.get_running_loop()
            result = await ms.MusicSearchClient._bounded_executor(
                loop, lambda: 0, timeout=1.0, grace=0.02
            )
            self.assertEqual(result, 0)

        run(scenario())

    def test_grace_allows_cooperative_download_to_exit(self):
        """Флаг отмены в state вызывает выход из потока в пределах grace."""
        state = {"cancel": False}
        entered = threading.Event()
        exited = threading.Event()

        def cooperative():
            entered.set()
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if state["cancel"]:
                    exited.set()
                    return 1
                time.sleep(0.01)
            return 1

        async def scenario():
            loop = asyncio.get_running_loop()
            with self.assertRaises(ms.TrackUnavailable) as ctx:
                await ms.MusicSearchClient._bounded_executor(
                    loop, cooperative, timeout=0.02, grace=0.5, state=state
                )
            self.assertEqual(str(ctx.exception), "TIMEOUT")

        started_at = time.monotonic()
        run(scenario())
        self.assertLess(time.monotonic() - started_at, 1.5)
        self.assertTrue(entered.is_set())
        self.assertTrue(exited.is_set())
        self.assertTrue(state["cancel"])


class YtdlpDownloadTimeoutTests(unittest.TestCase):
    def test_stuck_download_raises_track_unavailable_timeout(self):
        started = threading.Event()

        def download(ydl, _urls):
            started.set()
            # Зависший sync-вызов не проверяет флаг отмены и не вызывает хуки.
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                time.sleep(0.01)
            return 0

        mod, YoutubeDL = _fake_ytdlp(on_download=download)
        with mock.patch.dict(sys.modules, {"yt_dlp": mod}), _TimeoutScope(0.02, 0.02):
            async def scenario():
                client = ms.MusicSearchClient()
                started_at = time.monotonic()
                with self.assertRaises(ms.TrackUnavailable) as ctx:
                    await client._download_with_ytdlp({"filesize": 1000})
                self.assertEqual(str(ctx.exception), "TIMEOUT")
                return time.monotonic() - started_at

            elapsed = run(scenario())
        self.assertLess(elapsed, 2.0)
        self.assertTrue(started.is_set())

    def test_poller_is_cancelled_on_timeout(self):
        poller_calls = []
        progress_calls = 0
        release = threading.Event()

        async def progress(_done, _total):
            nonlocal progress_calls
            progress_calls += 1

        def download(_ydl, _urls):
            release.wait(5)
            return 0

        mod, YoutubeDL = _fake_ytdlp(on_download=download)

        async def scenario():
            loop = asyncio.get_running_loop()
            real_create_task = loop.create_task

            def tracking_create_task(coro, *args, **kwargs):
                task = real_create_task(coro, *args, **kwargs)
                poller_calls.append(task)
                return task

            with mock.patch.object(loop, "create_task", side_effect=tracking_create_task), \
                 mock.patch.dict(sys.modules, {"yt_dlp": mod}), _TimeoutScope(0.02, 0.02):
                try:
                    with self.assertRaises(ms.TrackUnavailable) as ctx:
                        await ms.MusicSearchClient()._download_with_ytdlp(
                            {"filesize": 1000}, progress
                        )
                    self.assertEqual(str(ctx.exception), "TIMEOUT")
                    # Первая задача — poller; вторая — wait_for внутри _bounded_executor.
                    pollers = [t for t in poller_calls if t.get_coro().__name__ == "poll"]
                    self.assertEqual(len(pollers), 1)
                    self.assertTrue(pollers[0].cancelled())
                    self.assertLessEqual(progress_calls, 2)
                finally:
                    release.set()
                    await asyncio.sleep(0)

        run(scenario())

    def test_outer_cancellation_stops_poller(self):
        started = threading.Event()
        release = threading.Event()

        def download(_ydl, _urls):
            started.set()
            release.wait(5)
            return 0

        mod, YoutubeDL = _fake_ytdlp(on_download=download)

        async def scenario():
            loop = asyncio.get_running_loop()
            real_create_task = loop.create_task
            created = []

            def tracking_create_task(coro, *args, **kwargs):
                task = real_create_task(coro, *args, **kwargs)
                created.append(task)
                return task

            with mock.patch.object(loop, "create_task", side_effect=tracking_create_task), \
                 mock.patch.dict(sys.modules, {"yt_dlp": mod}), _TimeoutScope(5.0, 0.02):
                task = asyncio.ensure_future(
                    ms.MusicSearchClient()._download_with_ytdlp({"filesize": 1000})
                )
                for _ in range(50):
                    if started.is_set():
                        break
                    await asyncio.sleep(0.01)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                pollers = [t for t in created if t.get_coro().__name__ == "poll"]
                self.assertEqual(len(pollers), 1)
                self.assertTrue(pollers[0].cancelled())
                release.set()

        run(scenario())

    def test_progress_hook_aborts_stuck_download_within_grace(self):
        """Флаг cancel в progress_hooks позволяет потоку выйти до конца grace."""
        entered = threading.Event()
        exited = threading.Event()

        def download(ydl, _urls):
            entered.set()
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                try:
                    for hook in ydl.opts["progress_hooks"]:
                        hook({"status": "downloading", "downloaded_bytes": 10})
                except ms.TrackUnavailable as exc:
                    self.assertEqual(str(exc), "TIMEOUT")
                    exited.set()
                    return 1
                time.sleep(0.01)
            return 1

        mod, YoutubeDL = _fake_ytdlp(on_download=download)

        async def scenario():
            with self.assertRaises(ms.TrackUnavailable) as ctx:
                await ms.MusicSearchClient()._download_with_ytdlp({"filesize": 1000})
            self.assertEqual(str(ctx.exception), "TIMEOUT")

        started_at = time.monotonic()
        with mock.patch.dict(sys.modules, {"yt_dlp": mod}), _TimeoutScope(0.02, 0.5):
            run(scenario())
        self.assertLess(time.monotonic() - started_at, 1.5)
        self.assertTrue(entered.is_set())
        self.assertTrue(exited.is_set())

    def test_ydl_opts_are_bounded(self):
        opts = ms.MusicSearchClient()._ydl_opts()
        self.assertLessEqual(opts["socket_timeout"], 15)
        self.assertLessEqual(opts["retries"], 3)
        self.assertEqual(opts["socket_timeout"], min(15, max(1, int(ms.DOWNLOAD_TIMEOUT / 4))))
        self.assertEqual(opts["retries"], min(ms.DL_RETRIES, 3))


if __name__ == "__main__":
    unittest.main()
