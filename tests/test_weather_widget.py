#!/usr/bin/env python3
"""Погодный виджет: разметка в стиле картинки, обновление на месте, откат.

Проверяем три вещи:
1. HTML укладывается в лимиты Bot API 10.4 (32 КБ и 4 КБ после zlib 9),
   а chat_data — в 1024 байта, включая длинные заголовки и 8 часов.
2. Время суток (ночь/рассвет/день/закат) и палитра меняются вместе
   с данными, без переотправки HTML.
3. Если Telegram отверг виджет, сводка уходит обычной картинкой/текстом.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

import types  # noqa: E402

# Настоящие классы методов из aiogram 3.34 нужны тестам, чтобы различать
# sendWidget и editMessageWidgetData. Заглушка stubcheck их не содержит.
_methods = types.ModuleType("aiogram.methods")


class _SendWidget:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class _EditMessageWidgetData:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


_methods.SendWidget = _SendWidget
_methods.EditMessageWidgetData = _EditMessageWidgetData
sys.modules["aiogram.methods"] = _methods
sys.modules["aiogram"].methods = _methods

_exceptions = sys.modules["aiogram.exceptions"]
_exceptions.TelegramAPIError = _exceptions.TelegramBadRequest

from radar import features, weather, weather_widget  # noqa: E402


def sample(local_time: str = "14:20") -> weather.Weather:
    return weather.Weather(
        ok=True, temp=12.4, feels=10.8, wind=4.2, gusts=7.1, humidity=68,
        pressure=1013.2, code=3, is_day=True, wind_dir=210,
        sunrise="07:12", sunset="16:48", local_time=local_time,
        hourly=[weather.Hour(f"{h}ч", 12 - i * 0.5, i * 10, 3, True)
                for i, h in enumerate(range(14, 22))],
        daily=[weather.Day("сегодня", 6.0, 13.0, 60, 61)],
    )


def run(coro):
    return asyncio.run(coro)


class TestLimits(unittest.TestCase):
    def test_html_within_widget_budget(self):
        raw, compressed = weather_widget.html_size()
        self.assertLessEqual(raw, weather_widget.MAX_HTML_BYTES)
        self.assertLessEqual(compressed, weather_widget.MAX_ZLIB_BYTES)
        self.assertNotIn("\x00", weather_widget.HTML)

    def test_no_base64_image_embedded(self):
        """Картинку не встраиваем: только HTML/CSS/SVG разметка."""
        self.assertNotIn("data:image", weather_widget.HTML)
        self.assertNotIn("base64", weather_widget.HTML)

    def test_markup_matches_weather_image(self):
        """Разметка повторяет блоки картинки: шапка, ветер, луна, почасовые."""
        for token in ("linear-gradient", "pin", "big", "meted", "moon", "panel",
                      "icon(", "moonSvg(", "chatDataChanged"):
            self.assertIn(token, weather_widget.HTML)

    def test_state_within_1024_bytes(self):
        payload = weather_widget.pack(sample(), "📍 Москва, улица с длинным названием", "ru")
        self.assertLessEqual(len(payload.encode("utf-8")), weather_widget.MAX_DATA_BYTES)
        parsed = json.loads(payload)
        self.assertEqual(len(parsed["hr"]), 8)
        self.assertEqual(parsed["t"], "Москва, улица с длинным названием")


class TestDayCycle(unittest.TestCase):
    def test_sky_changes_with_local_time(self):
        cases = {"23:20": "night", "07:00": "dawn", "14:20": "day", "17:00": "dusk"}
        for local_time, expected in cases.items():
            with self.subTest(local_time=local_time):
                parsed = json.loads(weather_widget.pack(sample(local_time)))
                self.assertEqual(parsed["s"], expected)
                self.assertEqual(parsed["a"], weather_widget.SKIES[expected][0])
                self.assertEqual(parsed["b"], weather_widget.SKIES[expected][1])
                self.assertEqual(parsed["sy"], weather_widget.SKIES[expected][2])

    def test_palette_switches_with_sky(self):
        night = json.loads(weather_widget.pack(sample("23:20")))
        day = json.loads(weather_widget.pack(sample("14:20")))
        self.assertEqual(night["c"], weather_widget.PALETTES["dark"]["text"])
        self.assertEqual(day["c"], weather_widget.PALETTES["light"]["text"])
        self.assertNotEqual(night["a"], day["a"])


class TestUpsert(unittest.TestCase):
    def setUp(self):
        weather_widget.forget_bindings()
        self.calls = []

    def _deliver(self, user=None, reject=False, bound=None, env=None):
        from aiogram.exceptions import TelegramBadRequest

        async def fake_bot(method):
            self.calls.append(method)
            if reject:
                raise TelegramBadRequest("INPUT_MEDIA_WIDGET_NOT_ALLOWED")
            return mock.Mock(message_id=4242)

        async def fake_meta_get(key, default=None):
            if env is not None and key in env:
                return env[key]
            return bound

        async def fake_meta_set(key, value):
            pass

        with mock.patch("radar.tg.bot", fake_bot), \
             mock.patch("radar.storage.meta_get", side_effect=fake_meta_get), \
             mock.patch("radar.storage.meta_set", side_effect=fake_meta_set):
            return run(weather.deliver(
                97361649, sample(), "📍 Москва", None,
                user if user is not None else {},
            ))

    def _classes(self):
        return _SendWidget, _EditMessageWidgetData

    def test_first_delivery_sends_widget(self):
        self._deliver()
        SendWidget, _ = self._classes()
        self.assertEqual(len(self.calls), 1)
        self.assertIsInstance(self.calls[0], SendWidget)
        self.assertLessEqual(len(self.calls[0].chat_data.encode("utf-8")), 1024)

    def test_subsequent_delivery_updates_in_place(self):
        self._deliver(bound={"chat_id": 97361649, "message_id": 4242})
        _, EditMessageWidgetData = self._classes()
        self.assertEqual(len(self.calls), 1)
        self.assertIsInstance(self.calls[0], EditMessageWidgetData)
        self.assertEqual(self.calls[0].message_id, 4242)

    def test_rejection_falls_back_to_text(self):
        sent = []

        async def fake_html(*args, **kwargs):
            sent.append(args)

        with mock.patch("radar.tg.send_html", side_effect=fake_html):
            self._deliver(reject=True)
        self.assertEqual(len(sent), 1)

    def test_disabled_by_user_falls_back(self):
        sent = []

        async def fake_html(*args, **kwargs):
            sent.append(args)

        with mock.patch("radar.tg.send_html", side_effect=fake_html):
            self._deliver(user={"weather_widget": "off"})
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.calls, [])

    def test_disabled_via_meta_pref_falls_back(self):
        sent = []

        async def fake_html(*args, **kwargs):
            sent.append(args)

        with mock.patch("radar.tg.send_html", side_effect=fake_html):
            self._deliver(env={"weather_widget:pref:97361649": "off"})
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.calls, [])

    def test_disabled_by_flag_falls_back(self):
        features.set_local("weather_widget", False)
        sent = []

        async def fake_html(*args, **kwargs):
            sent.append(args)

        try:
            with mock.patch("radar.tg.send_html", side_effect=fake_html):
                self._deliver()
        finally:
            features.set_local("weather_widget", True)
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.calls, [])

    def test_non_telegram_chat_never_uses_widget(self):
        sent = []

        async def fake_mirror(*args, **kwargs):
            sent.append(args)
            return True

        with mock.patch("radar.mirror.send_external", side_effect=fake_mirror):
            run(weather.deliver("vk:5", sample(), "📍 Москва", None, {}))
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
