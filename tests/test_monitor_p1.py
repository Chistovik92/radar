#!/usr/bin/env python3
"""Регрессионные тесты P1: тихие часы, источники, погода, удержание, таймауты."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import config, digest, features, monitor, quiet, sources, weather  # noqa: E402
from radar.db import repo as history_repo  # noqa: E402
from radar.matching import Analysis, plan_alerts, plan_alerts_detailed  # noqa: E402

ALL_ON = {"jkh": True, "bpla": True, "mchs": True, "whitelist": True}


def run(coro):
    return asyncio.run(coro)


def loc(name="Чапаева, 12", lat=51.5330, lon=46.0340, city="Саратов",
        street="улица Чапаева", house="12"):
    return {
        "id": name, "name": name, "lat": lat, "lon": lon, "city": city,
        "district": "", "region": "Саратовская область",
        "street": street, "house": house,
    }


def utility(event_id=99, summary="Отключение холодной воды"):
    return Analysis(
        relevant=True, categories=["jkh"], severity="warning", scope="street",
        city="Саратов", streets=[{"street": "улица Чапаева", "houses": ["12"]}],
        summary=summary, source="saratovvodokanal", event_id=event_id,
    )


def military(city="Саратов", event_id=77, categories=("bpla",)):
    return Analysis(
        relevant=True, categories=list(categories), severity="critical",
        scope="city", city=city, summary="Опасность атаки БПЛА",
        source="mchs_saratov", event_id=event_id,
    )


def features_on(*names: str):
    return lambda key: key in names


class QuietBatchTests(unittest.TestCase):
    """Тихие часы проверяются по категориям каждого сообщения, а не батча."""

    def setUp(self):
        quiet.restore([])
        quiet.deliveries.seen.clear()
        self.user = {
            "locs": [loc()],
            "settings": dict(ALL_ON),
            "quiet_from": "23:00",
            "quiet_to": "07:00",
        }
        # 03:00 в Саратове (UTC+4) — 23:00 UTC предыдущего дня
        self.night = datetime(2025, 12, 31, 23, 0, tzinfo=timezone.utc)
        self.morning = datetime(2026, 1, 1, 5, 0, tzinfo=timezone.utc)

    def test_foreign_urgent_does_not_open_gate_for_utility(self):
        foreign = military("Москва")
        item = utility()
        messages, cats, events = plan_alerts_detailed(
            self.user["locs"], self.user["settings"], [foreign, item]
        )
        utility_text = next(text for kind, text in messages if kind == "utility")
        self.assertEqual(cats[utility_text], {"jkh"})
        self.assertEqual(events[utility_text], [item])
        moment = monitor.timezones.local_now(self.user, self.night)
        self.assertTrue(quiet.should_hold(cats[utility_text], self.user, moment))

    def test_urgent_message_passes_during_quiet_hours(self):
        item = military()
        messages, cats, _events = plan_alerts_detailed(
            self.user["locs"], self.user["settings"], [item]
        )
        city_text = next(text for kind, text in messages if kind == "city")
        self.assertIn("bpla", cats[city_text])
        moment = monitor.timezones.local_now(self.user, self.night)
        self.assertFalse(quiet.should_hold(cats[city_text], self.user, moment))

    def test_plan_alerts_signature_preserved(self):
        self.assertEqual(
            plan_alerts(self.user["locs"], ALL_ON, [utility()]),
            plan_alerts_detailed(self.user["locs"], ALL_ON, [utility()])[0],
        )

    def test_history_records_only_delivered_messages(self):
        """Отказавшая отправка не помечается доставкой; успешная — помечается."""
        item = military()
        with mock.patch.object(features, "enabled", side_effect=features_on("history")), \
             mock.patch.object(monitor, "send_html", new=mock.AsyncMock(return_value=False)), \
             mock.patch.object(monitor.asyncio, "sleep", new=mock.AsyncMock()), \
             mock.patch.object(history_repo, "record_delivery", new=mock.AsyncMock()) as record:
            run(monitor.dispatch_user(None, "1", self.user, [item], 0, self.morning))
            self.assertEqual(record.await_count, 0)
        with mock.patch.object(features, "enabled", side_effect=features_on("history")), \
             mock.patch.object(monitor, "send_html", new=mock.AsyncMock(return_value=True)), \
             mock.patch.object(monitor.asyncio, "sleep", new=mock.AsyncMock()), \
             mock.patch.object(history_repo, "record_delivery", new=mock.AsyncMock()) as record:
            run(monitor.dispatch_user(None, "1", self.user, [item], 0, self.morning))
            record.assert_awaited_once_with(item.event_id, "1", None)

    def test_held_message_recorded_as_delivered_in_journal(self):
        """Придержанное уходит в журнал один раз, а не при каждой отдаче."""
        item = utility()
        with mock.patch.object(
            features, "enabled", side_effect=features_on("history", "antispam", "quiet_hours")
        ), \
             mock.patch.object(monitor, "send_html", new=mock.AsyncMock(return_value=True)), \
             mock.patch.object(monitor.asyncio, "sleep", new=mock.AsyncMock()), \
             mock.patch.object(history_repo, "record_delivery", new=mock.AsyncMock()) as record:
            run(monitor.dispatch_user(None, "1", self.user, [item], 0, self.night))
            self.assertEqual(quiet.held_count(), 1)
            record.assert_awaited_once_with(item.event_id, "1", None)
            run(monitor.release_held(self.morning))
            self.assertEqual(record.await_count, 1)


class SourceDedupTests(unittest.TestCase):
    """Источники и сводки используют один ключ дедупликации."""

    def setUp(self):
        monitor.seen = sources.SeenStore()
        self.addCleanup(setattr, monitor, "seen", sources.SeenStore())

    def test_item_key_is_consistent_with_seen_store(self):
        first = sources.Item(source="channel", text="Новость про ЖКХ")
        second = sources.Item(
            source="vk/group", text="Новость про ЖКХ", kind="vk",
            link="https://vk.com/wall1_2",
        )
        self.assertEqual(first.key, second.key)
        self.assertTrue(monitor.seen.add(first.key))
        self.assertFalse(monitor.seen.add(second.key))

    def test_vk_warmup_marks_seen_without_returning(self):
        entry = sources.Item(source="vk/group", text="Новость про ЖКХ", kind="vk")
        fetched = [entry]
        with mock.patch.object(features, "enabled", side_effect=features_on("source_vk")), \
             mock.patch.object(monitor.secrets, "get", return_value="token"), \
             mock.patch.object(monitor.storage, "vk_groups", return_value=["group"]), \
             mock.patch.object(monitor.sources, "collect", new=mock.AsyncMock(return_value=[])), \
             mock.patch.object(monitor.sources, "fetch_vk", new=mock.AsyncMock(return_value=fetched)), \
             mock.patch.object(monitor.asyncio, "sleep", new=mock.AsyncMock()):
            run(monitor.cycle(None, warmup=True))
            self.assertEqual(len(monitor.seen), 1)
            run(monitor.cycle(None, warmup=False))
            self.assertEqual(monitor.sources.fetch_vk.await_count, 2)
            self.assertEqual(monitor.sources.fetch_vk.await_args.args[2], "token")

    def test_digest_summaries_and_build_use_same_pool(self):
        entries = [
            digest.Entry(topic="sport", summary=f"Матч номер {index}",
                         link=f"https://a.ru/{index}")
            for index in range(3)
        ]
        user = {
            "locs": [loc()],
            "settings": {},
            "digest": {"topics": ["sport"], "times": ["13:00"]},
        }
        old_pool = list(monitor._digest_pool)
        self.addCleanup(lambda: monitor._digest_pool.__setitem__(slice(None), old_pool))
        monitor._digest_pool[:] = entries
        summary = "Краткий пересказ Sport"
        with mock.patch.object(
            features, "enabled", side_effect=features_on("digest", "digest_summaries")
        ), \
             mock.patch("radar.ai.summarize_topic", new=mock.AsyncMock(return_value=summary)) as ai_sum, \
             mock.patch.object(monitor, "send_html", new=mock.AsyncMock(return_value=True)) as send, \
             mock.patch.object(monitor.storage, "users", return_value={"1": user}), \
             mock.patch.object(monitor.storage, "save", new=mock.AsyncMock()), \
             mock.patch.object(monitor.asyncio, "sleep", new=mock.AsyncMock()):
            run(monitor.send_digests(datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)))
            ai_sum.assert_awaited_once()
            self.assertEqual(send.await_count, 1)
            text = send.await_args.args[1]
            self.assertIn(summary, text)
            # Пересказ заменяет список, но ссылки на источники остаются.
            self.assertIn("https://a.ru/1", text)
            self.assertNotIn("Матч номер 0", text)


class WeatherDeliveryTests(unittest.TestCase):
    """Сбой погоды не должен ломать рассылку и отметки времени."""

    def setUp(self):
        self.user = {
            "locs": [loc()],
            "settings": {},
            "weather_mode": "interval",
            "weather_interval": 60,
            "last_weather": 0,
        }
        # 10:00 UTC = 14:00 Саратов
        self.now = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)

    def test_fetch_timeout_skips_weather_and_keeps_last_weather(self):
        alerts_before = monitor._stats["alerts"]
        with mock.patch.object(features, "enabled", side_effect=features_on("weather")), \
             mock.patch.object(weather, "fetch", new=mock.AsyncMock(side_effect=asyncio.TimeoutError())), \
             mock.patch.object(weather, "deliver", new=mock.AsyncMock()) as deliver, \
             mock.patch.object(monitor.asyncio, "sleep", new=mock.AsyncMock()):
            changed = run(monitor.dispatch_user(None, "1", self.user, [], 1000, self.now))
            self.assertFalse(changed)
            self.assertEqual(deliver.await_count, 0)
            self.assertEqual(self.user["last_weather"], 0)
            self.assertEqual(monitor._stats["alerts"], alerts_before)

    def test_failed_weather_response_skips_delivery(self):
        failed = weather.Weather(ok=False, error="сервис погоды вернул код 503")
        with mock.patch.object(features, "enabled", side_effect=features_on("weather")), \
             mock.patch.object(weather, "fetch", new=mock.AsyncMock(return_value=failed)), \
             mock.patch.object(weather, "deliver", new=mock.AsyncMock()) as deliver, \
             mock.patch.object(monitor.asyncio, "sleep", new=mock.AsyncMock()):
            changed = run(monitor.dispatch_user(None, "1", self.user, [], 1000, self.now))
            self.assertFalse(changed)
            self.assertEqual(deliver.await_count, 0)
            self.assertEqual(self.user["last_weather"], 0)

    def test_render_exception_falls_back_to_text(self):
        data = weather.Weather(ok=True, temp=21.0, code=1)
        with mock.patch.object(features, "enabled", side_effect=features_on("weather_image")), \
             mock.patch("radar.weather_image.render", side_effect=RuntimeError("нет Pillow")), \
             mock.patch("radar.tg.send_html", new=mock.AsyncMock(return_value=True)) as html:
            run(weather.deliver(1, data, "Чапаева, 12", None, {"weather_format": "image"}))
            html.assert_awaited_once()

    def test_broken_weather_data_does_not_send_picture(self):
        failed = weather.Weather(ok=False, error="сбой получения погоды")
        with mock.patch.object(features, "enabled", side_effect=features_on("weather_image")), \
             mock.patch("radar.weather_image.render", return_value=b"PNG"), \
             mock.patch("radar.tg.send_html", new=mock.AsyncMock(return_value=True)) as html, \
             mock.patch("radar.tg.bot") as bot:
            bot.send_photo = mock.AsyncMock(return_value=None)
            run(weather.deliver(1, failed, "Чапаева, 12", None, {"weather_format": "image"}))
            self.assertEqual(bot.send_photo.await_count, 0)
            html.assert_awaited_once()


class HoldTTlTests(unittest.TestCase):
    """Срок удержания применяется и к очереди в памяти, и к снимку из базы."""

    def setUp(self):
        quiet.restore([])

    def test_stale_in_memory_item_is_not_delivered(self):
        user = {"quiet_from": "23:00", "quiet_to": "07:00"}
        old = time.time() - (quiet.HOLD_TTL_HOURS + 1) * 3600
        quiet.hold("1", "старая авария", created=old)
        quiet.hold("1", "свежая авария")
        self.assertEqual(quiet.expire("1"), 1)
        released = quiet.release_items("1", user, datetime(2026, 1, 1, 12, 0))
        self.assertEqual([item.text for item in released], ["свежая авария"])
        self.assertEqual(quiet.held_count(), 0)

    def test_release_held_drops_stale_without_sending(self):
        user = {
            "locs": [loc()],
            "settings": {},
            "quiet_from": "23:00",
            "quiet_to": "07:00",
        }
        old = time.time() - (quiet.HOLD_TTL_HOURS + 1) * 3600
        quiet.hold("1", "старая авария", created=old)
        with mock.patch.object(features, "enabled", side_effect=features_on("quiet_hours")), \
             mock.patch.object(monitor.storage, "users", return_value={"1": user}), \
             mock.patch.object(monitor, "send_html", new=mock.AsyncMock(return_value=True)) as send, \
             mock.patch.object(monitor, "save_held", new=mock.AsyncMock()), \
             mock.patch.object(monitor.asyncio, "sleep", new=mock.AsyncMock()):
            run(monitor.release_held(datetime(2026, 1, 1, 12, 0)))
            self.assertEqual(send.await_count, 0)
        self.assertEqual(quiet.held_count(), 0)

    def test_recent_item_survives_restore_and_released(self):
        user = {"quiet_from": "23:00", "quiet_to": "07:00"}
        created = time.time() - (quiet.HOLD_TTL_HOURS - 1) * 3600
        rows = [{"user": "1", "text": "свежая авария", "created": created}]
        self.assertEqual(quiet.restore(rows), 1)
        self.assertEqual(
            [item.text for item in quiet.release_items("1", user, datetime(2026, 1, 1, 12, 0))],
            ["свежая авария"],
        )


class TimeoutTests(unittest.TestCase):
    """Общий таймаут сессии мониторинга не обрывает запрос к ИИ раньше времени."""

    def test_monitor_session_timeout_covers_ai_timeout(self):
        source = __import__("inspect").getsource(monitor._run_once)
        self.assertIn("max(30, config.AI_TIMEOUT + 10)", source)

    def test_ai_openai_timeout_matches(self):
        source = __import__("inspect").getsource(
            __import__("radar.ai", fromlist=["_openai_chat"])._openai_chat
        )
        self.assertIn("max(30, config.AI_TIMEOUT + 10)", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
