#!/usr/bin/env python3
"""Паритет консоли с ботом и панелью (с 5.9.3.1).

**Зачем.** Требование автора — из терминала сервера должно быть доступно
всё, что умеют бот и панель. Требование без проверки живёт до первой новой
команды: её добавляют в бот, о консоли никто не вспоминает, и через пять
выпусков расхождение снова огромно.

**Что проверяется.** Скрипт находит каждую команду бота (`Command("…")`)
и каждый маршрут панели (`web.get/post("…")`) и сверяет с таблицей ниже.
У каждого пункта в таблице одно из трёх:

* `cli:<команда>` — есть подкоманда консоли; её существование проверяется
  по настоящему парсеру;
* `pending:<причина>` — ещё не сделано; список сокращается с выпусками;
* `na:<причина>` — осмысленной формы в терминале нет (диалог с человеком,
  скачивание файла, вход в панель) или это команды установки на хосте.

Падает, если появилась команда или маршрут, которых нет в таблице (значит,
решение «что делать в консоли» не принято), если пункт таблицы указывает
на несуществующую подкоманду или если в таблице остался пункт, которого
в коде уже нет.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

# --------------------------------------------------------------------------
#  Команды бота
# --------------------------------------------------------------------------

BOT: dict[str, str] = {
    "backup": "cli:backup", "chats": "cli:chats", "features": "cli:features",
    "keys": "cli:keys", "logs": "cli:logs", "logtail": "cli:logs",
    "logclear": "cli:logs", "stats": "cli:stats", "shorts": "cli:links",
    "shortclear": "cli:links", "modon": "cli:chats", "modstatus": "cli:chats",
    "checksources": "cli:sources", "id": "cli:users",
    "cleandeleted": "cli:chats",
    "cancel": "na:сброс ввода в диалоге", "help": "na:справка бота",
    "menu": "na:меню бота", "language": "na:выбор языка пользователем",
    "link": "na:привязка аккаунта самим человеком",
    "panel": "na:ссылка на панель для человека",
    "ai": "cli:ai",
    "ai_admin": "cli:ai", "aireset": "cli:ai",
    "bench": "cli:ai", "check": "cli:check",
    "cookies": "cli:cookies", "digest": "na:меню подборок человека: выбор тем и времени — его решение",
    "digestprice": "cli:keys", "history": "cli:history",
    "media": "na:загрузка видео по ссылке человека; расход музыки — music usage", "metrics": "cli:metrics",
    "models": "cli:ai", "music": "cli:music",
    "mymusic": "cli:music", "vpn": "cli:vpn",
    "findmusic": "na:интерактивный поиск и прослушивание музыки в Telegram (также /catalog)",
    "network": "cli:net", "partner": "cli:partners",
    "perf": "cli:perf", "provider": "cli:ai",
    "quota": "cli:ai", "setmodel": "cli:ai",
    "short": "cli:links", "sos": "na:тревога человека о собственной безопасности: послать её за него нельзя",
    "sub": "cli:subs", "subscription": "cli:subs",
    "warn": "cli:chats",
    # Псевдонимы Command("...", "..."), раньше не попадавшие в проверку:
    "ban": "cli:chats", "unban": "cli:chats", "mute": "cli:chats",
    "modoff": "cli:chats", "partners": "cli:partners",
    "catalog": "cli:music", "health": "cli:perf", "lang": "cli:users",
}

# --------------------------------------------------------------------------
#  Маршруты панели
# --------------------------------------------------------------------------

PANEL: dict[str, str] = {
    "/": "cli:stats", "/landing/{asset}": "na:статические JS/CSS лендинга",
    "/users": "cli:users", "/users/time": "cli:users",
    "/sources": "cli:sources", "/sources/add": "cli:sources",
    "/sources/remove": "cli:sources", "/keys": "cli:keys", "/keys/set": "cli:keys",
    "/features": "cli:features", "/features/toggle": "cli:features",
    "/files": "cli:files", "/links": "cli:links", "/links/remove": "cli:links",
    "/links/clear": "cli:links", "/audit": "cli:audit", "/backup": "cli:backup",
    "/backup/create": "cli:backup", "/maintenance": "cli:db",
    "/rustdesk": "cli:rustdesk", "/rustdesk/action": "cli:rustdesk",
    "/chats": "cli:chats", "/chats/toggle": "cli:chats", "/vpn": "cli:vpn",
    "/settings": "cli:keys", "/vpn/panels/check": "cli:vpn",
    "/site": "na:структурированный редактор текстов сайта с CSRF и веб-формами",
    "/site/{page}": "na:структурированный редактор текстов сайта с CSRF и веб-формами",
    "/backup/download": "na:скачивание файла; копия лежит в data/backups",
    "/update": "na:на хосте: radarctl.sh update",
    "/update/start": "na:на хосте: radarctl.sh update",
    "/wipe": "na:на хосте: radarctl.sh wipe", "/wipe/start": "na:на хосте: radarctl.sh wipe",
    "/login": "na:вход в панель", "/auth": "na:вход в панель",
    "/login/code": "na:вход в панель", "/logout": "na:вход в панель",
    "/health": "na:проверка контейнера", "/s/{code}": "na:публичная короткая ссылка",
    "/d/{token}": "na:публичная раздача файла", "/d/{token}/{name}": "na:публичная раздача файла",
    "/agents": "cli:ai", "/agents/save": "cli:ai",
    "/agents/model": "cli:ai", "/agents/remove": "cli:ai",
    "/agents/config": "na:правка уже введённых настроек агентов в разделе «Агенты»",
    "/agents/aistar/activate": "na:активация подписки AI Star в разделе «Агенты»",
    "/agents/aistar/key": "na:сохранение ключа AI Star в разделе «Агенты»",
    "/agents/aistar/check": "na:проверка соединения с AI Star в разделе «Агенты»",
    "/agents/aistar/models": "na:обновление списка агентов AI Star в разделе «Агенты»",
    "/agents/aistar/select": "na:выбор агента AI Star в разделе «Агенты»",
    "/files/remove": "cli:files",
    "/events": "cli:events", "/media": "cli:music",
    "/chats/invite": "cli:chats", "/chats/announce": "cli:chats",
    "/chats/send": "cli:chats", "/chats/drop": "cli:chats",
    "/settings/restart": "cli:restart",
    "/vpn/app-revoke": "cli:vpn", "/vpn/sales-mode": "cli:vpn",
    "/vpn/panels": "cli:vpn", "/vpn/panels/save": "cli:vpn",
    "/vpn/panels/remove": "cli:vpn", "/vpn/access": "cli:vpn",
    "/vpn/access/act": "cli:vpn", "/subscriptions": "cli:subs",
    "/subscriptions/act": "cli:subs", "/cloud": "cli:cloud",
    "/cloud/add": "cli:cloud", "/cloud/forget": "cli:cloud",
    "/partners": "cli:partners", "/partners/save": "cli:partners",
    "/partners/remove": "cli:partners", "/partners/export": "cli:partners",
    "/dashboard": "na:публичная страница дашборда",
    "/privacy": "na:публичная страница политики конфиденциальности",
    "/terms": "na:публичная страница условий использования",
    "/support": "na:публичная страница поддержки",
    "/pricing": "na:публичная страница цен",
    "/downloads": "na:публичная страница загрузок",
    "/projects": "na:публичная страница проектов",
    "/profile": "na:личный кабинет человека (свои локации, подписка)",
    "/profile/loc/add": "na:личный кабинет — добавление локации",
    "/profile/loc/remove": "na:личный кабинет — удаление локации",
    "/profile/suggest": "na:личный кабинет — предложение источника",
    "/profile/trial": "na:личный кабинет — пробный период подписки",
    "/support-tickets": "na:ответы на тикеты бота поддержки (модератор и выше)",
    "/support-tickets/{ticket_id}": "na:тикет поддержки — переписка и действия",
    "/support-tickets/{ticket_id}/reply": "na:тикет поддержки — ответ оператора",
    "/support-tickets/{ticket_id}/close": "na:тикет поддержки — закрытие",
    "/support-tickets/{ticket_id}/priority": "na:тикет поддержки — приоритет",
    # Маршруты Mini App (radar/web/appapi.py): паритет проверяет весь radar/web/*.py.
    "/api/v1/app/ping": "na:внутренний вызов Telegram Mini App",
    "/api/v1/app/me": "na:личные данные в Telegram Mini App",
    "/api/v1/app/link": "na:привязка аккаунта в Telegram Mini App",
    "/api/v1/app/subscriptions": "na:подписки в Telegram Mini App",
}


def found_bot() -> set[str]:
    names: set[str] = set()
    paths = list((ROOT / "radar").rglob("*.py")) + [ROOT / "main.py"]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        # Command("catalog", "музыка") — псевдонимы тоже команды бота;
        # раньше бралось только первое имя, и 8 алиасов не проверялись.
        for group in re.findall(r'Command\(([^)]*)\)', text):
            names.update(re.findall(r'"([a-z_0-9]+)"', group))
    return names


def found_panel() -> set[str]:
    paths = list((ROOT / "radar" / "web").rglob("*.py"))
    names: set[str] = set()
    for path in paths:
        text = path.read_text(encoding="utf-8")
        names.update(re.findall(r'web\.(?:get|post)\("(/[^"]*)"', text))
    return names


def cli_commands() -> set[str]:
    import stubcheck

    stubcheck.install()
    from radar import cli

    parser = cli.build_parser()
    for action in parser._actions:  # noqa: SLF001 — публичного способа нет
        if getattr(action, "choices", None) and action.dest == "command":
            return set(action.choices)
    return set()


def main() -> int:
    problems: list[str] = []
    commands = cli_commands()
    stats = {"cli": 0, "pending": 0, "na": 0}

    for title, table, present in (("команда бота", BOT, found_bot()),
                                  ("маршрут панели", PANEL, found_panel())):
        for item in sorted(present - set(table)):
            problems.append(f"{title} «{item}» не внесена в таблицу паритета")
        for item in sorted(set(table) - present):
            problems.append(f"в таблице {title} «{item}», которой в коде нет")
        for item, value in table.items():
            kind, _, rest = value.partition(":")
            if kind not in stats:
                problems.append(f"{title} «{item}»: неизвестный вид «{value}»")
                continue
            stats[kind] += 1
            if kind == "cli" and rest not in commands:
                problems.append(f"{title} «{item}» указывает на несуществующую "
                                f"подкоманду «{rest}»")
            if kind in ("pending", "na") and not rest.strip():
                problems.append(f"{title} «{item}»: не указана причина")

    if problems:
        print("Паритет консоли нарушен:")
        for line in problems:
            print("  ✗", line)
        return 1
    total = sum(stats.values())
    print(f"Паритет консоли: сделано {stats['cli']}, осталось {stats['pending']}, "
          f"вне консоли {stats['na']} (всего {total}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
