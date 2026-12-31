#!/usr/bin/env python3
"""Статические гарантии установки отдельного бота поддержки."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name: str) -> str:
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


class SupportInstallTests(unittest.TestCase):
    def test_panel_and_bot_share_one_support_db_path(self) -> None:
        """Панель и support_container обязаны читать один и тот же файл БД."""
        compose = read("docker-compose.yml")
        service = compose.split("  support:\n", 1)[1].split("\n  #", 1)[0]
        self.assertIn("SUPPORT_DB_FILE: data/support.db", service)
        self.assertIn("SUPPORT_EXPORT_DIR: data/exports", service)
        self.assertIn("./data/support:/app/data", service)
        panel = read("radar/web/support_tickets.py")
        self.assertIn('"data/support.db"', panel)
        settings = read("support/core/config.py")
        self.assertIn('"data/support.db"', settings)
        self.assertEqual(
            panel.count('"data/support.db"'),
            1,
            "общий путь задаётся один раз и используется и в _support_url(), и в available()",
        )

    def test_compose_service_is_separate_and_has_no_host_access(self) -> None:
        compose = read("docker-compose.yml")
        service = compose.split("  support:\n", 1)[1].split("\n  #", 1)[0]
        self.assertIn('profiles: ["support"]', service)
        self.assertIn("container_name: support_container", service)
        self.assertIn("image: support_image", service)
        self.assertIn("./data/support:/app/data", service)
        self.assertIn("./.env:/app/.env:ro", service)
        self.assertIn("SUPPORT_DB_FILE: data/support.db", service)
        self.assertIn("SUPPORT_EXPORT_DIR: data/exports", service)
        self.assertIn("SUPPORT_AI: ${SUPPORT_AI:-0}", service)
        self.assertNotIn("ports:", service)
        self.assertNotIn("docker.sock", service)

    def test_installer_keeps_main_bot_independent(self) -> None:
        source = read("tools/install.template.sh")
        self.assertIn("SUPPORT_INSTALL=false", source)
        self.assertIn("warn \"Образ поддержки не собран; основной бот будет установлен независимо\"", source)
        self.assertIn("$COMPOSE --profile support up -d support", source)
        self.assertNotIn('COMPOSE_ARGS="$COMPOSE_ARGS --profile support"', source)
        self.assertIn("Токен поддержки должен отличаться от BOT_TOKEN", source)

    def test_support_start_does_not_remove_caddy(self) -> None:
        """Запуск поддержки не должен уносить radar_tls (orphan во втором compose)."""
        source = read("tools/install.template.sh")
        line = next(
            item for item in source.splitlines()
            if "$COMPOSE --profile support up -d support" in item
        )
        self.assertNotIn("--remove-orphans", line)
        block = source.split(line, 1)[1].split("\nfi", 1)[0]
        self.assertIn("ensure_tls_running", block)
        self.assertIn("ensure_tls_running", read("install.sh"))

    def test_manifest_contains_every_support_source(self) -> None:
        from tools import build_installer

        expected = {
            os.path.relpath(os.path.join(directory, name), ROOT).replace("\\", "/")
            for directory, _, files in os.walk(os.path.join(ROOT, "support"))
            for name in files
            if name.endswith((".py", ".txt", ".md", ".example")) or name == "Dockerfile"
        }
        self.assertEqual(expected - set(build_installer.MANIFEST), set())

    def test_generated_installer_contains_support(self) -> None:
        installer = read("install.sh")
        for marker in ("SUPPORT_BOT_TOKEN", "support_container", "support_image",
                       "support/requirements-ai.txt", "support/README.md"):
            self.assertIn(marker, installer)


if __name__ == "__main__":
    unittest.main()
