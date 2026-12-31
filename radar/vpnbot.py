"""Переключение продажи VPN: встроенные тарифы или внешний бот (с 6.0.7).

Продажа подписок вынесена в отдельного бота: он выдаёт доступ автоматически.
Поэтому весь собранный механизм `radar/vpnsales.py` заморожен — в боте и
панели по умолчанию показывается ссылка на внешний бот, адрес которого
вводит только суперадминистратор.

Правила доступа (проверяются не только в интерфейсе):

* режим и адрес внешнего бота хранятся в `.env` (`VPN_SALES_BOT` и
  `VPN_SALES_MODE` — обычные значения `radar/secrets.py`, доступные только
  суперадминистратору в панели и в консоли);
* по умолчанию режим `external`, при этом встроенная продажа не запускается
  даже если старый флаг `vpn_sales` когда-то был включён;
* переключить режим на `builtin` может только суперадминистратор:
  `set_mode` и `toggle` проверяют роль. Администратор и модератор не могут
  ни переключить режим, ни поменять адрес бота;
* ссылка на внешний бот — обычная `https://t.me/<username>` (или полный
  `http(s)://…`). Проверяется до записи, чтобы в кнопку не попала
  бессмыслица или javascript:.

Заморозка сделана на уровне `radar/vpnsales.py::_require_builtin()`: пока
выбран внешний бот, все операции заказа возвращают отказ. Остальной код
продажи (тарифы, заказы, подтверждение) сохранён без изменений и
включается только явным переключением суперадминистратора.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import re
from urllib.parse import urlparse

from . import roles, secrets

MODE_KEY = "VPN_SALES_MODE"
BOT_KEY = "VPN_SALES_BOT"

EXTERNAL = "external"
BUILTIN = "builtin"
MODES = (EXTERNAL, BUILTIN)
MODE_LABELS = {
    EXTERNAL: "Внешний бот",
    BUILTIN: "Встроенная продажа",
}

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")
_HTML_RE = re.compile(r"[<>]")


def bot_url() -> str:
    """Адрес внешнего бота из `.env` или пустая строка.

    Нормализация при чтении защищает от старых записей вида `@username`:
    Telegram принимает в inline-кнопке только полный HTTP(S) URL, иначе
    отвечает `Wrong HTTP URL` и кнопка покупки молча не показывается.
    """
    return normalize_url(str(secrets.get(BOT_KEY) or "").strip())


def mode() -> str:
    """Действующий режим: по умолчанию внешний бот."""
    raw = str(secrets.get(MODE_KEY) or "").strip().lower()
    if raw == BUILTIN:
        return BUILTIN
    return EXTERNAL


def is_external() -> bool:
    return mode() == EXTERNAL


def is_builtin() -> bool:
    return mode() == BUILTIN


def check_url(value: str) -> str:
    """Проверка адреса бота: причина отказа или пустая строка.

    Пустое значение допустимо — оно означает «адрес ещё не задан».
    """
    text = (value or "").strip()
    if not text:
        return ""
    if _HTML_RE.search(text):
        return "Укажите ссылку на бота вида https://t.me/username."
    if text.startswith("@"):
        if not _USERNAME_RE.match(text[1:]):
            return "Неверное имя бота: 3–32 латинские буквы, цифры или «_»."
        return ""
    if re.match(r"^[A-Za-z0-9_]{3,32}$", text):
        return ""
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "Адрес должен начинаться с https://t.me/username."
    if parsed.username or parsed.password:
        return "Адрес не должен содержать логин и пароль."
    return ""


def normalize_url(value: str) -> str:
    """@username → https://t.me/username; остальное без завершающих пробелов."""
    text = (value or "").strip()
    if text.startswith("@"):
        return "https://t.me/" + text[1:]
    return text


def can_manage(role: str | None) -> bool:
    """Режим и адрес внешнего бота задаёт только суперадминистратор."""
    return roles.is_superadmin(role)


def set_mode(value: str, role: str | None) -> tuple[bool, str]:
    """Сменить режим. Возвращает (успех, сообщение)."""
    if not can_manage(role):
        return False, "Режим продажи VPN меняет только суперадминистратор."
    raw = (value or "").strip().lower()
    if raw not in MODES:
        return False, "Режим: external (внешний бот) или builtin (встроенная продажа)."
    if not secrets.write(MODE_KEY, raw):
        return False, "Записать не удалось — проверьте права на .env"
    return True, f"Режим продажи VPN: {MODE_LABELS[raw]}."


def set_url(value: str, role: str | None) -> tuple[bool, str]:
    """Задать адрес внешнего бота. Возвращает (успех, сообщение)."""
    if not can_manage(role):
        return False, "Адрес бота продажи VPN задаёт только суперадминистратор."
    normalized = normalize_url(value)
    problem = check_url(normalized)
    if problem:
        return False, problem
    if not secrets.write(BOT_KEY, normalized):
        return False, "Записать не удалось — проверьте права на .env"
    return True, ("Адрес бота продажи VPN сохранён." if normalized
                  else "Адрес бота продажи VPN очищен.")


def toggle(role: str | None) -> tuple[bool, str]:
    """Переключить режим с одного на другой."""
    return set_mode(BUILTIN if is_external() else EXTERNAL, role)


def button_text(lang: str = "ru") -> str:
    from . import i18n

    return i18n.t("vpn.external_buy_button", lang,
                  "💳 Купить подписку VPN в боте")


def available() -> bool:
    """Есть ли активный канал продажи (внешняя ссылка или встроенные тарифы)."""
    if is_external():
        return bool(bot_url())
    from . import vpnsales

    return vpnsales.ready()[0]
