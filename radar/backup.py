"""Резервные копии проекта: база, настройки, данные.

Один модуль на два контура — бот и веб-панель делают одно и то же, поэтому
логика здесь, а не продублирована в обработчиках.

Что попадает в копию: база (SQLite целиком с журналами WAL или дамп
PostgreSQL), файл `.env`, выгрузка источников, версия проекта. Журналы
не берём: они объёмные и восстановление от них не зависит.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import tarfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import config

log = logging.getLogger("radar.backup")

KEEP = 10

# Внутри data/, а не рядом с кодом. Каталог с кодом в контейнере
# не смонтирован наружу: копии, снятые ботом, лежали в /app/backups
# и исчезали при первом же пересоздании контейнера — то есть при
# каждом обновлении. Вместе с ними пропадали и копии .env, которые
# снимаются перед правкой ключа, ради страховки. data/ смонтирован
# на хост, поэтому копии переживают обновление.
DIRECTORY = "data/backups"


@dataclass
class Archive:
    path: Path
    size: int
    created: float

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def size_human(self) -> str:
        value = float(self.size)
        for unit in ("Б", "КБ", "МБ", "ГБ"):
            if value < 1024 or unit == "ГБ":
                return f"{value:.0f} {unit}" if unit == "Б" else f"{value:.1f} {unit}"
            value /= 1024
        return f"{value:.1f} ГБ"

    @property
    def when(self) -> str:
        return f"{datetime.fromtimestamp(self.created):%d.%m.%Y %H:%M}"


def directory() -> Path:
    path = Path(DIRECTORY)
    path.mkdir(parents=True, exist_ok=True)
    return path


def listing() -> list[Archive]:
    """Копии, новые сверху."""
    items: list[Archive] = []
    for path in directory().glob("radar-backup-*.tar.gz"):
        try:
            stat = path.stat()
        except OSError:
            continue
        items.append(Archive(path, stat.st_size, stat.st_mtime))
    return sorted(items, key=lambda item: item.created, reverse=True)


_BACKUP_NAME_RE = re.compile(r"^radar-backup-[A-Za-z0-9._-]+-\d{8}-\d{6}(?:-\d+)?\.tar\.gz$")


def find(name: str) -> Path | None:
    """Ищет копию по имени. Выдаём только собственные архивы, не симлинки.

    Старая проверка запрещала только «/», «\\\\» и ведущую точку, поэтому
    через /backup/download можно было выкачать любой не точечный файл
    из каталога копий или пройти по симлинку.
    """
    if not name or not _BACKUP_NAME_RE.fullmatch(name):
        return None
    target = directory() / name
    if target.is_symlink() or not target.is_file():
        return None
    if target.resolve().parent != directory().resolve():
        return None
    return target


def _dump_postgres(destination: Path) -> bool:
    """Дамп PostgreSQL через контейнер. Без него копия бесполезна."""
    import subprocess

    try:
        with destination.open("wb") as handle:
            result = subprocess.run(
                ["docker", "exec", "radar_db", "pg_dump", "--no-owner",
                 "--no-privileges", "-U", config.DB_USER, config.DB_NAME],
                stdout=handle, stderr=subprocess.PIPE, timeout=300, check=False,
            )
        if result.returncode == 0:
            return True
        log.warning("pg_dump вернул %s: %s", result.returncode,
                    result.stderr.decode("utf-8", "replace")[:200])
    except Exception as exc:  # noqa: BLE001
        log.warning("Дамп PostgreSQL не выполнен: %s", exc)
    destination.unlink(missing_ok=True)
    return False


def _snapshot_sqlite(source: Path, staging: Path) -> None:
    """Консистентный снимок SQLite: один connection, без рассинхрона WAL.

    По очереди копировать radar.db, -wal и -shm на живом файле нельзя:
    между копиями идут коммиты, и архив может собрать несовместимую пару.
    sqlite3.Connection.backup делает транзакционный снимок через один
    открытый connection; WAL/SHM в архив не нужны.
    """
    import sqlite3

    target = staging / source.name
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst)
    # Читаемый connection держит src открытым до выхода из with.


def _collect(staging: Path, reason: str) -> None:
    """Складывает во временный каталог всё, что должно попасть в копию."""
    staging.mkdir(parents=True, exist_ok=True)

    if config.is_sqlite():
        source = Path(config.DB_FILE)
        if source.exists():
            _snapshot_sqlite(source, staging)
    else:
        if not _dump_postgres(staging / "database.sql"):
            raise RuntimeError("Не удалось снять дамп PostgreSQL — копия не создана")

    env_path = Path(".env")
    if env_path.exists():
        shutil.copy2(env_path, staging / "env.backup")

    legacy = Path("data/db.json")
    if legacy.exists():
        shutil.copy2(legacy, staging / "db.json")

    manifest = staging / "manifest.txt"
    manifest.write_text(
        f"Система «Радар»\n"
        f"Версия: {config.VERSION}\n"
        f"Дата: {datetime.now():%Y-%m-%d %H:%M:%S}\n"
        f"База: {'SQLite' if config.is_sqlite() else 'PostgreSQL'}\n"
        f"Причина: {reason}\n",
        encoding="utf-8",
    )


def _prune() -> None:
    for extra in listing()[KEEP:]:
        try:
            extra.path.unlink()
        except OSError:
            pass


def create_sync(reason: str = "вручную") -> tuple[Path | None, str]:
    """Собирает копию. Возвращает (путь, ошибка)."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = directory() / f"radar-backup-{config.VERSION}-{stamp}.tar.gz"
    staging = directory() / f".staging-{stamp}"

    try:
        _collect(staging, reason)
        with tarfile.open(archive, "w:gz") as bundle:
            for item in staging.iterdir():
                bundle.add(item, arcname=item.name)
    except Exception as exc:  # noqa: BLE001
        log.error("Копия не создана: %s", exc)
        archive.unlink(missing_ok=True)
        return None, str(exc)[:200]
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    _prune()
    log.info("Копия создана: %s (%d КБ)", archive.name, archive.stat().st_size // 1024)
    return archive, ""


async def create(reason: str = "вручную") -> tuple[Path | None, str]:
    """Асинхронная обёртка: упаковка блокирует, уводим в поток."""
    return await asyncio.to_thread(create_sync, reason)


def backup_env() -> Path | None:
    """Копия .env перед изменением ключей.

    Отдельная и дешёвая: правка ключа через бот не должна требовать полной
    копии проекта, но и потерять прежние значения нельзя.
    """
    source = Path(config.ENV_FILE if hasattr(config, "ENV_FILE") else ".env")
    if not source.exists():
        return None
    target = directory() / f"env-{datetime.now():%Y%m%d-%H%M%S}.backup"
    try:
        shutil.copy2(source, target)
        os.chmod(target, 0o600)
    except OSError as exc:
        log.warning("Копия .env не создана: %s", exc)
        return None

    # Держим последние 10 копий настроек
    old = sorted(directory().glob("env-*.backup"), key=lambda item: item.stat().st_mtime)
    for extra in old[:-10]:
        extra.unlink(missing_ok=True)
    return target


def summary() -> str:
    """Состояние копий для сообщения в боте."""
    items = listing()
    if not items:
        return (
            "💾 <b>Резервные копии</b>\n\nКопий пока нет.\n\n"
            "<i>Копия включает базу целиком, файл настроек и версию проекта.</i>"
        )

    total = sum(item.size for item in items)
    lines = [
        "💾 <b>Резервные копии</b>",
        f"Всего: <b>{len(items)}</b>, объём {total // 1024} КБ",
        "",
    ]
    for item in items[:10]:
        lines.append(f"• <code>{item.name}</code>\n  {item.when} · {item.size_human}")
    lines.append("")
    lines.append(
        "<i>Хранятся последние 10. Восстановление — установщиком: "
        "<code>bash install.sh --rollback</code></i>"
    )
    return "\n".join(lines)


# --------------------------------------------------------------------------
#  Расписание и ротация (с 4.7.3.5)
# --------------------------------------------------------------------------
#
# Копия, которую снимают руками, снимается ровно до того дня, когда о ней
# забывают. Поэтому расписание — не удобство, а условие того, что копия
# вообще будет существовать в момент аварии.
#
# Ротация обязательна по той же причине, что и расписание: без неё копии
# заполнят диск одноплатника за несколько недель, и первым сломается
# не резервное копирование, а сам бот — места не останется под базу.

KEEP_COPIES = 7          # недельная глубина при ежедневных копиях
SCHEDULE_HOUR = 4        # ночью: сжатие базы заметно нагружает слабый процессор


def rotate(keep: int = KEEP_COPIES) -> list[str]:
    """Удаляет самые старые копии сверх лимита. Возвращает удалённые имена."""
    archives = listing()
    if len(archives) <= keep:
        return []

    removed: list[str] = []
    # listing() отдаёт от новых к старым, значит лишние — в хвосте.
    for archive in archives[keep:]:
        try:
            Path(archive.path).unlink()
            removed.append(archive.name)
        except OSError as exc:
            log.warning("Не удалось удалить копию %s: %s", archive.name, exc)
    if removed:
        log.info("Ротация копий: удалено %d", len(removed))
    return removed


def due_today(last_run: str, now: datetime) -> bool:
    """Пора ли снимать копию.

    Сравниваем по дате, а не по часам: если сервер был выключен в четыре
    утра, копия должна сняться при первой возможности, а не пропасть
    до следующих суток.
    """
    if now.hour < SCHEDULE_HOUR:
        return False
    return last_run != now.strftime("%Y-%m-%d")


async def run_scheduled(now: datetime) -> str:
    """Ежедневная копия с ротацией. Возвращает пустую строку, если не время."""
    from . import features
    from .db import repo

    if not features.enabled("backup_schedule"):
        return ""

    try:
        last_run = str(await repo.get_meta("backup_last_run", "") or "")
    except Exception:  # noqa: BLE001
        log.exception("Не удалось прочитать отметку о копии")
        return ""

    if not due_today(last_run, now):
        return ""

    path, note = await create("по расписанию")
    try:
        await repo.set_meta("backup_last_run", now.strftime("%Y-%m-%d"))
    except Exception:  # noqa: BLE001
        # Отметку не записали — завтра снимется ещё одна копия.
        # Это лучше, чем не снять ни одной, поэтому не считаем ошибкой.
        log.warning("Отметка о копии не сохранилась")

    if path is None:
        log.error("Копия по расписанию не создана: %s", note)
        return ""

    removed = rotate()
    log.info("Копия по расписанию: %s, удалено старых: %d", path.name, len(removed))
    return path.name
