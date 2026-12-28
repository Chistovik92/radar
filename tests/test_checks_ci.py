#!/usr/bin/env python3
"""Проверка того, что все обязательные линтеры подключены в CI и run_checks.py.

Линтер, забытый в workflow, на машине разработчика не падает никогда; точно так
же локальный entrypoint без нового линтера даёт ложное ощущение полной проверки.
Тест сверяет реестр линтеров с .github/workflows/ci.yml и tools/run_checks.py.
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
CI = ROOT / ".github" / "workflows" / "ci.yml"
RUN_CHECKS = ROOT / "tools" / "run_checks.py"

# Все линтеры, обязательные для каждого PR.
REQUIRED_LINTERS = (
    "lint_names",
    "lint_undefined",
    "lint_pyversion",
    "lint_release",
    "lint_manifest",
    "lint_installer",
    "lint_shellorder",
    "lint_cli_parity",
    "lint_lore",
    "stamp_headers",
    "bash -n install.sh",
)


class ChecksCiTest(unittest.TestCase):
    def test_ci_calls_all_required_linters(self) -> None:
        text = CI.read_text(encoding="utf-8")
        missing = [name for name in REQUIRED_LINTERS if name not in text]
        self.assertEqual(missing, [], f"CI не вызывает: {', '.join(missing)}")

    def test_run_checks_contains_all_required_linters(self) -> None:
        source = RUN_CHECKS.read_text(encoding="utf-8")
        # Сверяем именно таблицу CHECKS, а не весь файл: упоминание в
        # комментарии или документации проверкой не является.
        match = re.search(r"CHECKS:\s*tuple.*?=\s*\((.*?)\n\)", source, re.S)
        self.assertIsNotNone(match, "CHECKS не найден в tools/run_checks.py")
        block = match.group(1)
        missing = [name for name in REQUIRED_LINTERS if name not in block]
        self.assertEqual(
            missing, [], f"tools/run_checks.py пропускает: {', '.join(missing)}"
        )
        self.assertIn("unittest", block, "run_checks.py не запускает unittest")

    def test_release_linter_is_in_ci_without_secrets(self) -> None:
        text = CI.read_text(encoding="utf-8")
        self.assertIn("python tools/lint_release.py", text)
        # Проверки в CI не должны требовать токенов или секретов.
        self.assertNotIn("secrets.", text)


if __name__ == "__main__":
    unittest.main()
