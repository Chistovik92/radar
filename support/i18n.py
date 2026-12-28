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
    "no_tickets": {"ru": "Тикетов пока нет.", "en": "No tickets yet."},
    "create_hint": {
        "ru": "Создайте обращение командой /support, затем напишите сообщение.",
        "en": "Create a ticket with /support, then send your message.",
    },
    "faq_hint": {
        "ru": "Если не помогло, создайте тикет.",
        "en": "If this did not help, create a ticket.",
    },
    "faq_button": {"ru": "Создать тикет", "en": "Create ticket"},
    "rate_thanks": {"ru": "Спасибо за оценку!", "en": "Thanks for your rating!"},
    "rate_denied": {
        "ru": "Оценить может автор закрытого тикета",
        "en": "Only the author of a closed ticket can rate it",
    },
    "bad_rating": {"ru": "Некорректная оценка", "en": "Invalid rating"},
    "queue_empty": {"ru": "Очередь пуста.", "en": "The queue is empty."},
    "reply_format": {"ru": "Формат: /reply #2026-1 ответ", "en": "Format: /reply #2026-1 your reply"},
    "reply_not_found": {
        "ru": "Тикет не найден или закрыт.",
        "en": "Ticket not found or closed.",
    },
    "reply_added": {
        "ru": "Ответ добавлен в {number}.",
        "en": "Reply added to {number}.",
    },
    "priority_format": {
        "ru": "Формат: /priority #2026-1 low|normal|high",
        "en": "Format: /priority #2026-1 low|normal|high",
    },
    "priority_changed": {
        "ru": "Приоритет {number}: {priority}.",
        "en": "Priority of {number}: {priority}.",
    },
    "export_failed": {
        "ru": "Не удалось сформировать экспорт.",
        "en": "Could not generate the export.",
    },
    "block_format": {"ru": "Формат: /block TELEGRAM_ID", "en": "Format: /block TELEGRAM_ID"},
    "unblock_format": {"ru": "Формат: /unblock TELEGRAM_ID", "en": "Format: /unblock TELEGRAM_ID"},
    "blocked_done": {"ru": "Пользователь заблокирован.", "en": "User blocked."},
    "blocked_fail": {
        "ru": "Нельзя заблокировать этого пользователя.",
        "en": "This user cannot be blocked.",
    },
    "unblocked_done": {"ru": "Пользователь разблокирован.", "en": "User unblocked."},
    "unblocked_fail": {"ru": "Пользователь не найден.", "en": "User not found."},
    "sla_overdue": {
        "ru": "⚠️ SLA {number} просрочен; приоритет high.",
        "en": "⚠️ SLA for {number} breached; priority set to high.",
    },
    "topic_created": {
        "ru": "Обращение {number} создано.",
        "en": "Ticket {number} created.",
    },
    "topic_closed": {
        "ru": "Обращение {number} закрыто.",
        "en": "Ticket {number} closed.",
    },
    "topic_rejected": {
        "ru": "Сообщение отклонено.",
        "en": "Message rejected.",
    },
    "topic_ticket_closed": {"ru": "Тикет закрыт.", "en": "Ticket is closed."},
    "topic_limit": {
        "ru": "Достигнут лимит активных обращений.",
        "en": "You have reached the limit of open tickets.",
    },
    "topic_ticket_closed_ru": {
        "ru": "Тикет уже закрыт. Создайте новый: /support",
        "en": "Ticket is closed. Create a new one: /support",
    },
}


def t(key: str, lang: str = "ru", **values: object) -> str:
    item = TEXTS.get(key, {})
    text = item.get(lang) or item.get("ru") or key
    return text.format(**values) if values else text
