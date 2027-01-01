#!/usr/bin/env python3
"""Линтер отсылок на Щ.И.Т. / Г.И.Д.Р.А. / Мультивселенную в «Радаре».

Проверяет 4 обязательные зоны (лендинг, CMS, личный кабинет, админ-роли),
наличие устойчивых маркеров канона и отсутствие запрещённого: чужих логотипов
и внешних изображений Marvel, `dangerouslySetInnerHTML` в прикладном коде
лендинга, сбитой версии 6.1.14.

    python3 tools/lint_lore.py
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "6.1.14"
APP_MARKER = "const D_={botUsername:"

SHIELD = ("Щ.И.Т", "S.H.I.E.L.D", "SHIELD")
HYDRA = ("Г.И.Д.Р.А", "H.Y.D.R.A", "HYDRA")
MULTIVERSE = ("Мультивселенн", "МУЛЬТИВСЕЛЕНН", "MULTIVERSE")
EXTRA = ("Хеликерьер", "ХЕЛИКЕРЬЕР", "HELICARRIER", "ЗОЛА", "ZOLA",
         "КОД_17", "CODE_17", "УРОВЕНЬ ДОПУСКА", "CLEARANCE", "INSIGHT")
PROMO_GROUP = SHIELD + HYDRA + MULTIVERSE + EXTRA

ZONES = (
    ("лендинг", ("radar", "web", "static", "landing", "landing.js")),
    ("CMS", ("radar", "web", "landing_content.py")),
    ("личный кабинет", ("radar", "web", "panel.py")),
    ("админ-роли", ("radar", "web", "panel.py")),
)

FORBIDDEN_URLS = (
    "marvel.com", "cdn.marvel.com", "disney.com", "marvelstatic.com",
    "shield.logo", "hydra.logo",
)
BUNDLE_MARKER = "dangerouslySetInnerHTML"


def read(*parts: str) -> str:
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def app_bundle(text: str) -> str:
    index = text.rfind(BUNDLE_MARKER)
    return text[index + len(BUNDLE_MARKER):] if index != -1 else text


def has_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def check_zone(name: str, source: str, extra: tuple[str, ...] = ()) -> list[str]:
    errors: list[str] = []
    if not has_any(source, SHIELD):
        errors.append(f"{name}: нет отсылки к Щ.И.Т. / S.H.I.E.L.D.")
    if not has_any(source, HYDRA):
        errors.append(f"{name}: нет отсылки к Г.И.Д.Р.А. / H.Y.D.R.A.")
    if not has_any(source, MULTIVERSE + EXTRA + extra):
        errors.append(f"{name}: нет отсылок к Мультивселенной / допуска / Золе / Хеликерьеру")
    return errors


def check_forbidden() -> list[str]:
    errors: list[str] = []
    bundle = app_bundle(read("radar", "web", "static", "landing", "landing.js"))

    if "dangerouslySetInnerHTML" in bundle or "__html" in bundle:
        errors.append("лендинг: найден dangerouslySetInnerHTML в прикладном бандле")
    if f'version:"{VERSION}"' not in bundle:
        errors.append(f"лендинг: версия {VERSION} сбита в прикладном бандле")

    for url in FORBIDDEN_URLS:
        if url in bundle:
            errors.append(f"лендинг: внешний ресурс чужого бренда ({url})")
    if re.search(r'<img\b|background-image\s*:\s*url\(', bundle):
        errors.append("лендинг: в прикладном бандле найдены внешние/встроенные изображения")

    sources = [
        ("radar", "web", "landing_content.py"),
        ("radar", "web", "panel.py"),
        ("radar", "handlers", "common.py"),
        ("radar", "keyboards.py"),
    ]
    for path in sources:
        text = read(*path)
        for url in FORBIDDEN_URLS:
            if url in text:
                errors.append(f"{'/'.join(path)}: внешний ресурс чужого бренда ({url})")

    main = read("landing", "src", "main.tsx")
    for route in ('path="/privacy"', 'path="/terms"'):
        if route not in main:
            errors.append(f"main.tsx: отсутствует SPA-маршрут {route}")
    docs = os.path.join(ROOT, "landing", "src", "pages", "Documents.tsx")
    if os.path.exists(docs):
        text = open(docs, encoding="utf-8").read()
        for marker in ("Щ.И.Т.", "Г.И.Д.Р.А.", "SHIELD", "ХЕЛИКЕРЬЕР"):
            if marker in text:
                errors.append(f"Documents.tsx: отсылка {marker} в юридическом тексте")
    else:
        errors.append("Documents.tsx: отсутствуют тексты документов для лендинга")
    public = read("radar", "web", "public_pages.py")
    for renderer in ("render_privacy_page", "render_terms_page"):
        if renderer not in public:
            errors.append(f"public_pages.py: отсутствует резервный {renderer}")
    panel = read("radar", "web", "panel.py")
    if "wants_fallback(request)" not in panel or "?fallback=1" not in panel:
        errors.append("panel.py: нет резервной серверной страницы (?fallback=1)")
    return errors


def main() -> int:
    errors: list[str] = []
    panel = read("radar", "web", "panel.py")
    panel_extra = ("УРОВЕНЬ ДОПУСКА", "КОД_17", "ЗОЛА", "H.Y.D.R.A")

    for name, path in ZONES:
        source = panel if name in ("личный кабинет", "админ-роли") else read(*path)
        errors.extend(check_zone(name, source, panel_extra if name == "админ-роли" else ()))

    if not all(check in panel for check in
               ("roles.is_superadmin(", "roles.is_admin(", "roles.is_moderator(")):
        errors.append("админ-роли: не найдена проверка ролевой иерархии")

    joined_bot = read("radar", "handlers", "common.py") + "\n" + read("radar", "keyboards.py")
    if not has_any(joined_bot, PROMO_GROUP):
        errors.append("бот: /start, /help или клавиатуры не содержат отсылок канона")

    errors.extend(check_forbidden())

    if errors:
        print("Линтер отсылок: FAIL")
        for error in errors:
            print(f"  [FAIL] {error}")
        return 1
    print("Линтер отсылок: OK (4 зоны, канон и запреты соблюдены)")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
