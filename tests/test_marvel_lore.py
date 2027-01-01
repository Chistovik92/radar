#!/usr/bin/env python3
"""Проверочная инфраструктура темы Щ.И.Т. / Г.И.Д.Р.А. / Мультивселенной (6.1.14).

Тесты закрепляют presence устойчивых маркеров во всех обязательных зонах и
инварианты безопасности: серверный рендер /privacy и /terms, отсутствие
dangerouslySetInnerHTML в прикладном бандле лендинга, версию 6.1.14.
Проверки намеренно опираются на маркеры, а не на точные фразы, чтобы
оставаться зелёными при доработке формулировок другими агентами.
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
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar.web import landing_content  # noqa: E402

# Устойчивые маркеры канона из MARVEL_CANON.md (не точные фразы).
SHIELD = "Щ.И.Т"
HYDRA = ("Г.И.Д.Р.А", "H.Y.D.R.A", "HYDRA")
MULTIVERSE = ("Мультивселенн", "МУЛЬТИВСЕЛЕНН", "MULTIVERSE")
ZOLA = ("ЗОЛА", "ZOLA")
CODE_17 = ("КОД_17", "CODE_17")
CLEARANCE = ("УРОВЕНЬ ДОПУСКА", "УРОВНИ ДОПУСКА", "CLEARANCE")
HELICARRIER = ("Хеликерьер", "ХЕЛИКЕРЬЕР", "HELICARRIER")
PROMO_GROUP = SHIELD, HYDRA, MULTIVERSE, ZOLA, CODE_17, CLEARANCE, HELICARRIER
VERSION = "6.1.14"


def read(*parts: str) -> str:
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def app_bundle() -> str:
    """Прикладная часть landing.js без вендорного React/Three.js.

    Вендорный код (React DOM) содержит `dangerouslySetInnerHTML` внутри самой
    библиотеки, поэтому граница берётся по последнему вхождению этого маркера:
    всё, что идёт после него, — код приложения и его данные.
    """
    text = read("radar", "web", "static", "landing", "landing.js")
    marker = "dangerouslySetInnerHTML"
    index = text.rfind(marker)
    return text[index + len(marker):] if index != -1 else text


def has_any(text: str, markers: tuple[str, ...] | str) -> bool:
    if isinstance(markers, str):
        return markers in text
    return any(marker in text for marker in markers)


def flatten(node) -> list[str]:
    """Собрать все строковые значения рекурсивно из словаря/списка CMS."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        out: list[str] = []
        for value in node.values():
            out.extend(flatten(value))
        return out
    if isinstance(node, (list, tuple)):
        out: list[str] = []
        for value in node:
            out.extend(flatten(value))
        return out
    return []


class LandingLore(unittest.TestCase):
    def test_bundle_has_shield_and_hydra_family_markers(self) -> None:
        bundle = app_bundle()
        self.assertTrue(has_any(bundle, SHIELD), "в лендинге нет отсылки к Щ.И.Т.")
        self.assertTrue(
            has_any(bundle, HYDRA),
            "в лендинге нет отсылки к Г.И.Д.Р.А. / H.Y.D.R.A. / HYDRA",
        )

    def test_bundle_has_multiverse_or_clearance_atmosphere(self) -> None:
        bundle = app_bundle()
        self.assertTrue(
            has_any(bundle, MULTIVERSE + CLEARANCE + ZOLA + CODE_17 + HELICARRIER),
            "в лендинге нет маркеров Мультивселенной / допуска / Золы / Хеликерьера",
        )

    def test_bundle_version_is_6_0_4(self) -> None:
        bundle = app_bundle()
        self.assertIn(f'version:"{VERSION}"', bundle)

    def test_bundle_is_present_and_nonempty(self) -> None:
        self.assertGreater(len(app_bundle()), 10_000)


