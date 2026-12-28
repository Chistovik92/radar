"""Небольшой ru/en словарь; русский — язык по умолчанию."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

TEXTS = {
    "start": {
        "ru": "Здравствуйте! /support — создать обращение, /tickets — мои обращения.",
        "en": "Hello! Use /support to create a ticket and /tickets to list yours.",
    },
    "created": {
        "ru": "Обращение {number} создано. Опишите вопрос — ответим в этом диалоге.",
        "en": "Ticket {number} created. Describe your question in this dialogue.",
    },
    "not_found": {"ru": "Тикет не найден.", "en": "Ticket not found."},
    "closed": {"ru": "Обращение {number} закрыто. Оцените ответ:", "en": "Ticket {number} closed. Rate the answer:"},
    "denied": {"ru": "Недостаточно прав.", "en": "Permission denied."},
    "blocked": {
        "ru": "Ваш доступ к поддержке заблокирован.",
        "en": "Your support access is blocked.",
    },
    "limit": {
        "ru": "У вас уже {limit} активных обращений. Закройте одно перед новым.",
        "en": "You already have {limit} open tickets. Close one before creating a new one.",
    },
    "spam": {
        "ru": "Слишком много сообщений подряд. Подождите немного.",
        "en": "Too many messages in a row. Please wait a moment.",
    },
    "error": {"ru": "Не удалось выполнить действие. Попробуйте позже.", "en": "The action failed. Please try later."},
}


def t(key: str, lang: str = "ru", **values: object) -> str:
    item = TEXTS.get(key, {})
    text = item.get(lang) or item.get("ru") or key
    return text.format(**values) if values else text
