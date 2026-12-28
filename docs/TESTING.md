# Проверки проекта «Радар»

Все проверки делятся на три уровня: статические линтеры, офлайн-тесты на заглушках
и проверки с настоящими зависимостями (локальные эмуляторы HTTP/PostgreSQL).
Ни один из уровней не требует секретов, токенов или доступа в интернет.

## Быстрый старт

Из корня репозитория:

```bash
python3 tools/run_checks.py
```

Скрипт последовательно выполняет одиннадцать линтеров, `bash -n install.sh` и `unittest discover`,
печатает статус каждой проверки и сводку, а при любом провале возвращает код 1.
Остальные проверки при этом всё равно выполняются — сразу видно все поломки.
На Windows для `bash -n` ищется `bash` в PATH и Git Bash в стандартных путях;
если bash не найден, шаг помечается `SKIP` с предупреждением.

Отдельные проверки:

```bash
python3 -m unittest discover -s tests -v
python3 -m unittest tests.test_checks_ci -q
python3 tools/stubcheck.py
python3 tools/stamp_headers.py --check
```

На Windows используйте `python` вместо `python3`.

## Что покрывают линтеры

| Проверка | Что ловит |
| --- | --- |
| `tools/lint_names.py` | Импорт несуществующих имён внутри `radar`, обращение к отсутствующим атрибутам модулей, повторные определения функций/классов, затенение подмодулей в `__init__.py` |
| `tools/lint_undefined.py` | Обращения к неопределённым именам (`NameError` в рантайме) и синтаксические ошибки во всех `.py` |
| `tools/lint_pyversion.py` | Синтаксис и f-строки, несовместимые с версией Python из `Dockerfile` (PEP 701 до 3.12) |
| `tools/lint_release.py` | Рассинхрон номера версии: `radar/__init__.py`, `RELEASES`, `docs/STATUS.md`, `README.md`, `README.en.md`, `CLAUDE.md`, остатки `RELEASES` в `main.py` |
| `tools/lint_manifest.py` | Модули `radar/`, забытые в `MANIFEST` сборщика `tools/build_installer.py` (на сервере файла не будет) |
| `tools/lint_installer.py` | `grep -c` вместе с `|| echo` (две строки вместо числа) и неполный/дублированный словарь `ru`/`en` в `tools/install.template.sh` |
| `tools/lint_shellorder.py` | Вызов функции в `install.sh` до её определения |
| `tools/lint_cli_parity.py` | Команды бота и маршруты панели, не отражённые в таблице паритета консоли; ссылки на несуществующие подкоманды `cli` |
| `tools/lint_lore.py` | Четыре зоны канона (лендинг, CMS, личный кабинет, админ-роли), запрещённые внешние ресурсы и `dangerouslySetInnerHTML`, версия бандла |
| `tools/stamp_headers.py --check` | Подпись автора (4 строки) во всех `.py` и `.sh`, кроме генерируемого `install.sh` |
| `bash -n install.sh tools/install.template.sh` | Синтаксис оболочки у установщика и шаблона |

Дополнительно в CI вызываются `tools/lint_docker.py` (COPY против `.dockerignore`,
обязательные переменные в compose), `tools/stubcheck.py` (импорт всех модулей с
заглушками) и сборка установщика с проверкой, что `install.sh` не устарел.

`tools/stubcheck.py` подменяет `aiogram`, `aiohttp`, `google-genai`,
`aiofiles` и другие внешние пакеты универсальной заглушкой.
Большинство файлов `tests/test_*.py` вызывают `stubcheck.install()` на этапе
импорта, поэтому тесты и `lint_cli_parity.py` работают на голом Python без
установки `requirements.txt`. Каждый файл тестов запускается в CI и отдельно:
в общем прогоне заглушки одного теста могут повлиять на соседний.

## Что НЕ проверяется офлайн

Следующее требует живых сервисов, сети или реальной машины и выполняется
вручную либо отдельными шагами CI:

- **Живой Telegram** — отправка/получение сообщений, Bot API, Webhook, Mini App.
- **Gemini / AI-провайдеры** — настоящие запросы к API и ответы модели.
- **PostgreSQL в бою** — в CI поднимается `postgres:16-alpine` только для
  `tools/db_transfer_check.py`; офлайн-тесты базы не видят вообще.
- **Установка с нуля** — запуск `install.sh` на чистом сервере, apt/docker,
  права, systemd, обновление существующей установки.
- **E2E поддержки** — реальные диалоги тикетов, уведомления операторам,
  интеграция с внешними панелями VPN на живых аккаунтах.

Локальные эмуляторы в CI (`tools/vpn_http_check.py`, `tools/app_http_check.py`,
`tools/discord_http_check.py`, `tools/vk_http_check.py`) проверяют настоящий
HTTP/WebSocket-транспорт на `127.0.0.1`, но не подключаются к внешним сервисам.

Связь CI и локального скрипта контролирует `tests/test_checks_ci.py`: он
проверяет, что `.github/workflows/ci.yml` вызывает все обязательные линтеры,
а `tools/run_checks.py` содержит их полный список.