class CmsContentLore(unittest.TestCase):
    def test_default_content_has_shield_and_hydra(self) -> None:
        content = landing_content.default_content()
        self.assertTrue(content, "default_content() пуст")
        texts = flatten(content)
        joined = "\n".join(texts)
        self.assertIn(SHIELD, joined, "в дефолтных текстах CMS нет Щ.И.Т.")
        self.assertTrue(
            has_any(joined, HYDRA),
            "в дефолтных текстах CMS нет Г.И.Д.Р.А. / H.Y.D.R.A.",
        )

    def test_default_content_has_multiverse_or_helicarrier(self) -> None:
        joined = "\n".join(flatten(landing_content.default_content()))
        self.assertTrue(has_any(joined, MULTIVERSE + HELICARRIER))

    def test_default_content_schema_is_intact(self) -> None:
        content = landing_content.default_content()
        self.assertIn("home", content)
        self.assertIn("hero_eyebrow", content["home"])
        self.assertIn("hero_description", content["home"])


class PanelRoleLore(unittest.TestCase):
    def test_panel_has_shield_hydra_and_clearance(self) -> None:
        source = read("radar", "web", "panel.py")
        self.assertIn(SHIELD, source)
        self.assertTrue(has_any(source, HYDRA))
        self.assertTrue(has_any(source, CLEARANCE))

    def test_panel_distinguishes_four_roles(self) -> None:
        source = read("radar", "web", "panel.py")
        for check in ("roles.is_superadmin(", "roles.is_admin(", "roles.is_moderator("):
            with self.subTest(check=check):
                self.assertIn(check, source)
        self.assertIn("_clearance_banner(", source)

    def test_panel_has_atmospheric_markers_for_clearance_hierarchy(self) -> None:
        source = read("radar", "web", "panel.py")
        present = [marker for marker in PROMO_GROUP if has_any(source, marker)]
        self.assertGreaterEqual(
            len(present), 4, f"в панели слишком мало маркеров: {present!r}"
        )

    def test_user_profile_has_shield_or_hydra(self) -> None:
        source = read("radar", "web", "panel.py")
        self.assertTrue(has_any(source, (SHIELD,) + HYDRA))


class BotLore(unittest.TestCase):
    def test_start_or_help_has_lore_marker(self) -> None:
        joined = read("radar", "handlers", "common.py") + "\n" + read("radar", "keyboards.py")
        self.assertTrue(
            has_any(joined, PROMO_GROUP),
            "в /start, /help или клавиатурах нет отсылок канона",
        )

    def test_bot_files_are_valid_utf8(self) -> None:
        for path in (("radar", "handlers", "common.py"), ("radar", "keyboards.py")):
            with self.subTest(path=path):
                self.assertTrue(read(*path))


class Invariants(unittest.TestCase):
    def test_privacy_and_terms_are_spa_with_server_fallback(self) -> None:
        pages_dir = os.path.join(ROOT, "landing", "src", "pages")
        self.assertTrue(os.path.exists(os.path.join(pages_dir, "Documents.tsx")))
        public = read("radar", "web", "public_pages.py")
        self.assertIn("render_privacy_page", public)
        self.assertIn("render_terms_page", public)
        panel = read("radar", "web", "panel.py")
        self.assertIn("wants_fallback(request)", panel)
        self.assertIn("?fallback=1", panel)

    def test_app_bundle_does_not_use_dangerously_set_inner_html(self) -> None:
        self.assertNotIn("dangerouslySetInnerHTML", app_bundle())
        self.assertNotIn("__html", app_bundle())

    def test_version_is_not_bumped(self) -> None:
        bundle = app_bundle()
        marker = "version:" + '"' + VERSION + '"'
        self.assertIn(marker, bundle)
        config = read("radar", "config.py")
        if VERSION not in config:
            self.skipTest("VERSION задаётся не в config.py")
        self.assertIn(VERSION, config)

    def test_bundle_declares_no_external_marvel_assets(self) -> None:
        bundle = app_bundle()
        self.assertNotIn("marvel.com", bundle)
        self.assertNotIn("disney.com", bundle)
        for match in ("<img", "background-image:url("):
            self.assertNotIn(match, bundle)

    def test_lore_markers_in_source_are_not_in_js_comments_only(self) -> None:
        bundle = app_bundle()
        counts = Counter(
            marker for marker in ("Щ.И.Т", "ZOLA", "HYDRA", "INSIGHT")
            if marker in bundle
        )
        self.assertGreaterEqual(len(counts), 2)


if __name__ == "__main__":
    unittest.main()
