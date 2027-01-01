#!/usr/bin/env python3
"""6.1.12: цены одного товара одинаковы во всех источниках лендинга."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import stubcheck  # noqa: E402

stubcheck.install()

from radar import stars_rate  # noqa: E402
from radar.web import landing_content  # noqa: E402


def _ts_items(source: str) -> list[tuple[str, str, str]]:
    return re.findall(
        r"\{ name: '([^']+)', price: '([^']+)', period: '([^']*)'", source)


class PriceConsistencyTests(unittest.TestCase):
    def test_downloads_defaults_match_cms_schema(self) -> None:
        source = (ROOT / "landing/src/pages/Downloads.tsx").read_text(encoding="utf-8")
        ts = _ts_items(source)
        defaults = landing_content.default_content()["downloads"]
        py = [
            (item["name"], item["price"], item["period"])
            for key in ("vpn_plans", "services") for item in defaults[key]
        ]
        self.assertEqual(len(ts), len(py))
        self.assertEqual(ts, py)

    def test_trial_is_named_and_note_is_present(self) -> None:
        defaults = landing_content.default_content()["downloads"]
        self.assertEqual(defaults["vpn_plans"][0]["name"], "Trial")
        self.assertIn("3 дня", defaults["trial_note"])
        self.assertIn("20Gb", defaults["trial_note"])
        source = (ROOT / "landing/src/pages/Downloads.tsx").read_text(encoding="utf-8")
        self.assertIn("content.trial_note", source)
        self.assertIn("name: 'Trial'", source)
        self.assertNotIn("name: 'Неделя'", source)

    def test_rate_is_average_and_warning_in_both_stores(self) -> None:
        self.assertEqual(stars_rate.rub_per_star(), 1.76)
        self.assertEqual(stars_rate.STAR_RATE_MIN, 1.39)
        self.assertEqual(stars_rate.STAR_RATE_MAX, 2.13)
        pricing = (ROOT / "landing/src/pages/Pricing.tsx").read_text(encoding="utf-8")
        downloads = (ROOT / "landing/src/pages/Downloads.tsx").read_text(encoding="utf-8")
        schema = (ROOT / "radar/web/landing_content.py").read_text(encoding="utf-8")
        for source in (pricing, downloads, schema):
            with self.subTest(source=source[:60]):
                self.assertIn("1,39 ₽", source)
                self.assertIn("2,13 ₽", source)
                self.assertIn("1,76 ₽", source)
        self.assertIn("rateWarning()", pricing)
        self.assertIn("rate-warning", pricing)

    def test_page_layout_version_comes_from_config(self) -> None:
        # Раньше версия в футере была константой '6.1.11' и отставала от релиза.
        layout = (ROOT / "landing/src/components/PageLayout.tsx").read_text(encoding="utf-8")
        self.assertIn("readConfig()", layout)
        self.assertIn("version ?? readConfig().version", layout)
        self.assertNotIn("version = '6.1.", layout)
        self.assertIn("{resolvedVersion}", layout)

    def test_digest_plans_have_one_conversion(self) -> None:
        # Один и тот же тариф подписки в App.tsx и Pricing.tsx пересчитывается
        # общим dualPrice с одинаковым курсом из конфигурации.
        app = (ROOT / "landing/src/App.tsx").read_text(encoding="utf-8")
        pricing = (ROOT / "landing/src/pages/Pricing.tsx").read_text(encoding="utf-8")
        self.assertIn("dualPrice(stars, 'stars', config)", app)
        self.assertIn("price(stars, 'stars')", pricing)
        self.assertIn("dualPrice(value, unit, config)", pricing)
        for stars in (150, 400, 1400):
            self.assertEqual(
                stars_rate.dual_price(stars, "stars"),
                f"{stars_rate.format_stars(stars)} / {stars_rate.format_rub(stars * 1.76)}",
            )


if __name__ == "__main__":
    unittest.main()
