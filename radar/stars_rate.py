# -*- coding: utf-8 -*-
"""Курс Telegram Stars к рублю для двойного отображения цен на лендинге (6.1.12).

Официального фиксированного курса Stars → RUB нет: цена одной звезды
зависит от площадки покупки (в observed-диапазоне от 1,39 ₽ до 2,13 ₽
за 1 ⭐). Для расчёта берётся среднее арифметическое границ диапазона:
(1,39 + 2,13) / 2 = 1,76 ₽ за 1 ⭐. Дополнительно лендинг предупреждает,
что реальная цена зависит от площадки, а исходный ориентир Telegram —
$0,0199 за Star (базовый пакет 100 ⭐ за $1,99; на Fragment $0,015).
Расчётный курс ЦБ РФ USD/RUB на 31.12.2026: 83,0028 ₽ за $1
(0,0199 × 83,0028 ≈ 1,6518 ₽ — справочное значение внутри диапазона).

Курс, диапазон и предупреждение публикуются на лендинге рядом с ценами,
чтобы пользователь видел, из чего сложена стоимость.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import math
import re

# Наблюдаемый диапазон цены одной звезды на разных площадках (₽ за 1 ⭐).
STAR_RATE_MIN = 1.39
STAR_RATE_MAX = 2.13
# Справочные ориентиры: базовый тариф Telegram и курс ЦБ РФ на дату сборки.
RUB_PER_USD = 83.0028  # ЦБ РФ, 31.12.2026 (действует до 11.01.2027)
USD_PER_STAR = 0.0199  # базовый тариф Telegram: 100 ⭐ = $1,99
STAR_RATE_DATE = "31.12.2026"


def rub_per_star() -> float:
    """Средний расчётный курс ₽ за 1 ⭐ по наблюдаемому диапазону площадок."""
    return round((STAR_RATE_MIN + STAR_RATE_MAX) / 2, 4)


def stars_to_rub(stars: float) -> float:
    return round(stars * rub_per_star(), 2)


def rub_to_stars(rub: float) -> int:
    # math.floor(x + 0.5) == Math.round(x) в JS: одинаковый пересчёт на
    # сервере и в лендинге (banker's rounding в round() расходился бы).
    return max(0, int(math.floor(rub / rub_per_star() + 0.5)))


def format_rub(value: float) -> str:
    """Денежный формат: 550 → «550 ₽», 2312.52 → «2 312,52 ₽»."""
    rounded = round(float(value), 2)
    if abs(rounded - round(rounded)) < 1e-9:
        body = f"{int(round(rounded)):,}".replace(",", " ")
    else:
        whole = int(abs(rounded))
        frac = int(round((abs(rounded) - whole) * 100))
        sign = "-" if rounded < 0 else ""
        body = f"{sign}{whole:,}".replace(",", " ") + f",{frac:02d}"
    return f"{body} ₽"


def format_stars(value: int | float) -> str:
    return f"{int(math.floor(float(value) + 0.5)):,}".replace(",", " ") + " ⭐"


def dual_price(value: float | int | str, unit: str) -> str:
    """Отформатировать пару «₽ / ⭐» по одному заданному значению.

    ``unit`` — 'rub' или 'stars'. Префикс вроде «от » сохраняется; сумма
    в другой валюте пересчитывается автоматически. Если в строке уже есть
    обе валюты, она возвращается без изменений (CMS-правка оператора).
    """
    text = str(value).strip().replace(",", ".")
    has_rub = "₽" in text
    has_star = "⭐" in text or "звезд" in text.lower()
    if has_rub and has_star:
        return str(value)
    match = re.search(r"(?<!\d)(\d[\d\s]*(?:[.,]\d+)?)(?!\d)", text)
    if not match:
        return str(value)
    prefix = text[:match.start()]
    number = float(match.group().replace(" ", "").replace(",", "."))
    if has_star:
        unit = "stars"
    elif has_rub or "₽" in str(value):
        unit = "rub"
    if unit == "rub":
        return f"{prefix}{format_rub(number)} / {format_stars(rub_to_stars(number))}"
    return f"{prefix}{format_stars(int(round(number)))} / {format_rub(stars_to_rub(number))}"


def rate_note() -> str:
    """Пояснение курса и предупреждение о разбросе цены по площадкам."""
    return (
        f"⚠️ Цена Telegram Stars зависит от площадки покупки: от "
        f"{format_rub(STAR_RATE_MIN)} до {format_rub(STAR_RATE_MAX)} за 1 ⭐. "
        f"Для расчёта взято среднее значение {format_rub(rub_per_star())} за 1 ⭐ "
        f"(базовый ориентир Telegram 100 ⭐ = $1,99 → $0,0199 за Star, "
        f"курс ЦБ РФ {RUB_PER_USD:.4f} ₽/$ на {STAR_RATE_DATE} даёт справочные "
        f"{format_rub(round(RUB_PER_USD * USD_PER_STAR, 4))}). "
        "Обе цены показываются рядом; итоговая сумма оплаты зависит от выбранной площадки покупки звёзд."
    )
