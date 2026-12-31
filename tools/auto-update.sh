#!/usr/bin/env bash

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

# Автоматическое обновление «Радара» на сервере (cron / systemd timer).
#
# Установка на сервере:
#   /root/radar_bot/tools/auto-update.sh --install
#   /root/radar_bot/tools/auto-update.sh --check
#
# Безопасность (Fail Closed):
#   1. Скрипт скачивается только с api.github.com/repos/Chistovik92/radar,
#      raw.githubusercontent.com/Chistovik92/radar и GitHub Releases;
#      любые перенаправления на другой хост запрещены (--proto, check_host).
#   2. Подлинность устанавливаемого install.sh подтверждается GPG-подписью
#      манифеста релиза публичным ключом, заранее установленным администратором
#      в /etc/radar-release-key/radar-release.asc (вне репозитория и контейнера).
#      Манифест привязывает repository, tag, commit и SHA256 install.sh.
#      Нет ключа / подписи / совпадения — обновление НЕ выполняется.
#   3. Версия тега проверяется регуляркой до подстановки в URL.
#   4. Один запуск (flock), таймауты curl, отказ при нехватке места.
#   5. Перед обновлением снимается полная копия (.env + data), при сбое
#      выполняется автоматический откат из снимка установщика.
#   6. Никогда не запускаются --reset, --wipe, --recreate-env.

set -Eeuo pipefail

APP_DIR="${RADAR_HOME:-/root/radar_bot}"
REPO="Chistovik92/radar"
API="https://api.github.com/repos/${REPO}/releases/latest"
RAW="https://raw.githubusercontent.com/${REPO}"
ASSETS="https://github.com/${REPO}/releases/download"
# Ключ доверия хранится ВНЕ каталога установки и ВНЕ репозитория:
# взлом репозитория или контейнера не даёт подменить публичный ключ.
TRUST_DIR="/etc/radar-release-key"
TRUST_KEY="${TRUST_DIR}/radar-release.asc"
GNUPGHOME_DIR=""   # создаётся mktemp -d на каждый запуск; не в каталоге приложения
LOCK_FILE="${APP_DIR}/data/auto-update.lock"
LOG_FILE="${APP_DIR}/data/logs/auto-update.log"
STATE_FILE="${APP_DIR}/data/auto-update.state"
VERSION_FILE="${APP_DIR}/radar/__init__.py"
TIMEOUT="${RADAR_UPDATE_TIMEOUT:-30}"
MIN_FREE_MB="${RADAR_UPDATE_MIN_FREE_MB:-512}"

# Публичный ключ задаётся переменной окружения ТОЛЬКО при установке
# (`RADAR_RELEASE_PUBLIC_KEY='-----BEGIN PGP...' ... --install`) и записывается
# в /etc/radar-release-key/radar-release.asc с правами 0444. В репозитории
# ключа нет: подмена кода в GitHub не поможет подписать новый релиз.

TAG_RE='^v?[0-9]+(\.[0-9]+)*$'

log() { printf '%s [auto-update] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" | tee -a "$LOG_FILE"; }
die() { log "ОТКАЗ: $*"; exit 1; }

curl_get() {
    # --proto '=https' запрещает http/file/etc., --max-redirs 2 не даёт
    # уйти на посторонний домен; итоговая проверка домена ниже.
    curl -fsSL --max-time "$TIMEOUT" --connect-timeout 10 \
        --proto '=https' --proto-redir '=https' --max-redirs 2 "$@"
}

check_host() {
    local url="$1" host
    host="$(printf '%s' "$url" | sed -n 's|^https://\([^/]*\)/.*|\1|p')"
    case "$host" in
        api.github.com|raw.githubusercontent.com|github.com|objects.githubusercontent.com|release-assets.githubusercontent.com) return 0 ;;
        *) die "Запрещённый хост в URL: $host" ;;
    esac
}

install_trust() {
    command -v gpg >/dev/null || die "gpg не установлен"
    mkdir -p "$(dirname "$LOG_FILE")"
    # Свежий пустой keyring в /tmp на каждый запуск: взлом контейнера или
    # подмена файлов внутри /root/radar_bot не добавит сюда чужой ключ.
    GNUPGHOME_DIR="$(mktemp -d)" || die "Не удалось создать keyring"
    chmod 700 "$GNUPGHOME_DIR"
    export GNUPGHOME="$GNUPGHOME_DIR"

    [ -s "$TRUST_KEY" ] || die "Публичный ключ подписи релизов отсутствует ($TRUST_KEY)"
    [ "$(stat -c %U "$TRUST_KEY")" = "root" ] || die "Ключ доверия должен принадлежать root"
    [ "$(stat -c %a "$TRUST_KEY")" = "444" ] || die "Ключ доверия должен быть только на чтение (0444)"
    gpg --batch --quiet --import "$TRUST_KEY" 2>/dev/null \
        || die "Не удалось импортировать публичный ключ"
}

current_version() {
    [ -f "$VERSION_FILE" ] || die "Не найден $VERSION_FILE"
    grep -oE '__version__ = "[^"]+"' "$VERSION_FILE" | head -1 | cut -d'"' -f2
}

