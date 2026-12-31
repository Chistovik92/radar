#!/usr/bin/env python3
"""Офлайн-проверка обновления 6.0.4 → 6.0.5 поверх существующей установки.

Ни Docker, ни сети: проверяем тексты шаблона установщика, композента,
скриптов обновления/удаления и реально прогоняем фрагмент переноса
support.db на временной копии установки 6.0.4 через Git Bash.

Риск, из-за которого появился тест: в 6.0.5 путь БД поддержки переехал
из `data/support.db` (корень-common тома `./data`) в
`data/support/support.db` (внутрь тома `./data/support`), а старый файл
`.env` при обновлении не пересоздаётся. compose задаёт путь принудительно,
поэтому без переноса файла бот поддержки и панель тикетов открывали бы
пустую базу и теряли все тикеты.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import updater, wipe  # noqa: E402

TEMPLATE = (ROOT / "tools" / "install.template.sh").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
RESTORE = (ROOT / "tools" / "restore.sh").read_text(encoding="utf-8")
UNINSTALL = (ROOT / "tools" / "uninstall.sh").read_text(encoding="utf-8")
ENGINE = (ROOT / "support" / "db" / "engine.py").read_text(encoding="utf-8")
RELEASE_YML = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


def bash_executable() -> str | None:
    if os.name == "nt":
        for candidate in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ):
            if os.path.isfile(candidate):
                return candidate
        return None
    return shutil.which("bash")


def to_posix(path: str) -> str:
    path = path.replace("\\", "/")
    if len(path) > 1 and path[1] == ":":
        path = "/" + path[0].lower() + path[2:]
    return path


def section(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


def function_block(text: str, name: str) -> str:
    """Вырезать целиком функцию bash от строки `name() {` до `}` в колонке 0."""
    lines = text.splitlines(keepends=True)
    begin = next(i for i, line in enumerate(lines)
                 if line.startswith(f"{name}() {{"))
    end = next(i for i in range(begin + 1, len(lines))
               if lines[i].rstrip("\r\n") == "}")
    return "".join(lines[begin:end + 1])


class UpgradePaths(unittest.TestCase):
    """Совместимость путей/имён 6.0.4 и 6.0.5."""

    def test_containers_images_and_volumes_are_unchanged(self) -> None:
        for name in ("radar_container", "support_container", "radar_db",
                     "radar_image", "support_image"):
            self.assertIn(name, COMPOSE)
        self.assertIn("./data/support:/app/data", COMPOSE)
        self.assertIn("./.env:/app/.env:ro", section(COMPOSE, "  support:\n", "\n  #"))
        self.assertIn("- ./data:/app/data", section(COMPOSE, "  radar:\n", "\n  #"))
        service = section(COMPOSE, "  support:\n", "\n  #")
        self.assertIn("SUPPORT_DB_FILE: data/support.db", service)
        self.assertIn("SUPPORT_EXPORT_DIR: data/exports", service)

    def test_installer_migrates_old_support_db_and_exports(self) -> None:
        block = section(TEMPLATE, 'if [ -n "$(get_env_value SUPPORT_BOT_TOKEN)" ]; then',
                        "# --- обслуживание базы данных")
        self.assertIn('mv "$APP_DIR/data/support.db$suffix" "$APP_DIR/data/support/support.db$suffix"',
                      block)
        self.assertIn('set_env_value SUPPORT_DB_FILE "data/support.db"', block)
        self.assertIn('set_env_value SUPPORT_EXPORT_DIR "data/exports"', block)
        self.assertIn('SUPPORT_DB_FILE=data/support.db', TEMPLATE)
        self.assertIn('SUPPORT_EXPORT_DIR=data/exports', TEMPLATE)
        # compose переопределяет путь контейнера: /app/data/support.db
        # совпадает с хостским data/support/support.db
        self.assertIn("SUPPORT_DB_FILE: data/support.db", COMPOSE)

    def test_backup_includes_nested_support_db(self) -> None:
        backup = section(TEMPLATE, "make_backup() {", "# --- выбор базы данных")
        self.assertIn('sqlite_snapshot "$APP_DIR/$support_backup" "$staging/data/support"', backup)
        self.assertIn('support_backup="$(get_env_value SUPPORT_DB_FILE)"', backup)
        snapshot = section(TEMPLATE, "make_snapshot() {", "do_rollback() {")
        self.assertIn('sqlite_snapshot "$APP_DIR/$support_db" "$APP_DIR/data/.snapshot-support"',
                      snapshot)
        self.assertIn('data/.snapshot-support/', snapshot)
        restore = section(TEMPLATE, 'if [ -d "$staging/data" ]; then',
                          '    ok "$(t restore_data)"')
        self.assertIn('[ -f "$staging/data/support/support.db" ]', restore)
        self.assertIn('rm -f "$APP_DIR/data/support/support.db-wal" "$APP_DIR/data/support/support.db-shm"',
                      restore)

    def test_rollback_returns_support_db_to_604_path(self) -> None:
        fn = section(TEMPLATE, "do_rollback() {", "offer_rollback() {")
        self.assertIn('[ "$support_db" = "data/support/support.db" ]', fn)
        self.assertIn('mv "$APP_DIR/data/support/support.db$suffix" "$APP_DIR/data/support.db$suffix"',
                      fn)
        self.assertIn('data/.snapshot-support/', fn)

    def test_data_is_never_wiped_during_update(self) -> None:
        # Только --reset (полный сброс с подтверждением СБРОС) трогает data.
        reset = section(TEMPLATE, 'if [ "$FULL_RESET" = true ]; then',
                        'elif [ "$FORCE_REINSTALL" = true ]; then')
        self.assertIn('rm -rf "$APP_DIR/data/postgres" "$APP_DIR/data/support"', reset)
        reinstall = section(TEMPLATE, 'elif [ "$FORCE_REINSTALL" = true ]; then',
                            'ok "Режим: $MODE"')
        self.assertNotIn("data/", reinstall)
        destructive = [line.strip() for line in UNINSTALL.splitlines()
                       if "rm -rf" in line and not line.lstrip().startswith("#")]
        self.assertEqual(destructive, ['rm -rf "$APP_DIR"'])

    def test_restore_preserves_support_subdir_and_env(self) -> None:
        self.assertIn('cp -r "$STAGING/data/." "$APP_DIR/data/"', RESTORE)
        self.assertIn('cp "$STAGING/env.backup" "$APP_DIR/.env"', RESTORE)
        self.assertIn('DROP SCHEMA public CASCADE; CREATE SCHEMA public;', RESTORE)
        self.assertIn('psql -v ON_ERROR_STOP=1', RESTORE)


class UpgradeMechanics(unittest.TestCase):
    """Орфан-контейнеры, pg_tune/pg_wait_ready, схемы БД, SHA256."""

    def test_support_start_does_not_remove_caddy(self) -> None:
        """--remove-orphans на запуске поддержки удалял radar_tls (Caddy во втором compose)."""
        self.assertIn('$COMPOSE --profile support up -d support', TEMPLATE)
        self.assertNotIn('$COMPOSE --profile support up -d support --remove-orphans', TEMPLATE)
        self.assertIn('$COMPOSE $COMPOSE_ARGS up -d --remove-orphans', TEMPLATE)
        self.assertIn('$COMPOSE down --remove-orphans', TEMPLATE)

    def test_pg_tune_and_pg_wait_ready_safe_on_existing_radar_db(self) -> None:
        tune = section(TEMPLATE, "pg_tune() {", "TZ_VALUE=")
        self.assertIn('grep -qE \'^DB_BACKEND=postgres\' .env', tune)
        self.assertIn('grep -qE \'^PG_SHARED_BUFFERS=\' .env', tune)
        self.assertIn('set_env_value PG_SHARED_BUFFERS', tune)
        self.assertIn("pg_tune || true", TEMPLATE)
        wait = section(TEMPLATE, "pg_wait_ready() {", "run_questions() {")
        self.assertIn('docker exec radar_db pg_isready -U "$user" -d "$db" -t 2 -W 2', wait)
        self.assertIn('validate_pg_identifier "$user" "$db"', wait)
        self.assertIn("pg_wait_ready", wait)
        self.assertIn('for _ in $(seq 1 "$attempts")', wait)
        self.assertNotIn("for _ in $(seq 1 45)", TEMPLATE)
        self.assertGreaterEqual(TEMPLATE.count("pg_wait_ready \""), 4)

    def test_support_db_schema_adds_delivered_column(self) -> None:
        self.assertIn('ALTER TABLE ticket_messages ADD COLUMN delivered BOOLEAN NOT NULL DEFAULT {default}',
                      ENGINE)
        self.assertIn('default = "FALSE" if self.is_postgres else "0"', ENGINE)
        self.assertIn("PRAGMA table_info(ticket_messages)", ENGINE)
        self.assertIn("information_schema.columns", ENGINE)
        self.assertIn("create_all", ENGINE)

    def test_sha256_fail_closed_and_release_assets(self) -> None:
        self.assertIn('"$RADAR_ASSET_BASE/$tag/install.sh.sha256"', updater.SCRIPT)
        self.assertIn('"$RADAR_ASSET_BASE/$tag/tools/uninstall.sh.sha256"', wipe.SCRIPT)
        self.assertIn("RADAR_ASSET_BASE=", (ROOT / "radar" / "updater.py").read_text(encoding="utf-8"))
        self.assertIn("RADAR_ASSET_BASE=", (ROOT / "radar" / "wipe.py").read_text(encoding="utf-8"))
        self.assertIn("verify_sha256", updater.CHECK_SHA256)
        self.assertIn("[0-9a-f]{64}", updater.CHECK_SHA256)
        self.assertIn("for asset in install.sh tools/uninstall.sh; do", RELEASE_YML)
        self.assertIn("sha256sum \"$asset\" > \"$asset.sha256\"", RELEASE_YML)
        self.assertIn("install.sh.sha256 tools/uninstall.sh.sha256 --clobber", RELEASE_YML)
        self.assertIn("mv -f install.sh.new install.sh", updater.SCRIPT)
        self.assertLess(updater.SCRIPT.index("verify_sha256 install.sh.new"),
                        updater.SCRIPT.index("mv -f install.sh.new install.sh"))
        self.assertIn('f"RADAR_HOME={directory}"',
                      (ROOT / "radar" / "updater.py").read_text(encoding="utf-8"))


class MigrationSimulation(unittest.TestCase):
    """Имитация переноса файлов 6.0.4 → 6.0.5 в tmp-каталоге (без Docker)."""

    def setUp(self) -> None:
        self.bash = bash_executable()
        if self.bash is None:
            self.skipTest("нет bash")

    def run_migration(self, legacy: bool, already_new: bool = False) -> tuple[int, str, str, dict]:
        with tempfile.TemporaryDirectory(prefix="radar_604_") as tmp:
            app = Path(tmp)
            (app / "data").mkdir()
            (app / "data" / "support").mkdir()
            env = app / ".env"
            env.write_text(
                "BOT_TOKEN=111:aaa\nSUPERADMIN_ID=123456789\n"
                "SUPPORT_BOT_TOKEN=222:bbb\nSUPPORT_ADMIN_ID=123456789\n"
                "SUPPORT_DB_FILE=data/support.db\n"
                "SUPPORT_EXPORT_DIR=data/exports\n"
                "DB_BACKEND=sqlite\n",
                encoding="utf-8",
            )
            (app / "data" / "radar.db").write_bytes(b"radar-main-db")
            (app / "data" / "support.db").write_bytes(b"support-tickets-v604")
            (app / "data" / "support.db-wal").write_bytes(b"wal")
            (app / "data" / "support.db-shm").write_bytes(b"shm")
            (app / "data" / "exports").mkdir()
            (app / "data" / "exports" / "tickets.csv").write_text("id,body\n", encoding="utf-8")
            if already_new:
                (app / "data" / "support" / "support.db").write_bytes(b"support-tickets-v605")

            # Вырезаем из шаблона ровно блок переноса и реальные функции
            # env_fix_perms / set_env_value / get_env_value.
            self.assertIn("get_env_value", section(TEMPLATE, "set_env_value() {", "choose_database() {"))
            mig_start = TEMPLATE.index('    # Обновление до 6.0.5:')
            mig_end = TEMPLATE.index('    info "Бот поддержки: отдельный контейнер')
            migration = TEMPLATE[mig_start:mig_end]
            script = (
                "set -Eeuo pipefail\n"
                f'APP_DIR="{to_posix(str(app))}"\n'
                "LOG_FILE=/dev/null\n"
                "die_or_rollback() { printf 'FAIL: %s\\n' \"$*\" >&2; exit 1; }\n"
                "warn() { printf 'WARN: %s\\n' \"$*\"; }\n"
                "info() { printf 'INFO: %s\\n' \"$*\"; }\n"
                "log_raw() { :; }\n"
                + function_block(TEMPLATE, "env_fix_perms")
                + function_block(TEMPLATE, "set_env_value")
                + function_block(TEMPLATE, "get_env_value")
                + "\nif [ -n \"$(get_env_value SUPPORT_BOT_TOKEN)\" ]; then\n"
                + migration
                + "\nfi\n"
            )
            if not legacy:
                env.write_text(
                    "BOT_TOKEN=111:aaa\nSUPERADMIN_ID=123456789\n"
                    "SUPPORT_BOT_TOKEN=222:bbb\nSUPPORT_ADMIN_ID=123456789\n"
                    "SUPPORT_DB_FILE=data/support.db\n"
                    "SUPPORT_EXPORT_DIR=custom/exports\n"
                    "DB_BACKEND=sqlite\n",
                    encoding="utf-8",
                )
                script = (
                    "set -Eeuo pipefail\n"
                    f'APP_DIR="{to_posix(str(app))}"\n'
                    "LOG_FILE=/dev/null\n"
                    "die_or_rollback() { printf 'FAIL: %s\\n' \"$*\" >&2; exit 1; }\n"
                    "warn() { printf 'WARN: %s\\n' \"$*\"; }\n"
                    "info() { printf 'INFO: %s\\n' \"$*\"; }\n"
                    "log_raw() { :; }\n"
                    + function_block(TEMPLATE, "env_fix_perms")
                    + function_block(TEMPLATE, "set_env_value")
                    + function_block(TEMPLATE, "get_env_value")
                    + "\nif [ -n \"$(get_env_value SUPPORT_BOT_TOKEN)\" ]; then\n"
                    + migration
                    + "\nfi\n"
                )
            proc = subprocess.run([self.bash, "-c", script], cwd=tmp,
                                  capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=30)
            state = {
                "env": env.read_text(encoding="utf-8"),
                "radar_db": (app / "data" / "radar.db").read_bytes(),
                "support_db": (app / "data" / "support" / "support.db").read_bytes()
                if (app / "data" / "support" / "support.db").exists() else None,
                "legacy_support_db": (app / "data" / "support.db").exists(),
                "export": (app / "data" / "support" / "exports" / "tickets.csv").exists(),
            }
            return proc.returncode, proc.stdout, proc.stderr, state

    def test_upgrade_moves_tickets_without_touching_main_db(self) -> None:
        rc, out, err, state = self.run_migration(legacy=True)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(state["radar_db"], b"radar-main-db")
        self.assertEqual(state["support_db"], b"support-tickets-v604")
        self.assertFalse(state["legacy_support_db"])
        self.assertTrue(state["export"])
        self.assertIn("SUPPORT_DB_FILE=data/support.db", state["env"])
        self.assertIn("SUPPORT_EXPORT_DIR=data/exports", state["env"])
        self.assertIn("BOT_TOKEN=111:aaa", state["env"])
        self.assertIn("SUPPORT_BOT_TOKEN=222:bbb", state["env"])

    def test_existing_new_db_is_not_overwritten(self) -> None:
        rc, out, err, state = self.run_migration(legacy=True, already_new=True)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(state["support_db"], b"support-tickets-v605")
        self.assertTrue(state["legacy_support_db"])
        self.assertIn("SUPPORT_DB_FILE=data/support.db", state["env"])

    def test_custom_export_dir_is_respected(self) -> None:
        rc, out, err, state = self.run_migration(legacy=False)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("SUPPORT_EXPORT_DIR=custom/exports", state["env"])
        self.assertIn("SUPPORT_DB_FILE=data/support.db", state["env"])

    def test_intermediate_605_env_with_wrong_container_path_is_fixed(self) -> None:
        """Промежуточная 6.0.5 писала data/support/support.db в .env —
        внутри контейнера это пустая база /app/data/support/support.db."""
        with tempfile.TemporaryDirectory(prefix="radar_605_fix_") as tmp:
            app = Path(tmp)
            (app / "data" / "support").mkdir(parents=True)
            env = app / ".env"
            env.write_text(
                "BOT_TOKEN=111:aaa\nSUPPORT_BOT_TOKEN=222:bbb\n"
                "SUPPORT_ADMIN_ID=123456789\n"
                "SUPPORT_DB_FILE=data/support/support.db\n"
                "SUPPORT_EXPORT_DIR=data/support/exports\n",
                encoding="utf-8",
            )
            (app / "data" / "support" / "support.db").write_bytes(b"real-tickets")
            mig_start = TEMPLATE.index('    # Обновление до 6.0.5:')
            mig_end = TEMPLATE.index('    info "Бот поддержки: отдельный контейнер')
            script = (
                "set -Eeuo pipefail\n"
                f'APP_DIR="{to_posix(str(app))}"\n'
                "die_or_rollback() { printf 'FAIL: %s\\n' \"$*\" >&2; exit 1; }\n"
                "warn() { printf 'WARN: %s\\n' \"$*\"; }\n"
                "info() { printf 'INFO: %s\\n' \"$*\"; }\n"
                "log_raw() { :; }\n"
                + function_block(TEMPLATE, "env_fix_perms")
                + function_block(TEMPLATE, "set_env_value")
                + function_block(TEMPLATE, "get_env_value")
                + "\nif [ -n \"$(get_env_value SUPPORT_BOT_TOKEN)\" ]; then\n"
                + TEMPLATE[mig_start:mig_end]
                + "\nfi\n"
            )
            proc = subprocess.run([self.bash, "-c", script], cwd=tmp,
                                  capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual((app / "data" / "support" / "support.db").read_bytes(), b"real-tickets")
            self.assertIn("SUPPORT_DB_FILE=data/support.db", env.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
