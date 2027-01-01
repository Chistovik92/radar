"""Роли и права доступа.

Иерархия: superadmin (3) > admin (2) > moderator (1) > user (0).

* Суперадминистратор может всё, включая назначение администраторов.
* Администратор назначает модераторов и обычных пользователей, удаляет
  пользователей уровнем ниже себя.
* Модератор редактирует локации и настройки оповещений пользователей,
  модерирует источники, пользуется ИИ-ассистентом, но никого не назначает
  и не удаляет.
* Пользователь управляет только собой.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

USER = "user"
MODERATOR = "moderator"
ADMIN = "admin"
SUPERADMIN = "superadmin"

ORDER = (USER, MODERATOR, ADMIN, SUPERADMIN)
LEVEL = {role: index for index, role in enumerate(ORDER)}

TITLES = {
    USER: "👤 Пользователь",
    MODERATOR: "🛡 Модератор",
    ADMIN: "👑 Администратор",
    SUPERADMIN: "⭐️ Суперадминистратор",
}

def level(role: str | None) -> int:
    return LEVEL.get(role or USER, 0)


def title(role: str | None, lang: str = "ru") -> str:
    """Название роли. Русское остаётся запасным вариантом, как везде."""
    from . import i18n

    key = role or USER
    russian = TITLES.get(key, TITLES[USER])
    return i18n.t(f"role.{key if key in TITLES else USER}", lang, russian)


def at_least(role: str | None, minimum: str) -> bool:
    return level(role) >= level(minimum)


def is_moderator(role: str | None) -> bool:
    return at_least(role, MODERATOR)


def is_admin(role: str | None) -> bool:
    return at_least(role, ADMIN)


def is_superadmin(role: str | None) -> bool:
    return role == SUPERADMIN


def assignable_roles(actor_role: str | None) -> list[str]:
    """Какие роли актор вправе выдавать."""
    if is_superadmin(actor_role):
        return [USER, MODERATOR, ADMIN]
    if is_admin(actor_role):
        return [USER, MODERATOR]
    return []


def can_assign(actor_role: str | None, target_role: str | None, new_role: str) -> bool:
    """Может ли актор сменить роль target_role на new_role."""
    if new_role not in assignable_roles(actor_role):
        return False
    if target_role == SUPERADMIN:
        return False
    if is_superadmin(actor_role):
        return True
    # админ не трогает равных и старших
    return level(target_role) < level(actor_role)


def can_delete_user(actor_role: str | None, target_role: str | None) -> bool:
    """Удаление пользователей — от администратора и выше."""
    if not is_admin(actor_role):
        return False
    if target_role == SUPERADMIN:
        return False
    if is_superadmin(actor_role):
        return True
    return level(target_role) < level(actor_role)


def can_edit_user(actor_role: str | None, target_role: str | None) -> bool:
    """Правка локаций и настроек оповещений — от модератора и выше."""
    if not is_moderator(actor_role):
        return False
    if target_role == SUPERADMIN:
        return is_superadmin(actor_role)
    if is_superadmin(actor_role):
        return True
    return level(target_role) < level(actor_role)


def can_moderate_sources(actor_role: str | None) -> bool:
    """Читать список, очередь предложений и запускать проверку — модератор.

    Сама правка списка (добавление, удаление, вычитка) с 6.1.13 —
    за суперадминистратором: пресеты крупных городов заливаются кодом,
    и менять их должен один человек. Отдельная функция ниже используется
    обработчиками правки, чтобы панель и бот не разъехались.
    """
    return is_moderator(actor_role)


def can_edit_sources(actor_role: str | None) -> bool:
    """Добавлять и удалять источники вправе только суперадминистратор."""
    return is_superadmin(actor_role)


def can_use_assistant(actor_role: str | None) -> bool:
    """Доступен ли ИИ-ассистент.

    Проверяется и роль, и флаг: раньше флаг «ИИ-ассистент» значился
    в списке возможностей и ничего не выключал — доступ определялся
    только ролью. Тумблер, который врёт, хуже отсутствующего.
    """
    from . import features

    if not features.enabled("ai_assistant"):
        return False
    return is_moderator(actor_role)
