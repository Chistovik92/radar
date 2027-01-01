#!/usr/bin/env python3
"""Регрессионные тесты 6.1.12: курс Stars → ₽ и двойные цены."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from radar import stars_rate  # noqa: E402


class StarsRateTests(unittest.TestCase):
    def test_rate_is_average_of_platform_range(self) -> None:
        self.assertEqual(stars_rate.rub_per_star(), 1.76)
        self.assertEqual(stars_rate.format_rub(stars_rate.rub_per_star()), "1,76 ₽")
        self.assertEqual(stars_rate.STAR_RATE_MIN, 1.39)
        self.assertEqual(stars_rate.STAR_RATE_MAX, 2.13)
        note = stars_rate.rate_note()
        self.assertIn("зависит от площадки", note)
        self.assertIn("1,39 ₽", note)
        self.assertIn("2,13 ₽", note)
        self.assertIn("31.12.2026", note)
        self.assertIn("100 ⭐ = $1,99", note)

    def test_conversions_are_inverse(self) -> None:
        self.assertEqual(stars_rate.stars_to_rub(150), 264.0)
        self.assertEqual(stars_rate.rub_to_stars(264.0), 150)
        self.assertEqual(stars_rate.format_rub(4200), "4 200 ₽")
        self.assertEqual(stars_rate.format_stars(1400), "1 400 ⭐")

    def test_dual_price_from_stars(self) -> None:
        self.assertEqual(stars_rate.dual_price("150 ⭐", "stars"), "150 ⭐ / 264 ₽")
        self.assertEqual(stars_rate.dual_price("1 400 ⭐", "stars"), "1 400 ⭐ / 2 464 ₽")

    def test_dual_price_from_rub_and_prefix(self) -> None:
        self.assertEqual(stars_rate.dual_price("550 ₽", "rub"), "550 ₽ / 313 ⭐")
        self.assertEqual(stars_rate.dual_price("от 3 500 ₽", "rub"), "от 3 500 ₽ / 1 989 ⭐")
        self.assertEqual(stars_rate.dual_price("0 ₽", "rub"), "0 ₽ / 0 ⭐")

    def test_dual_price_unit_argument_and_both_currencies(self) -> None:
        self.assertEqual(stars_rate.dual_price(550, "rub"), "550 ₽ / 313 ⭐")
        self.assertEqual(stars_rate.dual_price(333, "stars"), "333 ⭐ / 586,08 ₽")
        manual = "550 ₽ / 300 ⭐"
        self.assertEqual(stars_rate.dual_price(manual, "rub"), manual)
        self.assertEqual(stars_rate.dual_price("без цены", "rub"), "без цены")


if __name__ == "__main__":
    unittest.main()
