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


async def _done(marker: str) -> bool:
    value = await repo.get_meta(marker)
    return bool(value and value.get("done") if isinstance(value, dict) else value)


async def _mark(marker: str, payload: dict) -> None:
    await repo.set_meta(marker, payload)


async def seed_defaults() -> dict[str, int]:
    """Добавляет пресеты городов по умолчанию ровно один раз."""
    if await _done(SEED_MARKER):
        return {}
    cities = config.SOURCE_CITIES or (
        [config.DEFAULT_CITY] if config.DEFAULT_CITY else []
    )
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