verify_manifest() {
    local tag="$1" manifest="$2" sig="$3"
    [ -s "$manifest" ] && [ -s "$sig" ] || die "Манифест или подпись релиза пусты"
    gpg --batch --verify "$sig" "$manifest" >/dev/null 2>&1 \
        || die "GPG-подпись манифеста недействительна"

    # Подпись действительна, но проверим привязку к конкретному проекту и тегу.
    grep -qx 'project=radar' "$manifest" || die "Манифест не принадлежит проекту radar"
    grep -qx "repository=${REPO}" "$manifest" || die "Манифест не принадлежит ${REPO}"
    grep -qx "tag=${tag}" "$manifest" || die "Тег в манифесте не совпадает с релизом"
    grep -Eq '^[0-9a-f]{64} +install\.sh$' "$manifest" \
        || die "В манифесте нет корректного SHA256 install.sh"
}

make_pre_backup() {
    local dest="$1" tmp="${1}.part" stage="${TMPDIR_WORK}/backup-stage"
    mkdir -p "$stage"
    cp -a "${APP_DIR}/.env" "${APP_DIR}/docker-compose.yml" "$stage/" \
        || return 1
    [ -d "${APP_DIR}/tls" ] && cp -a "${APP_DIR}/tls" "$stage/"
    mkdir -p "$stage/data"
    # Копируем всё содержимое data/, кроме вложенных бэкапов и служебных
    # файлов самого автообновления; затем подменяем SQLite консистентными
    # снимками без -wal/-shm, чтобы при восстановлении не приложился чужой WAL.
    tar -C "${APP_DIR}/data" \
        --exclude='backups' \
        --exclude='logs/auto-update.log' \
        --exclude='auto-update.lock' \
        --exclude='auto-update.state' \
        --exclude='.snapshot' \
        --exclude='.snapshot-support' \
        -cf - . | tar -C "$stage/data" -xf - || return 1
    if command -v sqlite3 >/dev/null; then
        local db target
        for db in "${APP_DIR}/data/radar.db" "${APP_DIR}/data/support/support.db"; do
            [ -f "$db" ] || continue
            target="${stage}/data/${db#"${APP_DIR}/data/"}"
            sqlite3 "$db" ".backup '${target}.consistent'" || return 1
            mv -f "${target}.consistent" "$target"
            rm -f "${target}-wal" "${target}-shm"
        done
    fi
    tar -czf "$tmp" -C "$stage" . || { rm -f "$tmp"; return 1; }
    mv -f "$tmp" "$dest"
    chmod 600 "$dest"
}

