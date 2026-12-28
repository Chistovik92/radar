#!/usr/bin/env python3
"""Единый локальный прогон всех проверок проекта без секретов и сети.

    python3 tools/run_checks.py

Последовательно запускает одиннадцать линтеров и unittest, печатает сводку
и возвращает ненулевой код, если упала хотя бы одна проверка. На Windows
для `bash -n` ищется Git Bash; если его нет, шаг помечается пропущенным
с предупреждением.

Список линтеров сверяется с CI тестом tests/test_checks_ci.py — добавление
нового линтера требует обновить и его, и .github/workflows/ci.yml.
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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (название, команда). Команда'bash' обрабатывается отдельно с учётом ОС.
CHECKS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("lint_names", ("python", "tools/lint_names.py")),
    ("lint_undefined", ("python", "tools/lint_undefined.py")),
    ("lint_pyversion", ("python", "tools/lint_pyversion.py")),
    ("lint_release", ("python", "tools/lint_release.py")),
    ("lint_manifest", ("python", "tools/lint_manifest.py")),
    ("lint_installer", ("python", "tools/lint_installer.py")),
    ("lint_shellorder", ("python", "tools/lint_shellorder.py")),
    ("lint_cli_parity", ("python", "tools/lint_cli_parity.py")),
    ("lint_lore", ("python", "tools/lint_lore.py")),
    ("stamp_headers --check", ("python", "tools/stamp_headers.py", "--check")),
    ("bash -n install.sh", ("bash", "-n", "install.sh", "tools/install.template.sh")),
    ("unittest discover", ("python", "-m", "unittest", "discover", "-s", "tests")),
)

BASH_CANDIDATES = (
    "bash",
    r"C:\Program Files\Git\bin\bash.exe",
    r"C:\Program Files (x86)\Git\bin\bash.exe",
    r"C:\Program Files\Git\usr\bin\bash.exe",
)


def resolve_command(command: tuple[str, ...]) -> tuple[str, ...] | None:
    """Подменяет `python` на текущий интерпретатор и ищет bash на Windows."""
    exe, *args = command
    if exe == "python":
        exe = sys.executable
    elif exe == "bash":
        for candidate in BASH_CANDIDATES:
            found = shutil.which(candidate)
            if found:
                return (found, *args)
        return None
    return (exe, *args)


def run_check(name: str, command: tuple[str, ...]) -> str:
    resolved = resolve_command(command)
    if resolved is None:
        print(f"[SKIP] {name}: bash не найден (установите Git Bash)")
        return "SKIP"

    print(f"\n=== {name} ===", flush=True)
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    result = subprocess.run(resolved, cwd=ROOT, env=env, check=False)
    status = "OK" if result.returncode == 0 else "FAIL"
    print(f"[{status}] {name} (код {result.returncode})", flush=True)
    return status


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    results: list[tuple[str, str]] = []
    for name, command in CHECKS:
        # Остальные проверки всегда прогоняются: сводка показывает
        # все поломки за один проход.
        results.append((name, run_check(name, command)))

    failed = [name for name, status in results if status == "FAIL"]
    skipped = [name for name, status in results if status == "SKIP"]

    print("\n" + "=" * 60)
    print("СВОДКА ПРОВЕРОК")
    print("=" * 60)
    for name, status in results:
        print(f"  {status:4}  {name}")
    print("-" * 60)
    print(
        f"Всего: {len(results)} | OK: {len(results) - len(failed) - len(skipped)}"
        f" | FAIL: {len(failed)} | SKIP: {len(skipped)}"
    )
    if failed:
        print("Провалены: " + ", ".join(failed))
        return 1
    print("Все проверки пройдены.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
