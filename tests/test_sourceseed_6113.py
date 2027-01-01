"""6.1.13: разовая санитария cookies и сидинг пресетов при старте."""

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

from radar import config, presets, sourceseed, storage  # noqa: E402
from radar.db import repo  # noqa: E402

COOKIE_JUNK = [
    "TRUE", "true", "bundles", "timeslot", "weather", "saratov", "suggest",
    "assets", "hist_info", "images", "pogoda", "geoip", "from", "uniqueuid",
    "granted", "PHPSESSID", "language", "yandex_login", "True", "color_mode",
    "hhtoken", "dspid", "PremiumRT", "GeoIP", "cookieon", "FCCDCF",
    "isAuthorized", "device_id", "token", "csrf_token", "cookieBar", "affise",
    "portal", "currency", "source", "referral", "ssdtp", "telegram", "timezone",
    "CSRF_TOKEN", "recommend_id", "ssoId", "recentapps", "priceType",
    "Session_id", "dflow", "fsuid", "sharing", "chash", "Cookie_check",
    "isAuth", "social_banner", "region", "deeplink",
]

LIVE_REFS = [
    "chp_saratov", "rada_saratov", "mysaratov_radar", "busargin_r",
    "saratovzhkh", "komgkhsar64", "admlenin", "mchs_official", "bpla_inform",
]


def run(coro):
    return asyncio.run(coro)


class SourceSeedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.saved = {key: list(value) if isinstance(value, list) else value
                      for key, value in storage.DB.items() if key in
                      ("channels", "rss", "vk", "pending")}
        self.meta: dict = {}

        async def get_meta(key, default=None):
            return self.meta.get(key, default)

        async def set_meta(key, value):
            self.meta[key] = value

        async def save():
            return None

        self.patches = [
            mock.patch.object(repo, "get_meta", get_meta),
            mock.patch.object(repo, "set_meta", set_meta),
            mock.patch.object(storage, "save", save),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self) -> None:
        for patch in self.patches:
            patch.stop()
        storage.DB.update(self.saved)

    def test_sanitize_removes_all_54_cookie_refs(self) -> None:
        storage.DB["channels"] = list(LIVE_REFS) + list(COOKIE_JUNK)
        result = run(sourceseed.sanitize())
        self.assertEqual(result, {"removed": 54})
        self.assertEqual(storage.DB["channels"], LIVE_REFS)
        self.assertTrue(self.meta[sourceseed.SANITIZE_MARKER]["done"])

    def test_sanitize_runs_once(self) -> None:
        storage.DB["channels"] = list(LIVE_REFS) + list(COOKIE_JUNK)
        run(sourceseed.sanitize())
        storage.DB["channels"] = ["PHPSESSID"]
        self.assertEqual(run(sourceseed.sanitize()), {})
        self.assertEqual(storage.DB["channels"], ["PHPSESSID"])

    def test_seed_adds_presets_once(self) -> None:
        storage.DB["channels"] = []
        storage.DB["rss"] = []
        with mock.patch.object(config, "SOURCE_CITIES", ["saratov", "ekb"]), \
             mock.patch.object(config, "DEFAULT_CITY", "Саратов"):
            result = run(sourceseed.seed_defaults())
            self.assertGreater(result["channels"], 20)
            self.assertGreater(result["rss"], 5)
            self.assertIn("mchs_official", storage.DB["channels"])
            self.assertIn("e1_news", storage.DB["channels"])
            self.meta[sourceseed.SEED_MARKER] = {
                "done": True, "cities": ["saratov", "ekb"],
            }
            before = list(storage.DB["channels"])
            self.assertEqual(run(sourceseed.seed_defaults()), {})
            self.assertEqual(storage.DB["channels"], before)

    def test_seed_respects_superadmin_removal(self) -> None:
        """Рестарт не воскрешает источник, удалённый суперадминистратором."""
        storage.DB["channels"] = []
        storage.DB["rss"] = []
        self.meta[sourceseed.SEED_MARKER] = {"done": True, "cities": ["saratov"]}
        with mock.patch.object(config, "SOURCE_CITIES", ["saratov"]):
            self.assertEqual(run(sourceseed.seed_defaults()), {})
        self.assertEqual(storage.DB["channels"], [])

    def test_run_sanitizes_then_seeds(self) -> None:
        storage.DB["channels"] = ["PHPSESSID"] + LIVE_REFS
        storage.DB["rss"] = []
        with mock.patch.object(config, "SOURCE_CITIES", []), \
             mock.patch.object(config, "DEFAULT_CITY", ""):
            result = run(sourceseed.run())
        self.assertEqual(result["sanitize"], {"removed": 1})
        # Без настройки .env сидируются все пресеты (6.1.14).
        self.assertIn("mchs_official", storage.DB["channels"])
        self.assertEqual(
            set(sourceseed._cities()), {preset.key for preset in presets.ALL},
        )

    def test_empty_seed_marker_is_reseeded(self) -> None:
        """Маркер 6.1.13 с пустым cities не должен блокировать сидинг."""
        storage.DB["channels"] = []
        storage.DB["rss"] = []
        self.meta[sourceseed.SEED_MARKER] = {"done": True, "cities": []}
        with mock.patch.object(config, "SOURCE_CITIES", []), \
             mock.patch.object(config, "DEFAULT_CITY", ""):
            result = run(sourceseed.seed_defaults())
        self.assertGreater(result["channels"], 40)
        self.assertGreater(result["rss"], 30)
        self.assertTrue(self.meta[sourceseed.SEED_MARKER]["cities"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
