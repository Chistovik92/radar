#!/usr/bin/env python3
"""Проверки P1 для обновления и удаления из панели.

Сценарии executor-а запускают на хосте код, скачанный с GitHub, от имени
root. `bash -n` ловит только синтаксис, но не подмену содержимого: поэтому
скачанный скрипт обязан сверяться с отдельным .sha256 файлом выпуска, а при
его отсутствии — отказываться (Fail Closed). Второй рубеж — валидация тега
до подстановки в URL: тег из GitHub API не должен уметь выйти за пределы
`$RADAR_RAW_BASE/$tag/`.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import stubcheck  # noqa: E402

stubcheck.install()

from radar import updater, wipe  # noqa: E402

BODY = b"#!/usr/bin/env bash\necho ok\n"

CURL_STUB = """#!/bin/bash
out=""
url=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        -o) out="$2"; shift 2 ;;
        *) url="$1"; shift ;;
    esac
done
case "$url" in
    *releases/latest) printf '{"tag_name": "%s"}\\n' "$MOCK_TAG" ;;
    *.sha256)
        if [ -f "$MOCK_SUM_FILE" ]; then cat "$MOCK_SUM_FILE"; else exit 22; fi
        ;;
    *.sh)
        if [ -n "$out" ]; then cp "$MOCK_SCRIPT" "$out"; else cat "$MOCK_SCRIPT"; fi
        ;;
    *) exit 22 ;;
