"""Тикеты бота поддержки в веб-панели (6.0.2, общий слой с 6.1.7).

Отдел Щ.И.Т. («ДЕЛА / ТИКЕТЫ ОПЕРАТИВНИКА»): разбор обращений и протокол
Г.И.Д.Р.А. по проверке подозрительных сигналов. Уровень допуска 2–3,
«ОПЕРАТИВНИК Щ.И.Т.».

Панель читает и пишет ``support.db`` напрямую через ``radar.support_store``:
в основном образе Docker пакет ``support`` отсутствует (он живёт в
``support_image``), поэтому логика доступа к той же базе вынесена в общий
модуль. Сопоставление — по Telegram ID (``session.user_key`` ↔
``User.external_id``).

Слой включается, только когда поддержка сконфигурирована: задан
``SUPPORT_DATABASE_URL`` либо существует файл ``data/support/support.db``
(совместимость со старым ``SUPPORT_DB_FILE``). Иначе страница и пункт меню
скрыты.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import logging
from typing import Any

from .. import roles as radar_roles
from .. import support_store as store

log = logging.getLogger("radar.web.support_tickets")


def available() -> bool:
    """Поддержка доступна в панели: слой есть и хотя бы один источник данных."""
    return store.available()


def _external_id(session) -> int:
    try:
        return int(str(session.user_key or "").split(":")[-1])
    except (ValueError, IndexError):
        return 0


def can_moderate(session) -> bool:
    """Модератор и выше — как в боте поддержки (ОПЕРАТИВНИК Щ.И.Т.)."""
    return radar_roles.is_moderator(session.role)


async def sync_role(session) -> None:
    """Подтянуть роль оператора из radar-базы в support-базу.

    Панель судит о правах по роли в основной базе ``radar``, а бот
    поддержки и репозиторий тикетов — по роли в ``support.db``. Без
    синхронизации модератор, назначенный в панели, не увидел бы чужие
    тикеты: ``list_tickets`` вернул бы только его собственные.

    Роли называются одинаково (``user/moderator/admin/superadmin``),
    поэтому сопоставление прямое. Запись в support-базе создаётся, если
    её ещё нет; роль понижается/повышается до роли radar, но суперадмин
    не трогается (его роль в support-базе задаёт ``SUPPORT_ADMIN_ID``).
    """
    external_id = _external_id(session)
    role = str(session.role or "")
    if external_id <= 0 or role not in ("user", "moderator", "admin", "superadmin"):
        return
    try:
        await store.ensure_schema()
        await store.sync_role(external_id, role)
    except Exception as exc:  # noqa: BLE001 — синхронизация не должна ронять страницу
        log.warning("Не удалось синхронизировать роль %s в support.db: %s",
                    external_id, exc)


async def list_tickets(session) -> list[dict[str, Any]]:
    await store.ensure_schema()
    rows = await store.list_tickets(_external_id(session))
    return [{**row, "number": store.ticket_number(row)} for row in rows]


async def ticket_detail(session, reference: str) -> dict[str, Any] | None:
    await store.ensure_schema()
    return await store.ticket_detail(reference, _external_id(session))


async def reply(session, reference: str, text: str) -> tuple[bool, str]:
    """Системный ответ по обращению. Возвращает (успех, сообщение).

    Роль в support.db может отставать от radar-базы (например, модератор
    назначен после того, как открыл страницу, или запись была пересоздана).
    Синхронизация перед записью убирает ложный «недостаточно прав».
    """
    # Роль в support.db может отставать от radar-базы (например, модератор
    # назначен после того, как открыл страницу, или запись была пересоздана).
    # Синхронизация перед записью убирает ложный «недостаточно прав».
    await sync_role(session)
    await store.ensure_schema()
    body = " ".join((text or "").split())
    if not body:
        return False, "Текст ответа пуст."
    try:
        result = await store.add_reply(reference, _external_id(session), body)
    except PermissionError as exc:
        return False, str(exc)
    except RuntimeError as exc:
        return False, f"Тикет уже закрыт ({exc})."
    if result is None:
        return False, "Тикет не найден или недостаточно прав."
    return True, "Системный ответ отправлен."


async def close_ticket(session, reference: str) -> tuple[bool, str]:
    await sync_role(session)
    await store.ensure_schema()
    ticket = await store.close_ticket(reference, _external_id(session))
    if ticket is None:
        return False, "Тикет не найден или недостаточно прав."
    return True, "Тикет закрыт."


async def set_priority(session, reference: str, priority: str) -> tuple[bool, str]:
    await sync_role(session)
    await store.ensure_schema()
    ticket = await store.set_priority(reference, _external_id(session), priority)
    if ticket is None:
        return False, "Не удалось изменить приоритет (доступ или значение)."
    return True, f"Приоритет: {ticket['priority']}."
