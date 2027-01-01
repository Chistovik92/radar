#!/usr/bin/env python3
"""Собирает автономный install.sh, встраивая все исходники проекта.

    python3 tools/build_installer.py

Файлы попадают в установщик в виде heredoc-блоков, поэтому install.sh
не требует git и разворачивает проект одной командой.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "tools" / "install.template.sh"
OUTPUT = ROOT / "install.sh"

# Порядок важен только для читаемости логов установки.
MANIFEST = [
    "requirements.txt",
    "requirements-voice.txt",
    "licenses/not_a_music-Apache-2.0.txt",
    "Dockerfile",
    "docker-compose.yml",
    "alembic.ini",
    ".dockerignore",
    "main.py",
    "radar/__init__.py",
    "radar/config.py",
    "radar/textutils.py",
    "radar/netcache.py",
    "radar/roles.py",
    "radar/ratelimit.py",
    "radar/releases.py",
    "radar/stars_rate.py",
    "radar/github_releases.py",
    "radar/matching.py",
    "radar/identity.py",
    "radar/features.py",
    "radar/logs.py",
    "radar/presets.py",
    "radar/sourcecheck.py",
    "radar/sos.py",
    "radar/media.py",
    "radar/transcode.py",
    "radar/images.py",
    "radar/secrets.py",
    "radar/aibench.py",
    "radar/proxy.py",
    "radar/provider.py",
    "radar/digest.py",
    "radar/quiet.py",
    "radar/profiling.py",
    "radar/astro.py",
    "radar/restartnotice.py",
    "radar/shortener.py",
    "radar/partners.py",
    "radar/promo.py",
    "radar/i18n.py",
    "radar/i18n_fa.py",
    "radar/i18n_uk.py",
    "radar/i18n_zh.py",
    "radar/mediaquota.py",
    "radar/subscription.py",
    "radar/backup.py",
    "radar/dbcare.py",
    "radar/weather_image.py",
    "radar/weather_widget.py",
    "radar/support_store.py",
    "radar/support_notifier.py",
    "radar/support_closer.py",
    "radar/web/__init__.py",
    "radar/web/auth.py",
    "radar/web/audit.py",
    "radar/web/panel.py",
    "radar/web/support_tickets.py",
    "radar/web/appapi.py",
    "radar/web/adminpages.py",
    "radar/web/settingspages.py",
    "radar/web/landing_content.py",
    "radar/web/sitepages.py",
    "radar/web/backup.py",
    "radar/web/landing.py",
    "radar/web/static/landing/landing.js",
    "radar/web/static/landing/landing.css",
    "radar/web/public_pages.py",
    "radar/web/widgets.py",
    "radar/db/__init__.py",
    "radar/db/models.py",
    "radar/db/engine.py",
    "radar/db/repo.py",
    "radar/db/importer.py",
    "radar/db/transfer.py",
    "radar/doctor.py",
    "migrations/env.py",
    "migrations/script.py.mako",
    "migrations/versions/0001_initial.py",
    "migrations/versions/0002_short_links.py",
    "migrations/versions/0003_promo_codes.py",
    "migrations/versions/0004_lang_and_media_quota.py",
    "migrations/versions/0005_subscription_state.py",
    "migrations/versions/0006_user_music.py",
    "radar/platforms/__init__.py",
    "radar/platforms/base.py",
    "radar/platforms/max.py",
    "radar/platforms/maxbot.py",
    "radar/platforms/discord.py",
    "radar/platforms/discordbot.py",
    "radar/platforms/vk.py",
    "radar/platforms/vkbot.py",
    "radar/platforms/textbot.py",
    "radar/links.py",
    "radar/mirror.py",
    "radar/handlers/linking.py",
    "radar/storage.py",
    "radar/exporting.py",
    "radar/ai.py",
    "radar/geocode.py",
    "radar/weather.py",
    "radar/sources.py",
    "radar/sourceedit.py",
    "radar/sourceseed.py",
    "radar/filedrop.py",
    "radar/agents.py",
    "radar/aistar.py",
    "radar/redeem.py",
    "radar/tg.py",
    "radar/timezones.py",
    "radar/keyboards.py",
    "radar/states.py",
    "radar/middlewares.py",
    "radar/monitor.py",
    "radar/health.py",
    "radar/netguard.py",
    "radar/dockerapi.py",
    "radar/appapi.py",
    "radar/settingsets.py",
    "radar/sourceprune.py",
    "radar/vpnslots.py",
    "radar/updater.py",
    "radar/uploads.py",
    "radar/wipe.py",
    "radar/moderation.py",
    "radar/chatlink.py",
    "radar/cloudstore.py",
    "radar/rclonerc.py",
    "radar/metrics.py",
    "radar/adfilter.py",
    "radar/musicmeta.py",
    "radar/chatpost.py",
    "radar/handlers/group.py",
    "radar/handlers/chats.py",
    "radar/adminsock.py",
    "radar/accounts.py",
    "radar/cli.py",
    "radar/cli_ops.py",
    "radar/ops.py",
    "radar/discordmusic.py",
    "radar/discordverify.py",
    "radar/cli_admin.py",
    "radar/cli_extra.py",
    "radar/cli_ai.py",
    "radar/clitext.py",
    "radar/__main__.py",
    # Скрипты обслуживания теперь едут на сервер вместе с кодом.
    # До 4.9.8.10 установщик только печатал команду curl, и «запустить
    # из командной строки» начиналось со скачивания.
    "tools/uninstall.sh",
    "tools/restore.sh",
    "tools/radarctl.sh",
    "radar/rustdesk.py",
    "radar/vpnpanels.py",
    "radar/vpn.py",
    "radar/payments.py",
    "radar/vpnsales.py",
    "radar/vpnbot.py",
    "radar/handlers/__init__.py",
    "radar/handlers/common.py",
    "radar/handlers/locations.py",
    "radar/handlers/settings.py",
    "radar/handlers/sources.py",
    "radar/handlers/users.py",
    "radar/handlers/features.py",
    "radar/handlers/logs.py",
    "radar/handlers/perf.py",
    "radar/handlers/shortlink.py",
    "radar/handlers/partners.py",
    "radar/handlers/history.py",
    "radar/handlers/language.py",
    "radar/handlers/sos.py",
    "radar/handlers/media.py",
    "radar/handlers/settings_admin.py",
    "radar/handlers/network.py",
    "radar/handlers/rustdesk.py",
    "radar/handlers/vpn.py",
    "radar/handlers/digest.py",
    "radar/handlers/documents.py",
    "radar/handlers/subscription.py",
    "radar/handlers/assistant.py",
    "radar/handlers/linkcheck.py",
    "radar/cookies.py",
    "radar/music.py",
    "radar/musicsearch.py",
    "radar/music_social.py",
    "radar/handlers/music.py",
    "radar/handlers/music_search.py",
    "radar/handlers/music_social.py",
    "support/__init__.py",
    "support/__main__.py",
    "support/main.py",
    "support/i18n.py",
    "support/requirements.txt",
    "support/requirements-ai.txt",
    "support/README.md",
    "support/.env.example",
    "support/Dockerfile",
    "support/core/__init__.py",
    "support/core/config.py",
    "support/core/stt.py",
    "support/core/roles.py",
    "support/core/classify.py",
    "support/core/attachments.py",
    "support/core/stt.py",
    "support/core/export.py",
    "support/core/sla.py",
    "support/db/__init__.py",
    "support/db/models.py",
    "support/db/engine.py",
    "support/db/repo.py",
    "support/handlers/__init__.py",
    "support/handlers/common.py",
    "support/handlers/client.py",
    "support/handlers/operator.py",
    "support/handlers/group.py",
    "multitool/__init__.py",
    "multitool/linkcheck/__init__.py",
    "multitool/linkcheck/analyze.py",
    "multitool/linkcheck/netcheck.py",
    "multitool/linkcheck/report.py",
    "radar/supervisor.py",
    "radar/startup.py",
    "radar/support_notifier.py",
    "radar/support_closer.py",
    "radar/handlers/media_helpers.py",
    "radar/handlers/media_format.py",
    "radar/web/panel_assets.py",
]

def version() -> str:
    source = (ROOT / "radar" / "__init__.py").read_text("utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', source, re.M)
    if not match:
        sys.exit("Не найден __version__ в radar/__init__.py")
    return match.group(1)


def render_files() -> str:
    directories = sorted({os.path.dirname(name) for name in MANIFEST if os.path.dirname(name)})
    lines: list[str] = []
    if directories:
        lines.append("mkdir -p " + " ".join(f'"{d}"' for d in directories))
    lines.append(f"FILE_COUNT={len(MANIFEST)}")

    for index, name in enumerate(MANIFEST):
        path = ROOT / name
        if not path.exists():
            sys.exit(f"Файл манифеста отсутствует: {name}")
        # Минифицированные GLSL-строки Three.js содержат trailing spaces;
        # не переносим их в heredoc, чтобы весь релиз проходил diff --check.
        body = "\n".join(line.rstrip() for line in path.read_text("utf-8").splitlines())
        delimiter = f"RADAR_FILE_{index:02d}"
        for line in body.splitlines():
            if line.strip() == delimiter:
                sys.exit(f"{name} содержит строку-разделитель {delimiter}")
        lines.append(f'printf "  %s·%s %s\\n" "$C_DIM" "$C_RESET" "{name}"')
        lines.append(f'cat > "{name}" <<\'{delimiter}\'')
        lines.append(body)
        lines.append(delimiter)
    return "\n".join(lines)


def main() -> None:
    current = version()
    template = TEMPLATE.read_text("utf-8")
    if "@@FILES@@" not in template:
        sys.exit("В шаблоне нет маркера @@FILES@@")
    result = template.replace("@@VERSION@@", current).replace("@@FILES@@", render_files())
    # Встроенный restore.sh раньше поддерживался вручную в шаблоне и
    # разошёлся с tools/restore.sh: на сервере появлялись два разных скрипта.
    # Берём единственный источник правды — рабочий tools/restore.sh.
    marker = "__RESTORE_SCRIPT__\nRADAR_RESTORE_EOF"
    if marker not in result:
        sys.exit("В шаблоне нет маркера встроенного restore.sh")
    restore_body = (ROOT / "tools" / "restore.sh").read_text("utf-8").rstrip("\n")
    result = result.replace(marker, restore_body + "\nRADAR_RESTORE_EOF", 1)
    # newline="\n" обязателен: без него write_text на Windows переводит
    # строки в CRLF, и рабочий install.sh перестаёт запускаться на
    # сервере (bash видит \r в shebang). В git файл нормализуется
    # .gitattributes, но проверка из CLAUDE.md требует LF и в рабочей
    # копии — на ней и ловится.
    OUTPUT.write_text(result, encoding="utf-8", newline="\n")
    OUTPUT.chmod(0o755)
    print(
        f"install.sh собран: версия {current}, файлов {len(MANIFEST)}, "
        f"строк {result.count(chr(10)) + 1}"
    )


if __name__ == "__main__":
    main()