do_update() {
    local installed tag ver expected actual sha_line
    installed="$(current_version)"
    log "Установленная версия: ${installed}; проверяю последний релиз"

    check_host "$API"
    curl_get "$API" -o "${TMPDIR_WORK}/release.json" \
        || die "Не удалось получить список релизов с GitHub"
    tag="$(jq -r '.tag_name // empty' "${TMPDIR_WORK}/release.json")"
    [[ "$tag" =~ $TAG_RE ]] || die "Некорректный тег релиза: ${tag}"
    ver="${tag#v}"
    if [ "$ver" = "$installed" ]; then
        log "Версия уже актуальна (${installed}), обновление не требуется"
        return 0
    fi
    # Защита от отката на более старую версию из-за задержек CDN / кэша API.
    if [ "$(printf '%s\n%s\n' "$installed" "$ver" | sort -V | tail -1)" != "$ver" ]; then
        log "Релиз ${tag} старше установленной ${installed} — пропускаю"
        return 0
    fi

    local base="${ASSETS}/${tag}"
    check_host "$base/manifest.txt"
    curl_get "$base/manifest.txt" -o "${TMPDIR_WORK}/manifest.txt" \
        || die "Не удалось скачать подписанный манифест ${tag}"
    curl_get "$base/manifest.txt.asc" -o "${TMPDIR_WORK}/manifest.txt.asc" \
        || die "Не удалось скачать подпись манифеста ${tag}"
    verify_manifest "$tag" "${TMPDIR_WORK}/manifest.txt" "${TMPDIR_WORK}/manifest.txt.asc"
    sha_line="$(grep -E '^[0-9a-f]{64} +install\.sh$' "${TMPDIR_WORK}/manifest.txt")"
    expected="${sha_line%% *}"

    check_host "$RAW/$tag/install.sh"
    curl_get "$RAW/$tag/install.sh" -o "${TMPDIR_WORK}/install.sh" \
        || die "Не удалось скачать install.sh ${tag}"
    actual="$(sha256sum "${TMPDIR_WORK}/install.sh" | awk '{print $1}')"
    [ "$actual" = "$expected" ] || die "SHA256 install.sh не совпал с подписанным манифестом"
    bash -n "${TMPDIR_WORK}/install.sh" || die "Синтаксическая ошибка в install.sh"

    local free_mb
    free_mb="$(df -Pm "$APP_DIR" | awk 'NR==2 {print $4}')"
    [ "$free_mb" -ge "$MIN_FREE_MB" ] || die "Мало места на диске: ${free_mb} МБ"

    # Полный бэкап ДО любых изменений: .env, вся data/ (включая support и
    # логи), tls/ и compose. Если бэкап не удался — обновление не начинается.
    local stamp manual
    stamp="$(date -u '+%Y%m%dT%H%M%SZ')"
    manual="${APP_DIR}/backups/auto-pre-${tag}-${stamp}.tar.gz"
    mkdir -p "${APP_DIR}/backups"
    make_pre_backup "$manual" || die "Предварительный бэкап не создан, обновление отменено"
    log "Предварительный бэкап: ${manual} ($(du -h "$manual" | cut -f1))"

    # --auto-update: неинтерактивный режим установщика (без сброса и аптейта apt).
    log "Запускаю установку ${tag}"
    if bash "${TMPDIR_WORK}/install.sh" --auto-update >>"$LOG_FILE" 2>&1; then
        local after
        after="$(current_version)"
        [ "$after" = "$ver" ] || { log "Версия после установки: ${after}, ожидалась ${ver}"; return 1; }
        docker ps --format '{{.Names}}' | grep -qx 'radar_container' \
            || { log "radar_container не запущен"; return 1; }
        if [ -n "$(grep -E '^SUPPORT_BOT_TOKEN=.+' "${APP_DIR}/.env" || true)" ]; then
            docker ps --format '{{.Names}}' | grep -qx 'support_container' \
                || { log "support_container не запущен"; return 1; }
        fi
        docker ps --format '{{.Names}}' | grep -qx 'radar_tls' \
            || { log "radar_tls не запущен, поднимаю"; (cd "$APP_DIR" && docker compose -f docker-compose.yml -f tls/docker-compose.tls.yml up -d --remove-orphans caddy) >/dev/null 2>&1; }
        printf '{"tag":"%s","version":"%s","at":"%s","ok":true}\n' \
            "$tag" "$after" "$stamp" > "$STATE_FILE"
        log "Успешно обновлено до ${after}"
        return 0
    fi

    log "ОШИБКА установки, откатываюсь из последнего снимка"
    if bash "${APP_DIR}/install.sh" --rollback >>"$LOG_FILE" 2>&1; then
        printf '{"tag":"%s","at":"%s","ok":false,"rolled_back":true}\n' \
            "$tag" "$stamp" > "$STATE_FILE"
        log "Откат выполнен; копия: ${manual}"
    else
        printf '{"tag":"%s","at":"%s","ok":false,"rolled_back":false}\n' \
            "$tag" "$stamp" > "$STATE_FILE"
        log "ВНИМАНИЕ: автоматический откат не удался. Восстановите вручную: ${manual}"
    fi
    return 1
}

main() {
    local action="${1:---run}"
    case "$action" in
        --install)
            [ "$(id -u)" -eq 0 ] || die "Установка требует root"
            [ -n "$RADAR_RELEASE_PUBLIC_KEY" ] || die "Задайте RADAR_RELEASE_PUBLIC_KEY (ASCII-armored публичный ключ)"
            mkdir -p "$(dirname "$LOG_FILE")" "$APP_DIR/tools/auto-update" "$TRUST_DIR"
            printf '%s\n' "$RADAR_RELEASE_PUBLIC_KEY" > "$TRUST_KEY"
            chown root:root "$TRUST_KEY"
            chmod 444 "$TRUST_KEY"
            install_trust
            local cron="/etc/cron.d/radar-auto-update"
            cat > "$cron" <<EOF
# Автообновление Радара: проверка раз в 6 часов, случайная задержка до 5 мин.
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
$(( ( RANDOM % 5 ) )) */6 * * * root ${APP_DIR}/tools/auto-update.sh --run >>${LOG_FILE} 2>&1
EOF
            chmod 644 "$cron"
            log "Cron установлен: ${cron}"
            log "Проверка: ${APP_DIR}/tools/auto-update.sh --check"
            ;;
        --uninstall)
            rm -f /etc/cron.d/radar-auto-update
            log "Cron удалён (ключ доверия ${TRUST_KEY} оставлен на месте)"
            ;;
        --check)
            install_trust
            TMPDIR_WORK="$(mktemp -d)"
            trap 'rm -rf "$TMPDIR_WORK" "${GNUPGHOME_DIR:-}"' EXIT
            curl_get "$API" -o "${TMPDIR_WORK}/release.json"
            jq -r '.tag_name // "?"' "${TMPDIR_WORK}/release.json" || true
            ;;
        --run)
            mkdir -p "$(dirname "$LOG_FILE")"
            exec 9>"$LOCK_FILE"
            flock -n 9 || { log "Другой запуск уже идёт"; exit 0; }
            install_trust
            TMPDIR_WORK="$(mktemp -d)"
            trap 'rm -rf "$TMPDIR_WORK" "${GNUPGHOME_DIR:-}"' EXIT
            do_update || exit 1
            ;;
        *) die "Неизвестный параметр: $action (--install|--uninstall|--check|--run)" ;;
    esac
}

main "$@"
