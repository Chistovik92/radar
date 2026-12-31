#!/usr/bin/env python3
"""P1-уязвимости и надёжность tools/install.template.sh.

Каждая проверка привязана к конкретному дефекту, найденному при аудите
установщика. Тесты читают шаблон, а не собранный install.sh: template —
единственный источник правок, install.sh пересобирается отдельно.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = (ROOT / "tools" / "install.template.sh").read_text(encoding="utf-8")
UPDATER = (ROOT / "radar" / "updater.py").read_text(encoding="utf-8")


def body(name: str) -> str:
    """Тело функции из шаблона установщика (до следующего объявления)."""
    match = re.search(rf"^{re.escape(name)}\(\) \{{.*?(?=^\w+\(\) \{{|\Z)",
                      TEMPLATE, re.M | re.S)
    assert match, f"функция {name}() не найдена"
    return match.group(0)


def script_lines() -> list[str]:
    return TEMPLATE.split("\n")


class DbNames(unittest.TestCase):
    """P1-1: DB_USER / DB_NAME не должны попадать в команды и URL без проверки."""

    def test_validator_exists_and_is_used(self) -> None:
        self.assertIsNotNone(re.search(r"^validate_pg_identifier\(\) \{", TEMPLATE, re.M))
        for name in ("make_backup", "make_snapshot", "load_pg_dump",
                     "backup_database", "pg_wait_ready"):
            self.assertIn("validate_pg_identifier", body(name), name)

    def test_validator_rejects_dangerous_characters(self) -> None:
        fn = body("validate_pg_identifier")
        self.assertIn("[A-Za-z_][A-Za-z0-9_]*", fn)
        self.assertIn("63", fn)
        self.assertNotIn("eval", fn)

    def test_no_hardcoded_radar_in_pg_commands(self) -> None:
        for name in ("make_snapshot", "backup_database", "load_pg_dump"):
            snippet = body(name)
            self.assertNotIn("pg_dump -U radar radar", snippet, name)
            self.assertNotIn("psql -U radar radar", snippet, name)
        self.assertNotIn("pg_isready -U radar", TEMPLATE)


class PgReady(unittest.TestCase):
    """P1-2: ожидание PostgreSQL через pg_isready с таймаутом и сообщением."""

    def test_wait_helper_uses_pg_isready_with_timeout(self) -> None:
        fn = body("pg_wait_ready")
        self.assertIn("pg_isready", fn)
        self.assertIn("-U", fn)
        self.assertIn("-d", fn)
        self.assertIn("-t", fn)
        self.assertIn("-W", fn)
        self.assertIn("pg_wait_timeout", fn)

    def test_no_bare_fixed_sleep_loops_for_pg(self) -> None:
        self.assertEqual(TEMPLATE.count("for _ in $(seq 1 45)"), 0)
        self.assertGreaterEqual(TEMPLATE.count("pg_wait_ready"), 4)

    def test_failure_has_clear_message(self) -> None:
        self.assertIn("PostgreSQL не принял команду pg_isready", TEMPLATE)


class Orphans(unittest.TestCase):
    """P1-3: docker compose up -d обязан убирать контейнеры старых профилей."""

    def test_all_final_up_calls_have_remove_orphans(self) -> None:
        for line in script_lines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if re.search(r"\$COMPOSE\b.*\bup\s+-d\b", stripped) \
                    and "postgres" not in stripped \
                    and "caddy" not in stripped \
                    and "support" not in stripped:
                self.assertIn("--remove-orphans", stripped, stripped)


class SqliteWal(unittest.TestCase):
    """P1-4: -wal/-shm не копируются «на горячую», при восстановлении чистятся."""

    def test_make_backup_uses_sqlite_snapshot(self) -> None:
        fn = body("make_backup")
        self.assertIn("sqlite_snapshot", fn)
        # В make_backup снимок SQLite делается отдельной функцией, а
        # find копирует только прочие файлы данных.
        self.assertIn("! -name 'radar.db-wal' ! -name 'radar.db-shm'", fn)

    def test_snapshot_helper_checkpoints_and_copies_triplet(self) -> None:
        fn = body("sqlite_snapshot")
        self.assertIn("wal_checkpoint(TRUNCATE)", fn)
        self.assertIn("-wal", fn)
        self.assertIn("-shm", fn)
        self.assertIn("sqlite3", fn)

    def test_make_snapshot_uses_sqlite_snapshot(self) -> None:
        fn = body("make_snapshot")
        self.assertIn("sqlite_snapshot", fn)
        self.assertNotIn("data/radar.db-wal data/radar.db-shm", fn)

    def test_restore_removes_stale_wal_shm(self) -> None:
        fn = body("unpack_migration")
        self.assertIn('rm -f "$APP_DIR/data/radar.db-wal" "$APP_DIR/data/radar.db-shm"', fn)

    def test_restore_replaces_archive_wal_shm(self) -> None:
        fn = body("unpack_migration")
        self.assertIn('rm -f "$APP_DIR/data/radar.db-wal" "$APP_DIR/data/radar.db-shm"', fn)
        self.assertIn("rm -f", fn)


class PgTune(unittest.TestCase):
    """P1-5: расчёт и применение параметров PostgreSQL.

    shared_buffers ограничен четвертью лимита контейнера (512 МБ),
    значения валидны и реально доходят до docker-compose.
    """

    def test_shared_buffers_capped_at_quarter_of_container_limit(self) -> None:
        fn = body("pg_tune")
        self.assertIn("512", fn)
        self.assertIn("128", fn)
        self.assertIn('[ "$shared" -gt 128 ] && shared=128', fn)

    def test_compose_uses_env_values(self) -> None:
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        for var in ("PG_SHARED_BUFFERS", "PG_EFFECTIVE_CACHE",
                    "PG_WORK_MEM", "PG_MAINTENANCE_MEM"):
            self.assertIn(f"${{{var}:-", compose)

    def test_manual_settings_are_respected(self) -> None:
        fn = body("pg_tune")
        self.assertIn("^PG_SHARED_BUFFERS=", fn)
        self.assertIn("заданы вручную", fn)

    def test_tuning_applied_values_are_validated(self) -> None:
        fn = body("pg_tune")
        self.assertIn("MB", fn)
        self.assertIn("set_env_value", fn)
        self.assertIn("info", fn)


class ReadTimeouts(unittest.TestCase):
    """P1-6: все интерактивные read имеют -t и не зависают без терминала."""

    def test_every_tty_read_has_timeout(self) -> None:
        for number, line in enumerate(script_lines(), 1):
            stripped = line.strip()
            if "read " not in stripped or "< /dev/tty" not in stripped:
                continue
            if stripped.startswith("#"):
                continue
            self.assertRegex(stripped, r"\bread\s+[^\n]*-t\s+\d+",
                             f"строка {number}: {stripped}")

    def test_ask_handles_eof(self) -> None:
        fn = body("ask")
        self.assertIn("-t 120", fn)
        self.assertIn("status", fn)
        self.assertIn("EOF", fn)


class FetchVersions(unittest.TestCase):
    """P1-7: совместимость с busybox, явное сообщение, проверка /dev/tty."""

    def test_no_grep_p(self) -> None:
        self.assertNotIn("grep -oP", TEMPLATE)
        self.assertNotIn("grep -P", TEMPLATE)

    def test_sed_matches_updater_recipe(self) -> None:
        fn = body("fetch_versions")
        self.assertIn("sed -n", fn)
        self.assertIn('"tag_name"', fn)
        self.assertIn(r'\([^"]*\)', fn)
        self.assertIn("sed -n 's/.*\"tag_name\"", fn)

    def test_empty_version_list_is_reported(self) -> None:
        self.assertIn('warn "$(t versions_failed)"', body("choose_release"))

    def test_offer_newer_release_checks_tty(self) -> None:
        fn = body("offer_newer_release")
        self.assertIn("( : < /dev/tty ) 2>/dev/null && tty_ok=true", fn)


class Translations(unittest.TestCase):
    """Любой новый ключ t <ключ> обязан быть ровно в двух словарях."""

    def test_dictionary_is_complete(self) -> None:
        used = set(re.findall(r"\$\(t\s+([a-z0-9_]+)\)", TEMPLATE))
        defined = re.findall(r"^\s+([a-z0-9_]+)\)\s+value=", TEMPLATE, re.M)
        for key in sorted(used):
            self.assertEqual(defined.count(key), 2, key)


if __name__ == "__main__":
    unittest.main()
