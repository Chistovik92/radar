#!/usr/bin/env python3
"""Тесты устойчивости tools/auto-update.sh к подмене и взлому."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "tools" / "auto-update.sh").read_text("utf-8")
RELEASE_WF = (ROOT / ".github" / "workflows" / "release.yml").read_text("utf-8")
TEMPLATE = (ROOT / "tools" / "install.template.sh").read_text("utf-8")


class AutoUpdateSecurityTests(unittest.TestCase):
    def test_fail_closed_signature_and_host_allowlist(self) -> None:
        self.assertIn("gpg --batch --verify", SCRIPT)
        self.assertIn("SHA256 install.sh не совпал", SCRIPT)
        self.assertIn("project=radar", SCRIPT)
        self.assertIn("repository=${REPO}", SCRIPT)
        self.assertIn("tag=${tag}", SCRIPT)
        self.assertIn("--proto '=https' --proto-redir '=https'", SCRIPT)
        self.assertIn("Запрещённый хост", SCRIPT)
        self.assertIn("bash -n", SCRIPT)

    def test_trust_key_is_outside_repo_and_root_only(self) -> None:
        self.assertIn('TRUST_DIR="/etc/radar-release-key"', SCRIPT)
        self.assertIn('[ "$(stat -c %U "$TRUST_KEY")" = "root" ]', SCRIPT)
        self.assertIn('[ "$(stat -c %a "$TRUST_KEY")" = "444" ]', SCRIPT)
        self.assertNotIn("RADAR_RELEASE_PUBLIC_KEY=\"-----BEGIN", SCRIPT)
        # Ключ не коммитится в репозиторий, иначе его подменит взломщик GitHub.
        self.assertFalse(list((ROOT / "tools" / "auto-update").rglob("*.asc")))

    def test_no_destructive_flags_and_lock(self) -> None:
        self.assertNotIn("install.sh\" --reset", SCRIPT)
        self.assertNotIn("install.sh\" --wipe", SCRIPT)
        self.assertNotIn("install.sh\" --recreate-env", SCRIPT)
        self.assertIn("flock -n 9", SCRIPT)
        self.assertIn("--rollback", SCRIPT)
        self.assertIn("backups/auto-pre-", SCRIPT)
        self.assertIn("Предварительный бэкап не создан, обновление отменено", SCRIPT)
        self.assertIn("make_pre_backup", SCRIPT)
        self.assertIn("sqlite3", SCRIPT)
        self.assertIn("chmod 600 \"$dest\"", SCRIPT)
        self.assertIn("MIN_FREE_MB", SCRIPT)

    def test_tag_validation_and_version_monotonicity(self) -> None:
        self.assertIn("TAG_RE='^v?[0-9]+(\\.[0-9]+)*$'", SCRIPT)
        self.assertIn("sort -V", SCRIPT)
        self.assertIn("Некорректный тег релиза", SCRIPT)

    def test_release_workflow_signs_manifest(self) -> None:
        self.assertIn("RADAR_RELEASE_GPG_KEY", RELEASE_WF)
        self.assertIn("gpg --batch --yes --armor --detach-sign", RELEASE_WF)
        self.assertIn("project=radar", RELEASE_WF)
        self.assertIn("repository=Chistovik92/radar", RELEASE_WF)
        self.assertIn("manifest.txt.asc", RELEASE_WF)
        self.assertIn("cat install.sh.sha256", RELEASE_WF)

    def test_installer_has_noninteractive_auto_update_mode(self) -> None:
        self.assertIn("--auto-update)", TEMPLATE)
        self.assertIn("AUTO_UPDATE=true; CLI_MODE_SET=true; SKIP_UPDATES=true", TEMPLATE)
        self.assertIn("Автообновление требует существующий .env", TEMPLATE)
        self.assertIn('[ "$AUTO_UPDATE" = true ] && return 0', TEMPLATE)


if __name__ == "__main__":
    unittest.main()