esac
"""


def bash_executable() -> str | None:
    """Bash, в котором работают локальные функции и sha256sum."""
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


class TagValidation(unittest.TestCase):
    def test_accepts_only_version_tags(self) -> None:
        for tag in ("6.0.4", "v6.0.4", "1", "v1", "v1.2.3.4"):
            with self.subTest(tag=tag):
                self.assertTrue(updater.valid_tag(tag))

    def test_rejects_traversal_and_injection(self) -> None:
        for tag in (
            "", "main", "release-1", "v", "v6..4", "6.", ".6", "v6.0.4-rc1",
            "../main", "v6.0.4/../../x", "v6.0.4;rm -rf /", "v6.0.4\n",
            "v6.0.4&id", "v6.0.4/install.sh",
        ):
            with self.subTest(tag=tag):
                self.assertFalse(updater.valid_tag(tag))

    def test_fetch_latest_tag_uses_sed_and_timeout(self) -> None:
        source = Path(ROOT, "radar", "updater.py").read_text(encoding="utf-8")
        self.assertNotIn("grep -oP", source)
        self.assertIn("sed -n", updater.FETCH_TAG)
        self.assertIn("--max-time", updater.FETCH_TAG)

        payload = '{\n  "tag_name": "v6.0.4",\n  "name": "v6.0.4"\n}\n'
        with mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=payload)
            self.assertEqual(updater.fetch_latest_tag(), "v6.0.4")
            args, kwargs = run.call_args
            self.assertIn("--max-time", args[0])
            self.assertIn(str(kwargs["timeout"] - 5), args[0])

    def test_fetch_latest_tag_rejects_unsafe_tag(self) -> None:
        for tag in ("../main", "v6.0.4/../../x", "release-1", ""):
            with self.subTest(tag=tag), mock.patch("subprocess.run") as run:
                run.return_value = mock.Mock(
                    returncode=0, stdout=f'{{"tag_name": "{tag}"}}')
                self.assertEqual(updater.fetch_latest_tag(), "")

    def test_fetch_latest_tag_survives_failures(self) -> None:
        with mock.patch("subprocess.run", side_effect=OSError("нет curl")):
            self.assertEqual(updater.fetch_latest_tag(), "")
        with mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=22, stdout="")
            self.assertEqual(updater.fetch_latest_tag(), "")


class SharedRecipe(unittest.TestCase):
    """Получение тега и проверка SHA256 общие для updater и wipe."""

    def test_shared_blocks_are_reused(self) -> None:
        self.assertIn(updater.FETCH_TAG, updater.SCRIPT)
        self.assertIn(updater.VALIDATE_TAG, updater.SCRIPT)
        self.assertIn(updater.CHECK_SHA256, updater.SCRIPT)
        for part in (updater.FETCH_TAG, updater.VALIDATE_TAG,
                     updater.CHECK_SHA256):
            self.assertIn(part, wipe.SCRIPT)
        for script in (updater.SCRIPT, wipe.SCRIPT):
            self.assertNotIn("grep -oP", script)
            self.assertIn("grep -Eq", script)

    def test_sha256_checked_before_swap_and_run(self) -> None:
        script = updater.SCRIPT
        verify = script.index("verify_sha256 install.sh.new")
        syntax = script.index("bash -n install.sh.new")
        swap = script.index("mv -f install.sh.new install.sh")
        run = script.index("bash install.sh --skip-updates")
        self.assertLess(verify, syntax)
        self.assertLess(swap, run)

    def test_wipe_sha256_checked_before_run(self) -> None:
        script = wipe.SCRIPT
        verify = script.index("verify_sha256 /tmp/uninstall.sh")
        syntax = script.index("bash -n /tmp/uninstall.sh")
        run = script.index("bash /tmp/uninstall.sh --yes")
        self.assertLess(verify, syntax)
        self.assertLess(syntax, run)

    def test_fail_closed_when_sum_missing(self) -> None:
        for script, url in (
            (updater.SCRIPT, "$RADAR_ASSET_BASE/$tag/install.sh.sha256"),
            (wipe.SCRIPT, "$RADAR_ASSET_BASE/$tag/tools/uninstall.sh.sha256"),
        ):
            with self.subTest(url=url):
                self.assertIn(url, script)
                self.assertIn("непроверенный скрипт не запускаю", script)
                self.assertIn("sha256sum", script)
                self.assertIn("[0-9a-f]{64}", script)

    def test_checksums_come_from_release_assets_not_raw_tree(self) -> None:
        # release.yml публикует .sha256 ассетами релиза, а не файлами git-дерева:
        # raw.githubusercontent.com на них отдаёт 404, поэтому чексуммы берём
        # с /releases/download/<tag>/..., а сам скрипт — с raw-пути.
        for script in (updater.SCRIPT, wipe.SCRIPT):
            self.assertIn("RADAR_ASSET_BASE", script)
            self.assertNotIn("$RADAR_RAW_BASE/$tag/", script.split("verify_sha256")[-1])
        self.assertIn("/releases/download", updater.ASSET_BASE)
        self.assertIn("RADAR_ASSET_BASE=",
                      Path(updater.__file__).read_text(encoding="utf-8"))
        self.assertIn("RADAR_ASSET_BASE=",
                      Path(wipe.__file__).read_text(encoding="utf-8"))


class ScriptExecution(unittest.TestCase):
    """Прогон обоих сценариев с подставным curl: успех и Fail Closed."""

    def setUp(self) -> None:
        self.bash = bash_executable()
        if self.bash is None:
            self.skipTest("нет bash")
        probe = subprocess.run(
            [self.bash, "-c", 'f(){ echo ok; }; x="$(f)"; printf "%s" "$x"'],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15,
        )
        if probe.returncode != 0 or probe.stdout.strip() != "ok":
            self.skipTest("bash не поддерживает подстановку локальных функций")
        if not shutil.which("sha256sum") and not os.path.isfile(
                r"C:\Program Files\Git\usr\bin\sha256sum.exe"):
            self.skipTest("нет sha256sum")

    def run_script(self, script: str, tag: str, sum_text: str | None,
                   script_name: str) -> tuple[int, str, str, str]:
        with tempfile.TemporaryDirectory(prefix="radar_p1_") as tmp:
            posix = to_posix(tmp)
            bindir = os.path.join(tmp, "bin")
            os.makedirs(bindir, exist_ok=True)
            stub = os.path.join(bindir, "curl")
            with open(stub, "w", encoding="utf-8") as handle:
                handle.write(CURL_STUB)
            os.chmod(stub, 0o755)
            fixture = os.path.join(tmp, "payload")
            # Скрипт-заглушка помечает запуск, не меняя содержимого:
            # чексумма вычисляется по тем же байтам, что и подставляются.
            with open(fixture, "wb") as handle:
                handle.write(BODY +
                             b'echo ok > "$RADAR_HOST_DIR/EXECUTED"\n')
            sums = os.path.join(tmp, "sum.txt")
            if sum_text is not None:
                with open(sums, "w", encoding="utf-8") as handle:
                    handle.write(sum_text)
            env = os.environ.copy()
            # Git Bash добавляет системные каталоги в начало PATH при старте,
            # поэтому подставляем свой bin уже внутри самого сценария.
            env["RADAR_TEST_BIN"] = to_posix(bindir)
            env["RADAR_RELEASES_LATEST"] = "http://mock/releases/latest"
            env["RADAR_RAW_BASE"] = "http://mock"
            env["RADAR_ASSET_BASE"] = "http://mock/assets"
            env["RADAR_HOST_DIR"] = posix
            env["RADAR_HOME"] = posix
            env["MOCK_TAG"] = tag
            env["MOCK_SCRIPT"] = posix + "/payload"
            env["MOCK_SUM_FILE"] = posix + "/sum.txt"
            env["RADAR_ASKED"] = "1"
            env["NO_ANIMATION"] = "1"
            command = (
                'PATH="$RADAR_TEST_BIN:$PATH"; export PATH; '
            ) + script
            proc = subprocess.run([self.bash, "-c", command], cwd=tmp, env=env,
                                  capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=30)
            marker = os.path.join(tmp, "EXECUTED")
            executed = os.path.isfile(marker)
            self.assertFalse(os.path.exists(os.path.join(tmp, "install.sh.new")),
                             "непроверенный файл не должен оставаться на диске")
            return proc.returncode, proc.stdout, proc.stderr, "EXECUTED" if executed else ""

    def good_sum(self) -> str:
        body = BODY + b'echo ok > "$RADAR_HOST_DIR/EXECUTED"\n'
        return hashlib.sha256(body).hexdigest() + "  install.sh\n"

    def test_updater_runs_when_checksum_matches(self) -> None:
        rc, out, err, executed = self.run_script(
            updater.SCRIPT, "v6.0.4", self.good_sum(), "install.sh")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(executed, "EXECUTED")

    def test_wipe_runs_when_checksum_matches(self) -> None:
        rc, out, err, executed = self.run_script(
            wipe.SCRIPT, "6.0.4", self.good_sum(), "uninstall.sh")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(executed, "EXECUTED")

    def test_missing_checksum_fails_closed(self) -> None:
        for name, script, file_name in (
            ("updater", updater.SCRIPT, "install.sh"),
            ("wipe", wipe.SCRIPT, "uninstall.sh"),
        ):
            with self.subTest(name=name):
                rc, out, err, executed = self.run_script(
                    script, "v6.0.4", None, file_name)
                self.assertNotEqual(rc, 0)
                self.assertEqual(executed, "")
                self.assertIn("непроверенный скрипт не запускаю", out + err)

    def test_mismatched_checksum_fails_closed(self) -> None:
        for name, script, file_name in (
            ("updater", updater.SCRIPT, "install.sh"),
            ("wipe", wipe.SCRIPT, "uninstall.sh"),
        ):
            with self.subTest(name=name):
                rc, out, err, executed = self.run_script(
                    script, "v6.0.4", "0" * 64 + "  install.sh\n", file_name)
                self.assertNotEqual(rc, 0)
                self.assertEqual(executed, "")
                self.assertIn("SHA256 не совпал", out + err)

    def test_malformed_checksum_fails_closed(self) -> None:
        rc, out, err, executed = self.run_script(
            updater.SCRIPT, "v6.0.4", "not-a-checksum\n", "install.sh")
        self.assertNotEqual(rc, 0)
        self.assertEqual(executed, "")
        self.assertIn("чексумма выпуска не прочитана", out + err)

    def test_traversal_tag_is_rejected(self) -> None:
        for tag in ("../main", "v6.0.4/../../x", "v6.0.4;echo pwned", "release-1"):
            with self.subTest(tag=tag):
                rc, out, err, executed = self.run_script(
                    updater.SCRIPT, tag, self.good_sum(), "install.sh")
                self.assertNotEqual(rc, 0)
                self.assertEqual(executed, "")
                self.assertIn("тег не прошёл проверку", out + err)


if __name__ == "__main__":
    unittest.main()
