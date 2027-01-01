"""Разовый сидинг пресетов и санитария источников при старте (с 6.1.13).

Две задачи, которые раньше не выполнялись вообще:

* **Пресеты не заливались.** `importer.run()` удалён в 4.6.1 и из startup
  не вызывается, поэтому `SOURCE_CITIES` из `.env` оставался описанием
  в документации: на чистой базе бот стартовал без единого источника.
  Теперь пресеты добавляются один раз — маркер `source_seed` в meta,
  чтобы удаление источника суперадминистратором не отменялось рестартом.
* **Мусор из cookies не вычищался.** Баг загрузки файлов до 5.9.0.1
  записал в `channels` имена параметров cookies; маршрутизацию починили,
  а строки в базе оставили. Здесь они удаляются по точным правилам
  `sourceedit.suspicious_ref`, тоже один раз (маркер `source_sanitize`).

**Поломка 6.1.13, исправленная в 6.1.14.** `seed_defaults()` брал города
только из `SOURCE_CITIES`/`DEFAULT_CITY` и при пустом `.env` помечал сидинг
выполненным с `cities: []`: на обновлённом сервере, где установщик не
трогает существующий `.env`, пресеты не заливались и не залились бы при
следующем рестарте — маркер уже стоял. Теперь при пустой настройке
берутся все пресеты из `presets.ALL`, а маркер с пустым набором городов
считается невыполненным и досевается заново.

Обе правки идут через `storage` + `storage.save()`, то есть через тот же
путь, что панель и консоль: память бота и база не расходятся.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import logging

from . import config, presets, sourceedit, storage
from .db import repo

log = logging.getLogger("radar.sourceseed")

SEED_MARKER = "source_seed"
SANITIZE_MARKER = "source_sanitize"
SEED_VERSION = 2


def _cities() -> list[str]:
    """Города для сидинга: настройка .env или все пресеты проекта.

    Пустой `SOURCE_CITIES` — норма для сервера, обновлённого с версии без
    этой настройки: установщик в `--auto-update` не переписывает `.env`.
    В таком случае «по умолчанию» означает все пресеты из `presets.ALL`
    (включая `federal`), а не пустой список.
    """
    cities = list(config.SOURCE_CITIES or [])
    if not cities and config.DEFAULT_CITY:
        cities = [config.DEFAULT_CITY]
    if not cities:
        cities = [preset.key for preset in presets.ALL]
    return cities


async def _seed_done() -> bool:
    """Маркер считаем выполненным только если он что-то посеял.

    Пустой `cities` — след 6.1.13, где сидинг прошёл вхолостую и закрыл
    себе дорогу. Такую установку досеваем заново; маркер с непустым
    набором по-прежнему защищает удаление суперадминистратором.
    """
    value = await repo.get_meta(SEED_MARKER)
    if isinstance(value, dict):
        return bool(value.get("done") and value.get("cities"))
    return bool(value and value.get("done") if isinstance(value, dict) else value)


async def _done(marker: str) -> bool:
    if marker == SEED_MARKER:
        return await _seed_done()
    value = await repo.get_meta(marker)
    return bool(value and value.get("done") if isinstance(value, dict) else value)


async def _mark(marker: str, payload: dict) -> None:
    await repo.set_meta(marker, payload)


async def seed_defaults() -> dict[str, int]:
    """Добавляет пресеты городов по умолчанию ровно один раз."""
    if await _done(SEED_MARKER):
        return {}
    cities = _cities()
    channels = presets.channels_for(cities)
    feeds = presets.rss_for(cities)
    added_channels = [ref for ref in channels if ref not in storage.channels()]
    added_feeds = [url for url in feeds if url not in storage.rss_feeds()]
    storage.channels().extend(added_channels)
    storage.rss_feeds().extend(added_feeds)
    if added_channels or added_feeds:
        await storage.save()
        log.info(
            "Пресеты (%s): добавлено каналов %d, лент %d",
            ", ".join(cities) or "без города",
            len(added_channels), len(added_feeds),
        )
    await _mark(SEED_MARKER, {
        "done": True, "cities": cities,
        "channels": len(added_channels), "rss": len(added_feeds),
    })
    return {"channels": len(added_channels), "rss": len(added_feeds)}


async def sanitize() -> dict[str, int]:
    """Убирает мусорные ref'ы из cookies ровно один раз."""
    if await _done(SANITIZE_MARKER):
        return {}
    junk = sourceedit.sanitize(storage.channels())
    removed = [ref for ref in junk if sourceedit.remove(sourceedit.TELEGRAM, ref)]
    if removed:
        await storage.save()
        log.warning("Удалено мусорных источников из cookies: %d", len(removed))
    await _mark(SANITIZE_MARKER, {"done": True, "removed": len(removed)})
    return {"removed": len(removed)}


async def run() -> dict[str, dict[str, int]]:
    """Порядок важен: сначала вычищаем мусор, потом досеваем пресеты."""
    return {"sanitize": await sanitize(), "seed": await seed_defaults()}
