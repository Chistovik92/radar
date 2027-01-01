"""6.1.13: адрес сайта в документах, санитария cookies, пресеты городов."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import config, presets, roles, sourceedit, storage  # noqa: E402
from radar.web import public_pages  # noqa: E402


class SiteAddressTests(unittest.TestCase):
    def test_domain_from_web_public_url(self) -> None:
        with mock.patch.object(public_pages._secrets, "get",
                               side_effect=lambda key: (
                                   "https://radar.example.org/" if key == "WEB_PUBLIC_URL" else "")):
            self.assertEqual(public_pages.site_display(), "radar.example.org")
            self.assertEqual(public_pages.site_link(),
                             '<a href="/">radar.example.org</a>')

    def test_falls_back_to_short_base(self) -> None:
        with mock.patch.object(public_pages._secrets, "get",
                               side_effect=lambda key: (
                                   "https://other.example.org" if key == "SHORT_BASE_URL" else "")):
            self.assertEqual(public_pages.site_display(), "other.example.org")

    def test_no_hardcoded_domain(self) -> None:
        blob = public_pages.PRIVACY_CONTENT + public_pages.TERMS_CONTENT
        self.assertNotIn("radar-project.ru", blob)
        self.assertNotIn("radar.example.org", blob)
        self.assertIn("{SITE_LINK}", blob)

    def test_render_substitutes_site(self) -> None:
        with mock.patch.object(public_pages._secrets, "get",
                               side_effect=lambda key: (
                                   "https://radar.example.org/" if key == "WEB_PUBLIC_URL" else "")):
            page = public_pages.render_privacy_page()
        self.assertIn('<a href="/">radar.example.org</a>', page)
        self.assertNotIn("radar-project.ru", page)


class CookieJunkTests(unittest.TestCase):
    def test_known_cookie_names_detected(self) -> None:
        for name in ("PHPSESSID", "csrf_token", "isAuthorized", "recentapps",
                     "CSRF_TOKEN", "Cookie_check", "deeplink"):
            with self.subTest(name=name):
                self.assertTrue(sourceedit.suspicious_ref(name))

    def test_preset_channels_never_suspicious(self) -> None:
        for preset in presets.ALL:
            for name in preset.channels:
                with self.subTest(name=name):
                    self.assertFalse(sourceedit.suspicious_ref(name))

    def test_add_rejects_cookie_junk(self) -> None:
        saved = storage.DB["channels"]
        storage.DB["channels"] = []
        try:
            added, skipped = sourceedit.add(sourceedit.TELEGRAM,
                                            "PHPSESSID, saratov_news, csrf_token")
            self.assertEqual(added, ["saratov_news"])
            self.assertEqual(skipped, ["PHPSESSID", "csrf_token"])
        finally:
            storage.DB["channels"] = saved

    def test_sanitize_lists_only_junk(self) -> None:
        junk = sourceedit.sanitize(["saratov_news", "PHPSESSID", "recentapps",
                                   "https://a.example/rss"])
        self.assertEqual(junk, ["PHPSESSID", "recentapps", "https://a.example/rss"])


class PresetTests(unittest.TestCase):
    def test_big_cities_present(self) -> None:
        for key in ("saratov", "moscow", "spb", "kazan", "samara", "ekb",
                    "krasnodar", "sochi", "novosibirsk", "nizhny",
                    "chelyabinsk", "ufa", "rostov", "perm", "voronezh",
                    "volgograd", "krasnoyarsk", "federal"):
            with self.subTest(key=key):
                self.assertIn(key, presets.BY_KEY)

    def test_russian_lookup(self) -> None:
        self.assertEqual(presets.for_city("Екатеринбург").key, "ekb")
        self.assertEqual(presets.for_city("Нижний Новгород").key, "nizhny")
        self.assertEqual(presets.for_city("Ростов-на-Дону").key, "rostov")

    def test_federal_and_no_duplicates(self) -> None:
        channels = presets.channels_for(list(presets.BY_KEY))
        self.assertIn("mchs_official", channels)
        self.assertEqual(len(channels), len(set(channels)))
        self.assertEqual(len(presets.rss_for(list(presets.BY_KEY))),
                         len(set(presets.rss_for(list(presets.BY_KEY)))))


class RoleTests(unittest.TestCase):
    def test_only_superadmin_edits_sources(self) -> None:
        self.assertFalse(roles.can_edit_sources("moderator"))
        self.assertFalse(roles.can_edit_sources("admin"))
        self.assertTrue(roles.can_edit_sources("superadmin"))
        self.assertTrue(roles.can_moderate_sources("moderator"))


class ConfigTests(unittest.TestCase):
    def test_source_cities_from_env(self) -> None:
        self.assertIsInstance(config.SOURCE_CITIES, list)


if __name__ == "__main__":
    unittest.main(verbosity=2)
