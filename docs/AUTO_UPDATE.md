# Автоматическое обновление «Радара» на сервере

Скрипт `tools/auto-update.sh` проверяет GitHub Releases раз в 6 часов и при
выходе новой версии обновляет установку в `/root/radar_bot` без участия человека.

## Модель доверия (Fail Closed)

Автообновление исполняет shell-скрипт от имени root, поэтому доверие построено
на отдельном GPG-ключе подписи релизов:

- **Приватный ключ** хранится только в GitHub Secrets
  (`RADAR_RELEASE_GPG_KEY`, `RADAR_RELEASE_GPG_ID`), в репозиторий и на сервер
  не попадает.
- **Публичный ключ** администратор устанавливает на сервер **вне** каталога
  Радара: `/etc/radar-release-key/radar-release.asc` (`root:root`, `0444`).
- При каждом выпуске workflow `.github/workflows/release.yml` публикует в ассеты
  релиза `manifest.txt` (проект, репозиторий, тег, commit, SHA256 `install.sh`)
  и `manifest.txt.asc` (GPG-подпись). Для каждого запуска создаётся чистый
  временный GPG keyring: подмена файлов внутри `/root/radar_bot` не добавит
  чужой ключ доверия.
- Сервер проверяет подпись манифеста, привязку к `Chistovik92/radar` и тегу,
  затем сверяет SHA256 скачанного `install.sh` с подписанным манифестом.
  Нет ключа, подписи или совпадения хеша — обновление **не запускается**.
- Скачивание ограничено HTTPS и списком хостов GitHub; редирект на другой хост
  отклоняется. Тег проверяется до подстановки в URL; откат на более старую
  версию по кэшу API не выполняется.

## Установка на сервере

```bash
# 1. Скопировать tools/auto-update.sh в /root/radar_bot/tools/auto-update.sh
# 2. Передать публичный ключ (строку RADAR_RELEASE_PUBLIC_KEY) и установить:
RADAR_RELEASE_PUBLIC_KEY="$(cat /path/to/radar-release.asc)" \
  bash /root/radar_bot/tools/auto-update.sh --install
```

Команда создаст `/etc/radar-release-key/radar-release.asc` (0444) и cron
`/etc/cron.d/radar-auto-update` (проверка каждые 6 часов со случайной
задержкой до 5 минут). Лог: `/root/radar_bot/data/logs/auto-update.log`.

Проверка вручную:

```bash
bash /root/radar_bot/tools/auto-update.sh --check   # что доступно
bash /root/radar_bot/tools/auto-update.sh --run     # применить сейчас
bash /root/radar_bot/tools/auto-update.sh --uninstall  # убрать cron
```

## Отказоустойчивость

- `flock` не даёт двум запускам пересечься; `curl` имеет таймауты.
- Проверка свободного места (`RADAR_UPDATE_MIN_FREE_MB`, по умолчанию 512 МБ).
- **Перед установкой обязательно снимается полный бэкап** `.env`, `data/`,
  `tls/`, `docker-compose.yml` в `backups/auto-pre-<tag>-<время>.tar.gz`
  (права 0600). SQLite снимается консистентным `.backup` без `-wal/-shm`.
  Если бэкап не создался — обновление отменяется. Сам установщик
  дополнительно снимает `make_snapshot` и `make_backup`.
- Вручную бэкап снимается той же функцией до запуска автообновления:
  `backups/pre-autoupdate-<версия>-<время>.tar.gz`.
- Установка идёт с `--auto-update`: без вопросов, без `apt upgrade`, без
  смены базы и без `--reset`/`--wipe`/`--recreate-env`.
- После установки проверяются версия и запущенные контейнеры
  (`radar_container`, при наличии токена `support_container`, `radar_tls`).
  При сбое вызывается `install.sh --rollback`.

## Что нужно для первого работающего релиза v6.0.5

1. Слить `Version_MUSIC` в `main` (только из `main` выпускаются теги/релизы).
2. Добавить в Secrets репозитория `RADAR_RELEASE_GPG_KEY` и
   `RADAR_RELEASE_GPG_ID=62B590480B525EEDEC52BD021CEF719F35B3D0B1`.
3. Дождаться зелёного CI и релиза `v6.0.5` с ассетами `manifest.txt`,
   `manifest.txt.asc`, `install.sh.sha256`.
4. Установить публичный ключ и cron на сервере, затем выполнить `--run`.
