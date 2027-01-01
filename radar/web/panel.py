"""Веб-панель администратора: отдельный процесс поверх aiohttp.

Панель запускается своей задачей и падает независимо от бота: исключение
здесь не должно останавливать оповещения. Поэтому весь запуск обёрнут
в защиту, а флаг `web_panel` позволяет выключить её на живой системе.

Терминала сервера в панели нет и не планируется: удалённое выполнение команд
из браузера при утечке сессии отдаёт весь сервер, а не данные бота.
Управление сервером остаётся через SSH.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import copy

import html
import logging
import re
import time
from typing import Any
from urllib.parse import quote

from .. import config, features, roles, secrets as secrets_module, shortener, storage
from . import auth, landing, panel_assets, public_pages, widgets
from .panel_assets import (  # noqa: F401
    LIVE_SCRIPT,
    PAGE_STYLE,
    THEME_SCRIPT,
    THEME_STYLE,
    THEME_TOGGLE,
    panel_headers as _security_headers_base,
)


def _security_headers(**kwargs) -> dict[str, str]:
    """Заголовки ответов панели с учётом WEB_HTTPS (HSTS только за HTTPS)."""
    return _security_headers_base(https=config.WEB_HTTPS, **kwargs)

log = logging.getLogger("radar.web")


# --------------------------------------------------------------------------
#  Разделы панели (перестроены в 4.9.8)
# --------------------------------------------------------------------------
#
# Разделов набралось тринадцать, и они лежали одним рядом: «Ключи» стояли
# рядом с «Копиями», а «Обновление» — рядом с «Журналом». Найти нужное
# получалось только перебором. Теперь их пять, а редкое спрятано на второй
# уровень — в подменю раздела, а не в общий ряд.
#
# Правила прежние: панель повторяет права бота, а не расширяет их. Пункт,
# закрытый ролью, не показывается, и раздел без единого доступного пункта
# не показывается тоже.

def _nav_groups(role: str) -> list[tuple[str, str, str, list[tuple[str, str, str]]]]:
    """Разделы верхнего уровня и их подпункты: (адрес, имя, ключ, подпункты)."""
    moderator = roles.is_moderator(role)
    admin = roles.is_admin(role)
    owner = roles.is_superadmin(role)

    overview = [("/dashboard", "Сводка", "home")]
    if admin:
        overview.append(("/events", "События", "events"))
        overview.append(("/chats", "Чаты", "chats"))
    # Тикеты бота поддержки доступны модераторам и выше, когда слой
    # поддержки сконфигурирован (есть SUPPORT_DATABASE_URL или support.db).
    if moderator:
        from . import support_tickets

        if support_tickets.available():
            overview.append(("/support-tickets", "Поддержка", "support_tickets"))
    if owner:
        overview.append(("/maintenance", "Обслуживание", "maintenance"))
        # Раздел виден всегда, даже когда возможность выключена: спрятанный
        # пункт человек не найдёт, а включать будет нечего — тумблер он тоже
        # не нашёл. Страница сама объясняет, что включить и какой ценой.
        overview.append(("/update", "Обновление", "update"))
        # Тот же принцип, что у «Обновления»: пункт виден всегда, даже
        # при выключенной возможности — страница сама объясняет, что
        # включить (тот же сокет Docker, та же цена).
        overview.append(("/rustdesk", "RustDesk", "rustdesk"))

    media: list[tuple[str, str, str]] = []
    if admin:
        media.append(("/links", "Ссылки", "links"))
    if owner:
        media.append(("/files", "Файлы", "files"))
        media.append(("/media", "Плейлисты", "media"))
        # Пункт виден всегда, как «Обновление» и RustDesk: спрятанный
        # раздел человек не найдёт, а страница сама объясняет, что задать.
        media.append(("/cloud", "Облако", "cloud"))

    agent_items: list[tuple[str, str, str]] = []
    if moderator:
        agent_items.append(("/agents", "Агенты", "agents"))
    if owner:
        agent_items.append(("/keys", "Ключи", "keys"))

    groups: list[tuple[str, str, str, list[tuple[str, str, str]]]] = []
    if moderator:
        groups.append(("/dashboard", "Обзор · СВОДКА Щ.И.Т.", "home", overview))
    groups.append(("/profile", "Кабинет · ДОСЬЕ АГЕНТА", "profile", []))
    if owner:
        # Подписка бота — управление людьми: рядом с их списком (5.9.2.1).
        groups.append(("/users", "Пользователи", "users",
                       [("/users", "Люди", "users"),
                        ("/subscriptions", "Подписка бота", "subscriptions")]))
    elif moderator:
        groups.append(("/users", "Пользователи", "users", []))
    if moderator:
        groups.append(("/sources", "Источники", "sources", []))
    if owner:
        vpn_items = [("/vpn", "Обзор", "vpn"),
                     ("/vpn/panels", "Панели", "vpn_panels"),
                     ("/vpn/access", "Доступы и заказы", "vpn_access")]
        groups.append((vpn_items[0][0], "VPN", "vpn", vpn_items))
    if media:
        groups.append((media[0][0], "Медиа", "media", media))
    if agent_items:
        groups.append((agent_items[0][0], "Агенты", "agents", agent_items))
    if owner:
        from . import landing_content, settingspages

        site_items = [("/site", "Обзор", "site")] + [
            (f"/site/{key}", schema.title, "site_" + key)
            for key, schema in landing_content.PAGES.items()]
        groups.append(("/site", "Сайт", "site", site_items))

        settings_items = [("/settings", "Обзор", "settings")] + [
            (item.path, item.title, "settings_" + item.key) for item in settingspages.SECTIONS]
        groups.append((settings_items[0][0], "Настройки", "settings", settings_items))
    return groups


# Страницы, до которых добираются со страницы «Обслуживание». В общем меню
# их намеренно нет — заходят туда редко, — но человек, попавший на них,
# не должен оказаться в тупике: подсветка раздела остаётся, а над заголовком
# появляется возврат. Пустое меню на такой странице и было тем самым
# «некуда вернуться».
_PARENT_PAGE: dict[str, tuple[str, str, str]] = {
    "backup": ("maintenance", "/maintenance", "Обслуживание"),
    "features": ("maintenance", "/maintenance", "Обслуживание"),
    "audit": ("maintenance", "/maintenance", "Обслуживание"),
    "partners": ("maintenance", "/maintenance", "СОЮЗНИКИ Щ.И.Т."),
    # Удаление живёт там же, где остальное редкое и опасное, а не
    # в общем ряду разделов: в меню верхнего уровня кнопка «стереть
    # сервер» соседствовала бы с «Источниками».
    "wipe": ("maintenance", "/maintenance", "Обслуживание"),
}


def _active_group(groups, active: str):
    """Раздел, которому принадлежит открытая страница."""
    parent = _PARENT_PAGE.get(active)
    wanted = parent[0] if parent else active
    for href, name, key, items in groups:
        if key == wanted or any(item[2] == wanted for item in items):
            return (href, name, key, items)
    return None


def _links_for(role: str) -> list[tuple[str, str, str]]:
    """Плоский список доступных страниц. Используется проверками прав."""
    flat: list[tuple[str, str, str]] = []
    for href, name, key, items in _nav_groups(role):
        if items:
            flat.extend(items)
        else:
            flat.append((href, name, key))
    return flat


def _update_body(session, running: bool, ok: str = "", err: str = "") -> str:
    """Страница обновления системы.

    Показывает не «идёт/не идёт», а сами шаги: установщик пишет журнал
    в data/logs, и человеку важно видеть, на чём он сейчас — иначе
    минуты сборки образа выглядят как зависшая кнопка.
    """
    from .. import updater

    allowed, reason = updater.ready()
    token = auth.csrf_token(session)
    parts: list[str] = [
        _note("ok", ok), _note("bad", err),
        _clearance_banner(
            session.role,
            "ПЕРЕЗАПУСК ХЕЛИКЕРЬЕРА / ПЕРЕХОД В НОВУЮ ВЕТКУ МУЛЬТИВСЕЛЕННОЙ",
            "СОВЕТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА 7 · МУЛЬТИВСЕЛЕННАЯ: ВЕТКА #6.1.14 / "
            "КОНТРОЛЬ ВЕТОК (TVA) · ТЕРМИНАЛ ЗОЛЫ // ПРОЕКТ ИНСАЙТ · КОД_17: ПОДТВЕРЖДЁН",
        ),
    ]

    parts.append(
        '<div class="card">'
        '<p class="muted">◇ ПРОТОКОЛ ОБНОВЛЕНИЯ ХЕЛИКЕРЬЕРА · '
        'ВЕТКА #6.1.14 ПРОВЕРЕНА КОНТРОЛОМ ВЕТОК (TVA). '
        'ПЕРЕХОД В НОВУЮ ВЕТКУ МУЛЬТИВСЕЛЕННОЙ ПОДТВЕРЖДЁН КОДОМ_17. '
        'АКТИВАЦИЯ H.Y.D.R.A. ПРОТОКОЛИРУЕТСЯ ЦЕНТРОМ АУДИТА Г.И.Д.Р.А.</p>'
        f"<p>Установленная версия: <b>{html.escape(config.VERSION)}</b></p>"
        "<p class=\"muted\">Обновление скачивает с GitHub <code>install.sh</code> "
        "последнего выпуска и выполняет его: снимок перед заменой, сборка "
        "образа, перезапуск. Если GitHub недоступен, причина появится "
        "в журнале ниже. "
        "Ответы на вопросы установщику не нужны — он идёт по обычному пути "
        "обновления поверх.</p></div>"
    )

    if not allowed:
        parts.append(f'<div class="card warn">{html.escape(reason)}</div> '
                     '<p class="muted">◇ ПЕРЕЗАПУСК ХЕЛИКЕРЬЕРА ЗАБЛОКИРОВАН: '
                     'КОНТРОЛЬ ВЕТОК (TVA) не подтвердил переход, '
                     'КОД_17: ПОДТВЕРЖДЁН не получен.</p>')
        if not features.enabled("panel_update"):
            parts.append(
                '<div class="card">'
                '<form method="post" action="/features/toggle">'
                f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
                '<input type="hidden" name="key" value="panel_update">'
                '<input type="hidden" name="back" value="/update">'
                '<button type="submit">Включить обновление из панели</button>'
                "</form>"
                "<p class=\"muted\">Чем это оплачено: контейнеру нужен сокет "
                "Docker, а сокет Docker внутри контейнера равносилен правам "
                "root на хосте — доступ к панели станет доступом к серверу. "
                "Выключить можно там же или в разделе «Возможности».</p>"
                "</div>"
            )
        elif "не хватает прав" in reason:
            # Самый частый случай на живом сервере: сокет проброшен, но
            # контейнер не в группе docker. Даём точные две команды —
            # искать их по документации в этот момент незачем.
            parts.append(
                '<div class="card muted">Контейнеру нужно передать номер '
                "группы <code>docker</code> с этой машины. На сервере, "
                "в каталоге установки:"
                "<pre class=\"log\">echo \"DOCKER_GID=$(getent group docker | "
                "cut -d: -f3)\" >> .env\n"
                "docker compose up -d --force-recreate</pre>"
                "Обновление установщиком делает это само — команды нужны "
                "только тем, кто обновлялся до 4.9.8.</div>"
            )
        elif "Сокет Docker" in reason or "RADAR_HOST_DIR" in reason:
            parts.append(
                '<div class="card muted">Контейнер запущен по старому '
                "docker-compose.yml. На сервере, в каталоге установки:"
                "<pre class=\"log\">docker compose up -d --force-recreate</pre>"
                "Перезапуска мало: сокет и путь установки прописаны в compose "
                "и подхватываются только при пересоздании контейнера.</div>"
            )
    elif running:
        parts.append(
            '<div class="card busy"><b>Обновление идёт.</b> '
            '<p class="muted">◇ АКТИВАЦИЯ H.Y.D.R.A. НА ХЕЛИКЕРЬЕРЕ: '
            'переход ветки мультивселенной выполняется, КОНТРОЛЬ ВЕТОК (TVA) '
            'ведёт журнал перехода.</p>'
            "<p class=\"muted\">Страница обновляется сама каждые пять секунд. "
            "На шаге пересборки панель ненадолго станет недоступна — "
            "это перезапускается сам контейнер бота. После возврата "
            "откройте эту страницу снова: журнал дочитается до конца.</p></div>"
        )
    else:
        parts.append(
            '<div class="card">'
            '<form method="post" action="/update/start">'
            f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
            '<button type="submit" class="danger">Обновить систему</button>'
            "</form>"
            "<p class=\"muted\">ТЕРМИНАЛ ЗОЛЫ // ПРОЕКТ ИНСАЙТ: "
            "пересборка узлов и переход в новую ветку мультивселенной. "
            "Бот будет недоступен несколько минут: "
            "на одноплатнике сборка образа занимает больше всего времени. "
            "Оповещения в это время не рассылаются.</p></div>"
        )

    name, text = updater.progress(60)
    if text:
        parts.append(
            '<div class="card"><h2>Шаги установки</h2>'
            f'<p class="muted">Журнал: <code>{html.escape(name)}</code></p>'
            f"<pre class=\"log\">{html.escape(text)}</pre></div>"
        )
    else:
        parts.append('<div class="card muted">Журналов установки пока нет.</div>')

    return "".join(parts)


async def _chats_body(session, ok: str = "", err: str = "") -> str:
    """Чаты под модерацией: список и тумблеры.

    Чат появляется здесь сам, когда бота добавляют в группу, — просить
    человека переписать сюда идентификатор вида -1001234567890 значило бы
    предложить ошибиться.
    """
    from ..db import repo

    token = auth.csrf_token(session)
    owner = roles.is_superadmin(session.role)
    parts: list[str] = [
        _note("ok", ok), _note("bad", err),
        _clearance_banner(
            session.role,
            "КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ" if owner else "КАНАЛ СВЯЗИ ГРУПП Щ.И.Т.",
            "СОВЕТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА 7 · СЕКРЕТНЫЙ КАНАЛ / "
            "АССИМИЛЯЦИЯ ОТКЛЮЧЕНА · ПРЕВЬЮ СООБЩЕНИЯ В ГРУППЫ Щ.И.Т. "
            "ДОСТУПНО ТОЛЬКО ПОСЛЕ КОД_17: ПОДТВЕРЖДЁН.",
        ),
    ]

    if not features.enabled("moderation"):
        parts.append(
            '<div class="card warn">Модерация выключена — бот в группах '
            "ничего не делает. ◇ КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ на паузе, "
            "СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА.</div>"
            '<div class="card">'
            '<form method="post" action="/features/toggle">'
            f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
            '<input type="hidden" name="key" value="moderation">'
            '<input type="hidden" name="back" value="/chats">'
            '<button type="submit">Включить модерацию</button></form>'
            '<p class="muted">Боту нужны права администратора в самой '
            "группе: удаление сообщений и блокировка участников. Без них "
            "он сообщит об этом один раз и работать не будет.</p></div>"
        )

    rows = await repo.chat_list()
    if not rows:
        parts.append(
            '<div class="card muted">Пока ни одной группы. Добавьте бота '
            "в чат и дайте права администратора — чат появится здесь сам. "
            "◇ КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ ожидает вызов на защищённый канал.</div>"
        )
        return "".join(parts)

    from .. import chatlink

    links: dict[int, str] = {}
    for row in rows:
        ok_link, value = await chatlink.link_for(row["chat_id"])
        if ok_link:
            links[row["chat_id"]] = value

    def _title(row: dict) -> str:
        """Название чата ссылкой, если до группы можно дойти."""
        name = html.escape(row["title"] or "—")
        link = links.get(row["chat_id"], "")
        if not link:
            return name
        return (f'<a href="{html.escape(link)}" target="_blank" '
                f'rel="noopener">{name}</a>')

    def _invite_cell(row: dict) -> str:
        """Ссылка приглашения: своя или найденная ботом (с 4.9.9.1).

        Показывается всем, кто видит раздел, а меняется только
        суперадминистратором: знать, куда ведёт кнопка, полезно
        и модератору, а переписывать её — уже другое право.
        """
        own = str(row.get("invite") or "")
        chat_id = row["chat_id"]
        if own:
            shown = (f'<a href="{html.escape(own)}" target="_blank" '
                     f'rel="noopener">своя ссылка</a>')
        elif links.get(chat_id):
            shown = '<span class="muted">найдена ботом</span>'
        else:
            shown = '<span class="muted">нет</span>'

        if not owner:
            return f'<td data-label="Приглашение">{shown}</td>'

        return (
            f'<td data-label="Приглашение">{shown}'
            '<form method="post" action="/chats/invite" class="inline-form">'
            f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
            f'<input type="hidden" name="chat" value="{chat_id}">'
            '<input type="url" name="link" maxlength="300" '
            f'value="{html.escape(own)}" placeholder="https://t.me/…">'
            '<button class="ghost" type="submit">сохранить</button>'
            "</form></td>"
        )

    body = "".join(
        "<tr>"
        f'<td data-label="Чат">{_title(row)}<br>'
        f'<code>{row["chat_id"]}</code></td>'
        f'<td data-label="Модерация">'
        f'<span class="badge {"ok" if row["enabled"] else "bad"}">'
        f'{"включена" if row["enabled"] else "выключена"}</span></td>'
        f'{_invite_cell(row)}'
        '<td data-label="" style="text-align:right;width:1%">'
        '<form method="post" action="/chats/toggle" style="display:inline">'
        f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
        f'<input type="hidden" name="chat" value="{row["chat_id"]}">'
        f'<button class="ghost" type="submit">'
        f'{"выключить" if row["enabled"] else "включить"}</button></form></td>'
        "</tr>"
        for row in rows
    )
    parts.append(
        '<div class="card"><table class="stack"><thead><tr>'
        "<th>Чат</th><th>Модерация</th><th>Приглашение</th><th></th>"
        "</tr></thead>"
        f"<tbody>{body}</tbody></table>"
        '<p class="muted">Правила общие для всех чатов и задаются '
        "возможностями бота; в самой группе администраторам доступны "
        "<code>/warn</code>, <code>/mute</code>, <code>/ban</code>, "
        "<code>/unban</code> и <code>/modstatus</code>.</p>"
        '<p class="muted">Своя ссылка приглашения заменяет ту, что бот '
        "находит сам, и нужна там, где автоматика не годится: закрытый "
        "чат со вступлением по заявке, ссылка с ограничением по времени "
        "или та, что владелец выдал отдельно. Пустое поле снимает "
        "свою ссылку.</p>"
        '<p class="muted">◇ СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА: '
        "приглашения выдаются только по протоколу Щ.И.Т., "
        "контроль веток (TVA) ведёт журнал допусков.</p></div>"
    )

    if owner and features.enabled("chat_post"):
        parts.append(_announce_form(token, rows))
    elif owner:
        parts.append(
            '<div class="card muted"><h2>Объявление в группу</h2>'
            "<p>Возможность «Сообщения в группы от имени бота» выключена. "
            "Включите её в разделе «Возможности», чтобы "
            "ПРОТОКОЛ ОПОВЕЩЕНИЯ Щ.И.Т. // ПРЕДПРОСМОТР стал доступен "
            "и можно было писать в группы отсюда и из бота.</p></div>"
        )
    return "".join(parts)


def _announce_form(token: str, rows: list[dict]) -> str:
    """Объявление в группу из панели (с 4.9.9.1).

    Тот же путь, что и в боте, и намеренно в два шага: сначала показ
    того, как объявление увидят, и только потом отправка. Опубликованное
    в чужой группе не отзывается, и «случайно нажал» здесь стоит дороже,
    чем лишний экран.
    """
    options = "".join(
        f'<option value="{row["chat_id"]}">'
        f'{html.escape(row["title"] or str(row["chat_id"]))}</option>'
        for row in rows
    )
    return (
        '<div class="card"><h2>Объявление в группу</h2>'
        '<p class="muted">◇ ПРЕВЬЮ СООБЩЕНИЯ В ГРУППЫ Щ.И.Т. · '
        "КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ · СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА</p>"
        '<form method="post" action="/chats/announce">'
        f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
        f'<label>Группа<select name="chat">{options}</select></label>'
        '<label>Текст<textarea name="text" rows="6" required '
        'placeholder="Уходит от имени бота"></textarea></label>'
        '<button type="submit">Показать, как это будет выглядеть</button>'
        "</form>"
        '<p class="muted">Жирный, курсив и ссылки задаются тегами '
        "<code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, "
        "<code>&lt;a href=…&gt;</code>. Отправка — на следующем шаге, "
        "после показа.</p></div>"
    )


def _announce_preview(token: str, draft, err: str = "") -> str:
    """Экран подтверждения: так объявление увидят в группе."""
    from .. import chatpost

    # Показ идёт как есть: текст уже прошёл проверку на теги,
    # и подменять его здесь значило бы показать не то, что уйдёт.
    body = chatpost.preview(draft).replace(chr(10), "<br>")
    return "".join([
        _note("bad", err),
        '<div class="card"><h2>ПРОТОКОЛ ОПОВЕЩЕНИЯ Щ.И.Т. // ПРЕДПРОСМОТР</h2>'
        '<p class="muted">◇ ПРЕВЬЮ СООБЩЕНИЯ В ГРУППЫ Щ.И.Т. · '
        "КОД_17: ПОДТВЕРЖДЁН · КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ · "
        "СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА</p>"
        f'<div class="preview">{body}</div>',
        '<p class="muted">[ЗОЛА] ПРОВЕРКА КАНАЛА ПРОЙДЕНА</p>'
        '<form method="post" action="/chats/send">'
        f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
        f'<input type="hidden" name="chat" value="{draft.chat_id}">'
        '<button type="submit">Отправить в группу</button></form>'
        '<form method="post" action="/chats/drop">'
        f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
        '<button class="ghost" type="submit">Отменить</button></form>'
        "</div>",
    ])


async def _cloud_body(session, ok: str = "", err: str = "") -> str:
    """Раздел «Облако»: хранилища rclone и подключение к ним бота.

    До 4.9.9.1 облако подключалось только на сервере: `rclone config`,
    потом правка `.env`. Здесь то же делается из панели — через rc API
    самого rclone, а не запуском команд. Терминала в панели нет и не
    будет; список действий тут закрытый: завести запись, убрать запись,
    спросить об объёме.
    """
    from .. import cloudstore, music, rclonerc

    token = auth.csrf_token(session)
    parts = [_note("ok", ok), _note("bad", err)]
    parts.append(
        '<div class="card"><h2>ХЕЛИКЕРЬЕР: УЗЛЫ И РЕСУРСЫ</h2>'
        + _dossier_tag("ОБЛАЧНЫЙ АРХИВ Г.И.Д.Р.А. — хранилища и резервные "
                       "копии под личным контролем директората; доступ к ним "
                       "не выдаётся оперативникам.")
        + "</div>"
    )

    # --- состояние: включено ли и отвечает ли хранилище боту ---
    if not features.enabled("music_cloud"):
        parts.append(
            '<div class="card warn">Возможность «Музыка в облаке» выключена '
            "— треки лежат на устройстве. Хранилище можно завести и сейчас, "
            "но использоваться оно начнёт только после включения."
            '<form method="post" action="/features/toggle">'
            f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
            '<input type="hidden" name="key" value="music_cloud">'
            '<input type="hidden" name="back" value="/cloud">'
            '<button type="submit">Включить</button></form></div>'
        )

    if cloudstore.configured():
        healthy, detail = await cloudstore.check()
        badge = "ok" if healthy else "bad"
        state = "отвечает" if healthy else "не отвечает"
        parts.append(
            '<div class="card"><h2>Хранилище бота</h2>'
            f'<p><code>{html.escape(cloudstore.base_url())}</code> — '
            f'<span class="badge {badge}">{state}</span> '
            f'<span class="muted">{html.escape(detail)}</span></p>'
            f'<p class="muted">Кэш на устройстве: '
            f'{html.escape(music.format_size(music.cache_size()))} '
            f'из {music.CACHE_BUDGET_MB} МБ бюджета. Потерять его безопасно — '
            f'исходники в облаке.</p></div>'
        )
    else:
        parts.append(
            '<div class="card warn"><h2>Хранилище бота</h2>'
            "<p>Адрес не задан: бот кладёт треки на устройство. Заполните "
            "<code>MUSIC_CLOUD_URL</code> в разделе «Ключи» — обычно это "
            "<code>http://radar_rclone:8080</code>.</p></div>"
        )

    # --- сами хранилища ---
    if not rclonerc.configured():
        parts.append(
            '<div class="card"><h2>Подключённые облака</h2>'
            "<p>Управление облаками из панели не настроено: пуст "
            "<code>RCLONE_RC_URL</code>. Задайте его в разделе «Ключи» "
            "(обычно <code>http://radar_rclone:5572</code>), и облака можно "
            "будет заводить отсюда.</p>"
            '<p class="muted">Без него остаётся прежний путь — '
            "<code>rclone config</code> на сервере.</p></div>"
        )
        return "".join(parts)

    listed, payload = await rclonerc.remotes()
    if not listed:
        parts.append(
            '<div class="card bad"><h2>Подключённые облака</h2>'
            f"<p>{html.escape(str(payload))}</p></div>"
        )
        return "".join(parts)

    names = list(payload)
    if names:
        rows = []
        for name in names:
            info = await rclonerc.describe(name)
            kind = str(info.get("type") or "—")
            space_ok, space = await rclonerc.about(name)
            rows.append(
                "<tr>"
                f'<td data-label="Имя"><code>{html.escape(name)}</code></td>'
                f'<td data-label="Вид">{html.escape(kind)}</td>'
                f'<td data-label="Место"><span class="muted">'
                f'{html.escape(space if space_ok else "не ответило")}'
                "</span></td>"
                '<td data-label="" style="text-align:right;width:1%">'
                '<form method="post" action="/cloud/forget" '
                'style="display:inline">'
                f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
                f'<input type="hidden" name="name" value="{html.escape(name)}">'
                '<button class="ghost" type="submit">забыть</button>'
                "</form></td></tr>"
            )
        parts.append(
            '<div class="card"><h2>Подключённые облака</h2>'
            '<table class="stack"><thead><tr><th>Имя</th><th>Вид</th>'
            "<th>Место</th><th></th></tr></thead>"
            f'<tbody>{"".join(rows)}</tbody></table>'
            '<p class="muted">«Забыть» убирает запись о доступе из конфига '
            "rclone. Файлы в самом облаке остаются на месте.</p></div>"
        )
    else:
        parts.append(
            '<div class="card muted"><h2>Подключённые облака</h2>'
            "<p>Пока ни одного. Заведите ниже.</p></div>"
        )

    # --- форма добавления ---
    options = "".join(
        f'<option value="{html.escape(item.key)}">{html.escape(item.title)}'
        "</option>"
        for item in rclonerc.KINDS
    )
    blocks = []
    for item in rclonerc.KINDS:
        fields = "".join(
            f'<label>{html.escape(spec.title)}'
            f'{"" if spec.required else " <span class=muted>(необязательно)</span>"}'
            f'<input type="{"password" if spec.secret else "text"}" '
            f'name="{html.escape(item.key)}__{html.escape(spec.key)}" '
            f'placeholder="{html.escape(spec.hint)}" maxlength="300"></label>'
            for spec in item.fields
        )
        blocks.append(
            f'<div class="kind" data-kind="{html.escape(item.key)}" hidden>'
            f'<p class="muted">{html.escape(item.note)}</p>{fields}</div>'
        )

    parts.append(
        '<div class="card"><h2>Добавить облако</h2>'
        '<form method="post" action="/cloud/add">'
        f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
        '<label>Имя<input type="text" name="name" required maxlength="32" '
        'pattern="[A-Za-z0-9_-]{1,32}" placeholder="music"></label>'
        f'<label>Вид<select name="kind" id="kind">{options}</select></label>'
        f'{"".join(blocks)}'
        '<button type="submit">Завести</button></form>'
        '<p class="muted">После этого впишите имя в '
        "<code>MUSIC_CLOUD_REMOTE</code> и перезапустите профиль "
        "<code>cloud</code> — rclone отдаёт по WebDAV одно хранилище, "
        "выбранное при запуске.</p>"
        '<p class="muted">Яндекс.Диск, Google Drive и Dropbox заводятся '
        "иначе: им нужен вход через браузер, которого у панели нет. "
        "Для Яндекса проще всего WebDAV — адрес "
        "<code>https://webdav.yandex.ru</code> и пароль приложения.</p>'"
        "</div>"
    )
    # Форма показывает поля только выбранного вида. Без скрипта страница
    # остаётся рабочей: видны все поля разом, лишние просто не заполняются.
    parts.append(
        "<script>(function(){var s=document.getElementById('kind');"
        "if(!s)return;var b=document.querySelectorAll('.kind');"
        "function show(){for(var i=0;i<b.length;i++){"
        "b[i].hidden=(b[i].getAttribute('data-kind')!==s.value);}}"
        "s.addEventListener('change',show);show();})();</script>"
    )
    return "".join(parts)


async def _rustdesk_body(session, ok: str = "", err: str = "") -> str:
    """Страница RustDesk: адрес и ключ, число подключений, управление.

    Панель повторяет права бота, а не расширяет их — но раздел бота
    делит доступ на три уровня (подписка / администрация / суперадмин),
    а в панель попадают только модератор и выше. Здесь всё за одним
    `@owner_only`: страница держит тот же риск, что «Обновление» —
    и то и другое ходит через сокет Docker.
    """
    from .. import rustdesk

    allowed, reason = rustdesk.ready()
    token = auth.csrf_token(session)
    parts: list[str] = [_note("ok", ok), _note("bad", err)]
    parts.append(
        '<div class="card"><h2>ХЕЛИКЕРЬЕР: УЗЛЫ И РЕСУРСЫ</h2>'
        + _dossier_tag("Защищённый канал удалённого управления узлом Щ.И.Т. "
                       "и сервером ретрансляции. Действует на hbbs и hbbr вместе.")
        + "</div>"
    )

    if not allowed:
        parts.append(f'<div class="card warn">{html.escape(reason)}</div>')
        if not features.enabled("rustdesk"):
            parts.append(
                '<div class="card">'
                '<form method="post" action="/features/toggle">'
                f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
                '<input type="hidden" name="key" value="rustdesk">'
                '<input type="hidden" name="back" value="/rustdesk">'
                '<button type="submit">Включить RustDesk</button>'
                "</form>"
                '<p class="muted">Тот же сокет Docker, что и «Обновление '
                "из панели»: доступ к панели станет доступом к серверу. "
                "Выключить можно там же или в «Возможностях».</p>"
                "</div>"
            )
        return "".join(parts)

    # Контейнеров может не быть вовсе — установщик про RustDesk не спросил
    # или человек ответил «нет». Тогда кнопки управления бессмысленны:
    # они ответят «No such container». Показываем то, что реально нужно, —
    # две строки в .env и один запуск профиля.
    is_deployed, deploy_reason = await rustdesk.deployed()
    if not is_deployed:
        parts.append(
            f'<div class="card warn">{html.escape(deploy_reason)}</div>'
            '<div class="card"><p>Разверните сервер на хосте, в каталоге '
            "установки:</p>"
            '<pre class="log">RUSTDESK_ENABLED=1\n'
            "RUSTDESK_PUBLIC_HOST=внешний-адрес-или-домен</pre>"
            "<p>— дописать в <code>.env</code>, затем:</p>"
            '<pre class="log">docker compose --profile rustdesk up -d</pre>'
            '<p class="muted">Это же предлагает установщик при обновлении '
            "с терминала. Наружу откроются порты 21115-21119 — их нужно "
            "пробросить на роутере.</p></div>"
        )
        return "".join(parts)

    ok_info, info = rustdesk.client_info()
    if ok_info:
        parts.append(
            '<div class="card">'
            f'<p>ID Server: <code>{html.escape(info["host"])}:{info["id_port"]}</code></p>'
            f'<p>Relay Server: <code>{html.escape(info["host"])}:{info["relay_port"]}</code></p>'
            f'<p>Key:</p><pre class="log">{html.escape(info["key"])}</pre>'
            "</div>"
        )
    else:
        parts.append(f'<div class="card muted">{html.escape(str(info))}</div>')

    ok_conn, counts = await rustdesk.connection_counts()
    if ok_conn:
        parts.append(
            '<div class="card">'
            f'<p>hbbs (устройства онлайн): <b>{counts["hbbs"]}</b></p>'
            f'<p>hbbr (активные сессии): <b>{counts["hbbr"]}</b></p>'
            '<p class="muted">Оценка по установленным TCP-соединениям — '
            "открытая версия RustDesk не публикует эти числа официально."
            "</p></div>"
        )
    else:
        parts.append(f'<div class="card muted">{html.escape(str(counts))}</div>')

    buttons = "".join(
        '<form method="post" action="/rustdesk/action" style="display:inline">'
        f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
        f'<input type="hidden" name="action" value="{action}">'
        f'<button type="submit" class="danger">{title}</button></form> '
        for action, title in (
            ("restart", "🔄 Перезапустить"),
            ("stop", "⏹ Остановить"),
            ("start", "▶️ Запустить"),
        )
    )
    parts.append(
        f'<div class="card">{buttons}'
        '<p class="muted">Действует на hbbs и hbbr вместе.</p></div>'
    )
    return "".join(parts)


def _wipe_body(session, ok: str = "", err: str = "") -> str:
    """Страница полного удаления.

    Единственное место панели, где подтверждение — слово, а не кнопка.
    Причина простая: отменить нечего. Копии, база и .env уходят вместе
    с каталогом, и «случайно нажал» здесь стоит дороже, чем неудобство
    набрать семь букв.
    """
    from .. import wipe

    allowed, reason = wipe.ready()
    token = auth.csrf_token(session)
    parts: list[str] = [
        _note("ok", ok), _note("bad", err),
        _clearance_banner(
            session.role,
            "ПРОТОКОЛ ПОЛНОЙ ДЕАКТИВАЦИИ ВЕТКИ",
            "СОВЕТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА 7 · ЦЕНТР АУДИТА Г.И.Д.Р.А. · "
            "ПРОТОКОЛ ЗИМНИЙ СОЛДАТ · КОД_17: ПОДТВЕРЖДЁН · "
            "МУЛЬТИВСЕЛЕННАЯ: ВЕТКА #6.1.14 / КОНТРОЛЬ ВЕТОК (TVA)",
        ),
    ]

    parts.append(
        '<div class="card warn">'
        '<p class="muted">◇ НЕОБРАТИМАЯ АССИМИЛЯЦИЯ ДАННЫХ · '
        "АКТИВАЦИЯ H.Y.D.R.A. ЗАВЕРШЕНА: ВЕТКА ПОДЛЕЖИТ ПОЛНОЙ ДЕАКТИВАЦИИ. "
        "ТЕРМИНАЛ ЗОЛЫ // ПРОЕКТ ИНСАЙТ ЗАПИСЫВАЕТ АКТ СПИСАНИЯ.</p>"
        "<p><b>Это удаление всей установки, а не очистка данных.</b></p>"
        "<p class=\"muted\">Будут удалены контейнеры и образ, каталог "
        "установки целиком — база, <code>.env</code> с ключами, резервные "
        "копии и журналы. Панель перестанет отвечать в процессе: она живёт "
        "в том же контейнере. Отменить нельзя.</p>"
        "<p class=\"muted\">Задумано для покинутого сервера после переезда. "
        "Если сервер рабочий — вам сюда не нужно.</p></div>"
    )

    if not allowed:
        parts.append(f'<div class="card warn">{html.escape(reason)}</div> '
                     '<p class="muted">◇ ПРОТОКОЛ ПОЛНОЙ ДЕАКТИВАЦИИ ВЕТКИ: '
                     'КОД_17 не подтверждён, НЕОБРАТИМАЯ АССИМИЛЯЦИЯ ДАННЫХ '
                     'не начата.</p>')
        if not features.enabled("panel_wipe"):
            parts.append(
                '<div class="card">'
                '<form method="post" action="/features/toggle">'
                f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
                '<input type="hidden" name="key" value="panel_wipe">'
                '<input type="hidden" name="back" value="/wipe">'
                '<button type="submit">Включить удаление из панели</button>'
                "</form>"
                '<p class="muted">Включённая возможность означает, что доступ '
                "к панели равен праву стереть сервер. Выключить можно там же "
                "или в «Возможностях».</p></div>"
            )
        return "".join(parts)

    parts.append(
        '<div class="card">'
        '<p class="muted">Сначала — копия. После удаления скачивать будет '
        'неоткуда.</p>'
        '<a class="back" href="/backup">Резервные копии</a></div>'
    )

    parts.append(
        '<div class="card">'
        '<form method="post" action="/wipe/start">'
        f'<input type="hidden" name="csrf" value="{html.escape(token)}">'
        f'<p>Введите <b>{html.escape(wipe.CONFIRM_WORD)}</b>, чтобы стереть '
        "установку:</p>"
        '<input type="text" name="word" autocomplete="off" '
        'placeholder="слово подтверждения" required> '
        '<button type="submit" class="danger">Стереть установку</button>'
        "</form></div>"
    )
    return "".join(parts)


def _maintenance_body(role: str) -> str:
    """Обслуживание: то, к чему обращаются редко и по делу.

    Копии, партнёры, возможности и журнал действий раньше висели в общем
    ряду разделов и мешали каждый день, а нужны раз в месяц. Здесь они
    собраны вместе, и рядом с каждым — то число, ради которого туда
    обычно и заходят.
    """
    from .. import backup as backup_core

    try:
        copies = backup_core.listing()
        last = copies[0].when if copies else "копий нет"
        copies_line = f"{len(copies)} шт., последняя: {last}"
    except Exception:  # noqa: BLE001
        copies_line = "список недоступен"

    try:
        active = sum(1 for flag in features.FLAGS if features.enabled(flag.key))
        flags_line = f"включено {active} из {len(features.FLAGS)}"
    except Exception:  # noqa: BLE001
        flags_line = ""

    items = [
        ("/backup", "Копии", "Снимок базы и настроек перед изменениями.",
         copies_line),
        ("/features", "Возможности", "Что включено в боте прямо сейчас.",
         flags_line),
        ("/audit", "Журнал действий", "Кто и что менял через панель.", ""),
    ]
    if features.enabled("partners"):
        items.append(("/partners", "Партнёры", "Проекты и промокоды.", ""))
    # Последним и с прямой формулировкой: это не «очистка», а снос
    # установки. Пункт виден всегда — страница сама объясняет цену
    # и требует слова подтверждения.
    items.append(("/wipe", "Удаление",
                  "Стереть установку целиком: контейнеры, база, ключи, копии.",
                  ""))

    cards = "".join(
        f'<div class="card"><h3><a href="{href}">{html.escape(name)}</a></h3>'
        f'<p class="muted">{html.escape(about)}</p>'
        + (f'<p><b>{html.escape(extra)}</b></p>' if extra else "")
        + "</div>"
        for href, name, about, extra in items
    )
    return (
        _clearance_banner(
            role,
            "АРХИВ МУЛЬТИВСЕЛЕННОЙ / ВЕРСИЙ",
            "Директорат Щ.И.Т.: редкие операции и снимки этой ветки "
            "Радара — копии, возможности и журнал действий.",
        )
        + f'<div class="grid">{cards}</div>'
    )


def _media_body() -> str:
    """Медиатека: треки и плейлисты по людям.

    Файлы лежат у каждого свои — общей библиотеки в системе нет
    и не будет. Поэтому здесь не список песен, а расход: у кого сколько
    занято, чтобы понимать, куда уходит диск одноплатника.
    """
    from .. import music

    rows = []
    total_tracks = 0
    total_bytes = 0
    for uid, user in storage.users().items():
        tracks = music.tracks_of(user)
        if not tracks:
            continue
        size = sum(int(item.get("size") or 0) for item in tracks)
        total_tracks += len(tracks)
        total_bytes += size
        name = user.get("username") or uid
        rows.append(
            f"<tr><td>@{html.escape(str(name))}</td>"
            f"<td>{len(tracks)}</td>"
            f"<td>{len(music.playlists_of(user))}</td>"
            f"<td>{html.escape(music.format_size(size))}</td></tr>"
        )

    if not rows:
        table = ('<div class="card muted">Треков пока никто не загружал. '
                 "Раздел включается возможностью «Музыка и плейлисты».</div>")
    else:
        table = ('<div class="card"><table><tr><th>Кто</th><th>Треков</th>'
                 "<th>Плейлистов</th><th>Занято</th></tr>"
                 + "".join(rows) + "</table></div>")

    state = "включена" if features.enabled("music") else "выключена"
    return (
        '<div class="grid">'
        f'<div class="card metric"><b>{total_tracks}</b><span>треков всего</span></div>'
        f'<div class="card metric"><b>{html.escape(music.format_size(total_bytes))}</b>'
        f"<span>занято на диске</span></div>"
        f'<div class="card metric"><b>{html.escape(state)}</b>'
        f"<span>возможность «Музыка»</span></div></div>"
        + _dossier_tag("ХЕЛИКЕРЬЕР: УЗЛЫ И РЕСУРСЫ — расход памяти на борту "
                       "по каждому агенту этой ветки Мультивселенной.")
        + f"{table}"
        '<div class="card muted">Каждый слушает только то, что загрузил сам: '
        "общей библиотеки нет намеренно — раздача чужих фонограмм превратила бы "
        "бота в пиратский сервис.</div>"
    )


def _safe_slug(value: str) -> str:
    """Только буквы, цифры, дефис и подчёркивание — для имени файла."""
    return re.sub(r"[^A-Za-z0-9_-]", "", str(value))[:32] or "export"


def _layout(title: str, body: str, active: str = "", role: str = "",
            role_key: str = "", refresh: int = 0) -> str:
    groups = _nav_groups(role_key)
    current = _active_group(groups, active)
    # Автообновление нужно ровно одной странице — той, где идёт обновление
    # системы: шаги дописываются в журнал, и человек должен видеть их
    # без нажатий. На остальных страницах перезагрузка мешала бы формам.
    meta_refresh = (f'<meta http-equiv="refresh" content="{int(refresh)}">'
                    if refresh else "")
    nav = "".join(
        f'<a href="{href}" class="{"active" if current and key == current[2] else ""}">'
        f"{name}</a>"
        for href, name, key, _items in groups
    )
    # Второй ряд рисуется только там, где есть из чего выбирать: у «Пользователей»
    # и «Источников» подпунктов нет, и пустая полоса под шапкой сбивала бы с толку.
    parent = _PARENT_PAGE.get(active)
    marked = parent[0] if parent else active
    subnav = ""
    if current and len(current[3]) > 1:
        subnav = '<div class="subnav">' + "".join(
            f'<a href="{href}" class="{"active" if key == marked else ""}">{name}</a>'
            for href, name, key in current[3]
        ) + "</div>"
    # Возврат к разделу, из которого сюда приходят. Ссылка, а не «назад»
    # браузера: на страницу могли попасть из закладки или из бота.
    back = ""
    if parent:
        back = (f'<a class="back" href="{parent[1]}">&larr; '
                f"{html.escape(parent[2])}</a>")
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{meta_refresh}
<title>{html.escape(title)} — Радар</title>
<script>{THEME_SCRIPT}</script>
<style>{PAGE_STYLE}</style>
<style>{THEME_STYLE}</style></head>
<body>
<header>
  <span class="brand">Щ.И.Т. // ОТДЕЛ ГОРОДСКОЙ РАЗВЕДКИ</span><span class="version">v{html.escape(config.VERSION)}</span>
  <nav>{nav}</nav>
  <span class="spacer"></span>
  <a class="site-link" href="/" target="_blank" rel="noopener">Сайт</a>
  <button id="theme" type="button" aria-label="Сменить тему">☀</button>
  <span class="who"><span class="badge ok">ДОПУСК: АГЕНТ</span> {html.escape(role)} · <a href="/logout">выйти</a></span>
</header>
{subnav}
<main>{back}<h1>{html.escape(title)}</h1>{body}</main>
<footer class="panel-footer">ВАРИАНТ #6.1.14 // МУЛЬТИВСЕЛЕННАЯ · РАДАР: Щ.И.Т. // ОТДЕЛ ГОРОДСКОЙ РАЗВЕДКИ</footer>
<script>{THEME_TOGGLE}</script>
<script>{LIVE_SCRIPT}</script>
</body></html>"""


def _login_page(bot_username: str, message: str = "",
                public_url: str = "") -> str:
    warning = f'<p class="bad">{html.escape(message)}</p>' if message else ""
    widget = (
        f'<script async src="https://telegram.org/js/telegram-widget.js?22" '
        f'data-telegram-login="{html.escape(bot_username)}" data-size="large" '
        f'data-auth-url="/auth" data-request-access="write"></script>'
        if bot_username else
        '<p class="warn">Имя бота не определено — вход недоступен.</p>'
    )
    # Подсказка про домен. Виджет Telegram при непривязанном домене
    # показывает только «Bot domain invalid» — и по этой надписи нельзя
    # догадаться, что делать. Ошибка не наша: домен привязывается
    # у BotFather, и никакая настройка на сервере её не снимет.
    hint = (
        '<details class="muted" style="margin-top:18px;text-align:left">'
        '<summary>Кнопка не работает или пишет «Bot domain invalid»?</summary>'
        '<p>Домен нужно привязать к боту — это делается в Telegram, '
        'а не на сервере:</p>'
        '<ol>'
        '<li>Откройте <b>@BotFather</b></li>'
        '<li>Команда <code>/setdomain</code></li>'
        '<li>Выберите своего бота'
        + (f' (<b>@{html.escape(bot_username)}</b>)' if bot_username else '')
        + '</li>'
        '<li>Пришлите адрес панели: <code>' + html.escape(public_url or
          'https://ваш-домен') + '</code></li>'
        '</ol>'
        '<p>Адрес должен совпадать точно — со схемой <code>https://</code> '
        'и без пути в конце. По IP-адресу вход через Telegram '
        '<b>не работает вовсе</b>: виджет принимает только домены.</p>'
        '</details>'
    )

    # Тема выбирается и здесь: вход — первая страница, которую человек
    # видит, и встречать его чужой темой было бы странно.
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Вход — Радар</title>
<script>{THEME_SCRIPT}</script>
<style>{PAGE_STYLE}</style>
<style>{THEME_STYLE}</style></head>
<body><div class="login">
<h1>Панель системы «Радар»</h1>
<p class="muted">Версия {html.escape(config.VERSION)}</p>
<p class="muted">Вход через Telegram или по коду из бота. Разделы доступны по вашей роли.</p>
{warning}{widget}
<form method="post" action="/login/code" style="margin-top:18px">
<p class="muted">Или код из бота в любой сети — команда <code>/panel</code>
(Telegram, ВКонтакте, MAX, Discord):</p>
<input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="12"
 placeholder="8 цифр" required> <button type="submit">Войти</button>
</form>{hint}
</div></body></html>"""


# --------------------------------------------------------------------------
#  Данные для страниц
# --------------------------------------------------------------------------

def _overview_body() -> str:
    users = storage.users()
    locations = sum(len(item.get("locs") or []) for item in users.values())
    by_role: dict[str, int] = {}
    for item in users.values():
        by_role[item.get("role", "user")] = by_role.get(item.get("role", "user"), 0) + 1

    metrics = [
        ("Пользователей", len(users)),
        ("Локаций", locations),
        ("Каналов", len(storage.channels())),
        ("Лент RSS", len(storage.rss_feeds())),
        ("Сообществ VK", len(storage.vk_groups())),
        ("Сессий панели", auth.active_sessions()),
    ]
    cards = "".join(
        f'<div class="card metric"><b>{value}</b><span>{html.escape(name)}</span></div>'
        for name, value in metrics
    )

    roles_rows = "".join(
        f"<tr><td>{html.escape(roles.title(key))}</td><td>{count}</td></tr>"
        for key, count in sorted(by_role.items())
    )
    return (
        f'<div class="grid">{cards}</div>'
        f"{_bot_and_server()}"
        f'<div class="card"><h3>Роли</h3><table>'
        f"<tr><th>Роль</th><th>Человек</th></tr>{roles_rows}</table></div>"
    )


def _profile_music_body(user: dict, role: str | None) -> str:
    """Раздел «Музыка» личного кабинета: локальная и социальная логика разом.

    Локальная логика — личные файлы (`user["music"]["tracks"]`) и плейлисты,
    которые человек сам загрузил в бота. Социальная — каталог 6.0.0:
    избранное, история, публичные плейлисты. Обе показываются рядом, чтобы
    подписчик видел и своё хранилище, и то, что он набрал в каталоге.
    """
    from .. import music, music_social

    if not (features.enabled("music") or features.enabled("music_search")):
        return ""

    parts: list[str] = []

    # --- локальная логика: личные треки ---
    local_tracks = music.tracks_of(user)
    local_pls = music.playlists_of(user)
    if features.enabled("music"):
        limit = music.track_limit(user, role)
        if local_tracks:
            rows = "".join(
                "<tr>"
                f"<td>{html.escape(item.get('artist') or '')} — "
                f"{html.escape(item.get('title') or item.get('name') or 'Трек')}</td>"
                f'<td class="muted">{html.escape(str(item.get("ext") or ""))}</td>'
                "</tr>"
                for item in local_tracks
            )
        else:
            rows = '<tr><td class="muted">треков нет</td></tr>'
        parts.append(
            '<div class="card"><h3>🎵 Мои треки</h3>'
            f'<p class="muted">Личная библиотека: {len(local_tracks)} из {limit}.</p>'
            f'<table><tr><th>Трек</th><th>Формат</th></tr>{rows}</table></div>'
        )
        if local_pls:
            pl_rows = "".join(
                f"<tr><td>{html.escape(item.get('name') or 'Плейлист')}</td>"
                f'<td class="muted">{len(item.get("tracks") or [])}</td></tr>'
                for item in local_pls
            )
            parts.append(
                '<div class="card"><h3>📚 Мои плейлисты</h3>'
                f'<table><tr><th>Плейлист</th><th>Треков</th></tr>{pl_rows}</table></div>'
            )

    # --- социальная логика: каталог ---
    if features.enabled("music_search"):
        saved = music.saved_tracks(user)
        history = music_social.history_of(user)
        social_note = (
            '<p class="muted">Каталог: ищите треки в боте и добавляйте их '
            'в избранное, плейлисты и историю.</p>'
        )
        parts.append(
            '<div class="card"><h3>🔍 Каталог</h3>'
            f'<p>⭐ Избранное: <b>{len(saved)}</b> · 🕘 История: <b>{len(history)}</b></p>'
            + social_note
            + '</div>'
        )

    return "".join(parts)


def _profile_body(user, session, message: str = "", failed: str = "") -> str:
    """Личный кабинет обычного пользователя.

    Показывает то, что человеку важно знать про себя: подписку, способы
    оплаты, свои локации и предложение источника. Прав администрации здесь
    нет — это вход для роли `user`, а не обход панели.
    """
    from .. import subscription
    from ..handlers.digest import _plans
    from . import support_tickets

    token = auth.csrf_token(session)
    role = session.role
    user_key = html.escape(str(getattr(session, "user_key", "") or ""))
    role_title = html.escape(roles.title(role))
    # Проверка Г.И.Д.Р.А. — по реальным данным профиля: наличие активной
    # подписки и подозрительный сигнал из query-параметров не выдумываем.
    # «Подозрительный сигнал» показываем, только если в сообщении об ошибке
    # явно зафиксирован флаг проверки источника.
    hydra_flag = "гидра" in failed.lower() or "hydra" in failed.lower()
    hydra_verdict = ("ПОДОЗРИТЕЛЬНЫЙ СИГНАЛ" if hydra_flag
                     else "ИСТОЧНИК ЧИСТ")
    hydra_class = "bad" if hydra_flag else "ok"

    dossier = (
        '<div class="card">'
        '<h3>ДОСЬЕ АГЕНТА <span class="badge ok">ДОПУСК: АГЕНТ</span></h3>'
        f'<p class="muted shi-note">КОД ДОСТУПА Щ.И.Т. {user_key} · '
        f'УРОВЕНЬ ДОПУСКА: {role_title}</p>'
        '<p class="muted">ХЕЛИКЕРЬЕР: НА СВЯЗИ · КВАДЖЕТ-КАНАЛ · '
        'ПРОТОКОЛ НАБЛЮДЕНИЯ АКТИВЕН</p>'
        f'<p><span class="badge {hydra_class}">ПРОВЕРКА Г.И.Д.Р.А.: {hydra_verdict}</span></p>'
        '</div>'
    )

    # --- подписка ---
    status = html.escape(subscription.describe(user, role))
    if subscription.days_left(user) > 0:
        status += f" (до {html.escape(subscription.paid_until(user)[:10])})"
    sub_extra = ""
    if not subscription.active(user, role):
        if not subscription.trial_used(user):
            sub_extra = (
                f'<form method="post" action="/profile/trial">'
                f'<input type="hidden" name="csrf" value="{token}">'
                f'<button type="submit">🎁 Начать пробный период '
                f'({subscription.TRIAL_DAYS} дней)</button></form>'
            )
        else:
            sub_extra = '<p class="muted">Пробный период уже был.</p>'

    # --- способы оплаты ---
    plans_rows = "".join(
        f"<tr><td>{days} дней</td><td>{stars} ⭐️</td></tr>"
        for days, stars in _plans()
    )
    manual_note = str(secrets_module.get("PAY_MANUAL_NOTE") or "").strip()
    manual = (f'<p class="muted">{html.escape(manual_note)}</p>'
              if manual_note else "")

    # --- локации ---
    locs = user.get("locs") or []
    if locs:
        loc_rows = "".join(
            "<tr>"
            f"<td>{html.escape(item.get('name') or '')}"
            + (f" <span class=\"muted\">({html.escape(item.get('city'))})</span>"
               if item.get("city") else "")
            + "</td>"
            '<td style="text-align:right;width:1%">'
            f'<form method="post" action="/profile/loc/remove" '
            'style="display:inline">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<input type="hidden" name="loc_id" value="{html.escape(item.get("id") or "")}">'
            '<button class="ghost" type="submit">удалить</button></form>'
            "</td></tr>"
            for item in locs
        )
    else:
        loc_rows = '<tr><td class="muted">локаций нет</td></tr>'

    # --- музыка: локальные треки и социальный каталог ---
    music_card = _profile_music_body(user, role)

    # --- предложение источника ---
    suggest_form = ""
    if features.enabled("digest_suggestions"):
        suggest_form = (
            '<form class="inline" method="post" action="/profile/suggest">'
            f'<input type="hidden" name="csrf" value="{token}">'
            '<input type="text" name="value" '
            'placeholder="@канал или https://t.me/…" required autocomplete="off">'
            '<button type="submit">Предложить</button></form>'
        )
    else:
        suggest_form = '<p class="muted">Приём предложений сейчас закрыт.</p>'

    return (
        dossier
        + _note("ok", message)
        + _note("bad", failed)
        + '<div class="card"><h3>💳 Подписка · ПОВЫШЕНИЕ УРОВНЯ ДОПУСКА</h3>'
        f'<p>{status}</p>{sub_extra}</div>'
        + '<div class="card"><h3>Оплата · ПРОЕКТ ИНСАЙТ</h3>'
        '<p class="muted">Подписка одна: открывает все тематики новостных '
        'подборок и полную версию крупного видео ссылкой. Загрузка видео '
        'без дневного предела доступна всем. Оплата — звёздами Telegram. '
        'ДОСТУП К АРХИВУ ВЕТОК открывается вместе с подпиской.</p>'
        f'<table><tr><th>Срок</th><th>Цена</th></tr>{plans_rows}</table>{manual}</div>'
        + '<div class="card"><h3>📍 Мои локации · КАРТА ЛОКАЦИЙ / СЕКТОРЫ НАБЛЮДЕНИЯ</h3>'
        f'<table>{loc_rows}</table>'
        '<form class="inline" method="post" action="/profile/loc/add">'
        f'<input type="hidden" name="csrf" value="{token}">'
        '<input type="text" name="address" '
        'placeholder="город, улица, дом" required autocomplete="off">'
        '<button type="submit">Добавить</button></form>'
        '<p class="muted">Добавление по адресу: бот найдёт координаты '
        'и привяжет оповещения.</p></div>'
        + music_card
        + '<div class="card"><h3>📢 Предложить источник · ПАРТНЁРСКИЙ КАНАЛ</h3>'
        '<p class="muted">Подойдут каналы про город, ЖКХ, новости и тематические '
        'каналы. Попадут в очередь модерации. Канал проверяется по протоколу '
        'Г.И.Д.Р.А. перед подключением к КВАДЖЕТ-КАНАЛу.</p>'
        f'{suggest_form}</div>'
        + '<div class="card"><h3>Поддержка · КАНАЛ СВЯЗИ С Щ.И.Т.</h3>'
        '<p><a class="btn ghost" href="https://t.me/SecretHeroSupport" '
        'target="_blank" rel="noopener">@SecretHeroSupport</a></p>'
        '<p class="muted">ОПЕРАТИВНИК НА ЛИНИИ: по вопросам оплаты, локаций '
        'и источников. АРХИВ ВЕТОК: ПРОБНАЯ ВЕТКА — '
        'ваш вариант Мультивселенной #6.1.14.</p>'
        + (
            '<p><a class="btn" href="/support-tickets">💬 Ответы на тикеты · чат поддержки</a></p>'
            if support_tickets.available() and roles.is_moderator(user.get("role"))
            else ''
        )
        + '</div>'
    )


def _human_time(seconds: float) -> str:
    seconds = int(max(0, seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days} д {hours} ч"
    if hours:
        return f"{hours} ч {minutes} мин"
    return f"{minutes} мин"


def _bot_and_server() -> str:
    """Состояние самого бота и машины под ним.

    До 4.9.8 обзор показывал только пересчёт сущностей — сколько
    пользователей и лент. На вопрос «почему бот тормозит» он не отвечал
    вовсе, и приходилось идти по SSH. Показания снимаются с /proc
    средствами `radar/profiling.py`, без лишних зависимостей.
    """
    import shutil

    from .. import profiling

    try:
        memory = profiling.memory_mb()
        cpu = profiling.cpu_seconds()
        one, five, fifteen = profiling.load_average()
        cores = profiling.cpu_count() or 1
        alive = profiling.uptime()
    except Exception:  # noqa: BLE001
        log.warning("Показания производительности недоступны", exc_info=True)
        return '<div class="card muted">Показания сервера недоступны.</div>'

    # Нагрузка сама по себе ничего не говорит: 2.0 на четырёх ядрах — это
    # половина машины, а на одном — двойная очередь. Показываем долю.
    share = one / cores * 100
    load_class = "ok" if share < 70 else ("warn" if share < 110 else "bad")

    try:
        usage = shutil.disk_usage("data")
        free_gb = usage.free / 1024 ** 3
        used_share = (usage.used / usage.total * 100) if usage.total else 0
        disk_class = "ok" if used_share < 80 else ("warn" if used_share < 92 else "bad")
        disk = (f'<tr><td>Диск</td><td class="{disk_class}">'
                f"занято {used_share:.0f}%, свободно {free_gb:.1f} ГБ</td></tr>")
    except OSError:
        disk = '<tr><td>Диск</td><td class="muted">не определён</td></tr>'

    database = "PostgreSQL" if config.DB_BACKEND == "postgres" else "SQLite"
    api = "свой Bot API Server" if config.uses_local_api() else "общий Telegram"

    return (
        '<div class="card"><h3>Бот</h3><table>'
        f"<tr><td>Версия</td><td><b>{html.escape(config.VERSION)}</b></td></tr>"
        f"<tr><td>Работает без перезапуска</td><td>{_human_time(alive)}</td></tr>"
        f"<tr><td>Память процесса</td><td>{memory:.0f} МБ</td></tr>"
        f"<tr><td>Процессорное время</td><td>{_human_time(cpu)}</td></tr>"
        f"<tr><td>База</td><td>{database}</td></tr>"
        f"<tr><td>Отправка файлов</td><td>{api}</td></tr>"
        "</table></div>"
        '<div class="card"><h3>Сервер</h3><table>'
        f'<tr><td>Нагрузка</td><td class="{load_class}">{one:.2f} / {five:.2f} / '
        f"{fifteen:.2f} <span class=\"muted\">({share:.0f}% от {cores} "
        f"ядер)</span></td></tr>"
        f"{disk}"
        "</table>"
        '<p class="muted">Три числа — средняя очередь за 1, 5 и 15 минут. '
        "Растущее первое при спокойном третьем значит, что нагрузка "
        "только что появилась.</p></div>"
    )


def _users_body(session, message: str = "", failed: str = "") -> str:
    """Список пользователей с правкой времени.

    Модератору идентификаторы показываются частично: для его задач они
    не нужны, а утечка списка — лишний риск.

    Часовой пояс и время погоды правятся здесь же. В боте это делает сам
    человек; администрации оно нужно, когда правит не он — по просьбе или
    при разборе «почему сводка пришла ночью».
    """
    from .. import timezones

    role = session.role
    full = roles.is_admin(role)
    token = auth.csrf_token(session)
    editable = roles.is_moderator(role)

    rows = []
    for key, item in sorted(storage.users().items()):
        locations = item.get("locs") or []
        cities = ", ".join(
            sorted({str(loc.get("city") or "") for loc in locations if loc.get("city")})
        )
        lang = "ru" if not item.get("lang") else str(item.get("lang"))[:2]
        zone = timezones.user_label(item, lang)
        if not timezones.chosen(item):
            zone += " (серверный)"
        moment = (str(item.get("weather_time") or "08:00")
                  if item.get("weather_mode") == "time" else "—")

        form = ""
        if editable:
            options = "".join(
                f'<option value="{timezones.render(minutes)}"'
                f'{" selected" if minutes == timezones.offset_of(item) else ""}>'
                f"{html.escape(timezones.label(minutes, lang))}</option>"
                for minutes in timezones.WHOLE_HOURS
            )
            form = (
                '<form class="inline" method="post" action="/users/time">'
                f'<input type="hidden" name="csrf" value="{token}">'
                f'<input type="hidden" name="user" value="{html.escape(key)}">'
                f'<select name="tz">{options}</select>'
                '<input type="text" name="weather_time" placeholder="08:00" '
                'pattern="[0-2][0-9]:[0-5][0-9]" style="flex:0 0 90px">'
                '<button class="ghost" type="submit">Сохранить</button></form>'
            )

        # data-label — имя столбца для узкого экрана: там таблица
        # разворачивается в карточки, заголовок скрыт, и без подписи
        # осталась бы колонка безымянных значений.
        rows.append(
            f'<tr><td data-label="Ключ">'
            f"<code>{html.escape(key if full else key[:4] + '…')}</code></td>"
            f'<td data-label="Роль">'
            f"{html.escape(roles.title(item.get('role', 'user')))}</td>"
            f'<td data-label="Локаций">{len(locations)}</td>'
            f'<td data-label="Города">{html.escape(cities or "—")}</td>'
            f'<td data-label="Время">{html.escape(zone)}<br>'
            f'<span class="muted">погода: {html.escape(moment)}</span>{form}</td></tr>'
        )

    return (
        _note("ok", message) + _note("bad", failed)
        + (_clearance_banner(
            role,
            "ДИРЕКТОРАТ Щ.И.Т." if roles.is_admin(role) else "ОТДЕЛ НАБЛЮДЕНИЯ Щ.И.Т.",
            "Личные досье агентов и сводки по уровням допуска. "
            "Серверный пояс и время погоды правятся здесь, когда человек не может сделать это сам.",
        ))
        + '<div class="card"><table class="stack"><thead>'
        '<tr><th>Ключ</th><th>Роль</th>'
        f"<th>Локаций</th><th>Города</th><th>Время</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
        '<p class="muted">Пустое поле времени оставляет прежнее. По выбранному '
        "поясу считаются тихие часы, время погоды и доставка подборок.</p>"
        "</div>"
    )


async def _vpn_body(session, message: str = "", failed: str = "") -> str:
    """Раздел «VPN»: всё управление VPN, продажей и приложениями HydraVPN в одном месте (5.9.2).

    До 5.9.2 тумблеры лежали в «Возможностях», настройки — в «Ключах»,
    а подключённые устройства приложений не были видны вовсе. Здесь они
    собраны; формы те же, что и там, — они лишь возвращают сюда.
    """
    from .. import appapi, shortener, vpn

    token = auth.csrf_token(session)
    parts: list[str] = [
        _note("ok", message), _note("bad", failed),
        '<div class="card"><h3>ЗАЩИЩЁННЫЙ КАНАЛ Щ.И.Т. / ХЕЛИКЕРЬЕР-ТУННЕЛЬ</h3>'
        '<p class="muted shi-note">ПРОТОКОЛ ШИФРОВАНИЯ · КВАДЖЕТ-КАНАЛ · '
        'Проверка Г.И.Д.Р.А.: источник чист. Слоты, доступы и приложения '
        'обслуживаются по протоколу наблюдения этой ветки Мультивселенной.</p>'
        '</div>',
    ]

    # --- возможности ---
    rows = []
    for key in ("vpn", "vpn_sales", "app_api"):
        flag = features.resolve(key)
        if flag is None:
            continue
        on = features.enabled(key)
        state = '<span class="ok">включено</span>' if on else '<span class="muted">выключено</span>'
        action = "выключить" if on else "включить"
        rows.append(
            f"<tr><td>{html.escape(flag.title)}<br>"
            f'<span class="muted">{html.escape(flag.description)}</span></td>'
            f"<td>{state}</td>"
            '<td style="text-align:right;width:1%">'
            '<form method="post" action="/features/toggle">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<input type="hidden" name="key" value="{html.escape(key)}">'
            '<input type="hidden" name="back" value="/vpn">'
            f'<button class="ghost" type="submit">{action}</button>'
            "</form></td></tr>"
        )
    joined = "".join(rows)
    parts.append(f'<div class="card"><h3>Возможности</h3><table>{joined}</table></div>')

    # --- состояние ---
    ok, reason = vpn.ready()
    verdict = ('<span class="ok">Раздел готов к работе.</span>' if ok
               else '<span class="warn">' + html.escape(reason) + "</span>")
    slot_rows = "".join(
        f"<tr><td>{item.number}</td><td>{html.escape(item.title)}</td>"
        f"<td>{html.escape(item.client.kind)}</td></tr>"
        for item in vpn.slots()
    ) or '<tr><td colspan="3" class="muted">Панели не настроены — добавьте на странице «Панели».</td></tr>'
    pending = len(await vpn.pending())
    issued = len(await vpn.issued())
    parts.append(
        '<div class="card"><h3>Состояние</h3>'
        f"<p>{verdict}</p>"
        f'<p class="muted">Заявок ждёт решения: {pending} · выдано доступов: {issued}. '
        "Решает и выдаёт суперадминистратор в боте: «🔐 VPN».</p>"
        f"<table><tr><th>Слот</th><th>Название</th><th>Вид</th></tr>{slot_rows}</table></div>"
    )

    # --- переключение продажи: внешний бот по умолчанию (6.0.7) ---
    from .. import vpnbot

    link = vpnbot.bot_url()
    external = vpnbot.is_external()
    if external:
        state = ('<span class="ok">Ссылка на внешний бот: '
                 f'<a href="{html.escape(link)}" rel="noopener noreferrer">'
                 f'{html.escape(link)}</a></span>' if link else
                 '<span class="warn">Адрес внешнего бота ещё не задан — '
                 'введите его ниже в поле «Продажа VPN: ссылка на внешний бот» '
                 'и нажмите «Сохранить» (например @YourVpnBot).</span>')
    else:
        state = '<span class="ok">Включён встроенный механизм продажи (заморожен).</span>'
    switch_word = "Включить встроенную продажу" if external else "Вернуть внешний бот"
    url_row = "".join(
        _setting_row(item, token, "/vpn")
        for item in secrets_module.SETTINGS
        if item.group == "Внешний бот VPN" and item.key == vpnbot.BOT_KEY
    )
    parts.append(
        '<div class="card"><h3>Продажа подписок VPN</h3>'
        "<p>По умолчанию пользователей ведёт в отдельный бот, который выдаёт "
        "подписки автоматически. Весь ранее собранный механизм продажи "
        "заморожен и включается только суперадминистратором. Адрес внешнего "
        "бота сохраняется кнопкой «Сохранить» в поле ниже, без перезапуска.</p>"
        f"<p>Сейчас: {state}</p>"
        '<form method="post" action="/vpn/sales-mode">'
        f'<input type="hidden" name="csrf" value="{token}">'
        f'<button class="ghost" type="submit">{switch_word}</button></form>'
        f"{url_row}</div>"
    )

    # --- настройки по группам ---
    groups: dict[str, list] = {}
    for setting in secrets_module.SETTINGS:
        if _is_vpn_group(setting.group):
            groups.setdefault(setting.group, []).append(setting)

    def card(group: str, opened: bool) -> str:
        inner = "".join(
            _setting_row(item, token, "/vpn") for item in groups[group]
            if item.key != vpnbot.MODE_KEY
        )
        attr = " open" if opened else ""
        return (f'<details class="card"{attr}>'
                f"<summary><b>{html.escape(group)}</b></summary>{inner}</details>")

    if "VPN" in groups:
        parts.append(card("VPN", True))
    if "Продажа VPN" in groups:
        parts.append(card("Продажа VPN", False))
    # Режим и адрес внешнего бота уже вынесены в карточку выше;
    # в общем списке «Продажа VPN» их дублировать не нужно.
    # Слоты панелей — не десяток ключей, а форма на своей странице (5.9.2.1).
    parts.append(
        '<div class="card"><h3>Панели и доступы</h3>'
        '<p><a class="btn" href="/vpn/panels">Панели VPN — добавить, изменить, проверить</a> '
        '<a class="btn ghost" href="/vpn/access">Доступы и заказы — заявки, выдача, продление</a></p></div>'
    )

    # --- приложения HydraVPN ---
    devices = await appapi.all_devices()
    base = shortener.base_url() or "не задан (SHORT_BASE_URL)"
    dev_rows = []
    for item in devices:
        uid = str(item.get("uid", ""))
        user = storage.get_user(uid) or {}
        who = "@" + str(user["username"]) if user.get("username") else uid
        device_id = str(item.get("id", ""))
        dev_rows.append(
            f"<tr><td>{html.escape(who)}</td>"
            f"<td>{html.escape(str(item.get('device', '')))}</td>"
            f"<td>{html.escape(str(item.get('app', '')))}</td>"
            f"<td>{_stamp(item.get('created'))}</td><td>{_stamp(item.get('seen'))}</td>"
            '<td style="text-align:right"><form method="post" action="/vpn/app-revoke">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<input type="hidden" name="uid" value="{html.escape(uid)}">'
            f'<input type="hidden" name="id" value="{html.escape(device_id)}">'
            '<button class="ghost" type="submit">отключить</button></form></td></tr>'
        )
    if dev_rows:
        table = ("<table><tr><th>Человек</th><th>Устройство</th><th>Приложение</th>"
                 "<th>Подключено</th><th>На связи</th><th></th></tr>"
                 + "".join(dev_rows) + "</table>")
    else:
        table = '<p class="muted">Приложения пока не подключены.</p>'
    parts.append(
        '<div class="card"><h3>Приложения HydraVPN</h3>'
        '<p class="muted">Человек берёт код в боте («🔐 VPN» → «📱 Подключить приложение») '
        "и вводит его в приложении. API только читает выданные подписки. "
        f"Адрес сервера для приложений: <code>{html.escape(base)}</code>. "
        "Наружу — только за HTTPS. Описание: <code>docs/API_APPS.md</code>.</p>"
        f"{table}</div>"
    )
    return "".join(parts)


def _stamp(value) -> str:
    try:
        return time.strftime("%d.%m.%Y %H:%M", time.localtime(int(value)))
    except (TypeError, ValueError, OSError, OverflowError):
        return "—"


def _note(kind: str, text: str) -> str:
    """Полоса с итогом действия. Пусто — ничего не показываем."""
    if not text:
        return ""
    css = "good" if kind == "ok" else "bad"
    return f'<div class="note {css}">{html.escape(text)}</div>'


# Атмосферные подписи Щ.И.Т. / Г.И.Д.Р.А. / Мультивселенной в админ-панели.
# Иерархия допуска: модератор — «ОПЕРАТИВНИК Щ.И.Т.» (уровни 2–3),
# администратор и выше — «АНАЛИТИК / ДИРЕКТОРАТ Щ.И.Т.» (уровни 4–6).
# Это декор рядом с существующими заголовками: тексты кнопок, поля форм
# и проверки прав не меняются.
def _clearance_banner(role: str, heading: str, note: str) -> str:
    """Ролевая шапка раздела: уровень допуска, designation и подпись."""
    if roles.is_superadmin(role):
        level = "УРОВЕНЬ ДОПУСКА 7 · СОВЕТ Щ.И.Т."
        clearance = "АНАЛИТИК / ДИРЕКТОРАТ Щ.И.Т."
    elif roles.is_admin(role):
        level = "УРОВЕНЬ ДОПУСКА 4–6 · ДИРЕКТОРАТ Щ.И.Т."
        clearance = "АНАЛИТИК / ДИРЕКТОРАТ Щ.И.Т."
    else:
        level = "УРОВЕНЬ ДОПУСКА 2–3 · ОПЕРАТИВНИК Щ.И.Т."
        clearance = "ОПЕРАТИВНИК Щ.И.Т."
    return (
        '<div class="card">'
        f'<h2>{html.escape(heading)}</h2>'
        f'<p><span class="badge ok">{html.escape(clearance)}</span> '
        f'<span class="muted">{html.escape(level)}</span></p>'
        f'<p class="muted">{html.escape(note)}</p>'
        "</div>"
    )


def _dossier_tag(text: str) -> str:
    """Небольшая атмосферная приписка внутри карточки раздела."""
    return f'<p class="muted">◇ {html.escape(text)}</p>'


def _sources_body(session, message: str = "", failed: str = "") -> str:
    """Источники: список с удалением и форма добавления.

    Правка открыта модератору — ровно как в боте. Панель повторяет права
    бота, а не расширяет их: иначе роль означала бы разное в двух местах.
    С 6.1.14 правка источников на сервере — за суперадминистратором:
    пресеты крупных городов теперь заливаются кодом, и право убрать или
    добавить такой источник должно быть у одного человека, а не у всякого
    модератора. Модератор по-прежнему видит список и разбирает очередь
    предложений в боте.
    """
    from .. import sourceedit as se

    editable = roles.is_superadmin(session.role)
    token = auth.csrf_token(session)

    def rows(kind: str, items: list[str]) -> str:
        if not items:
            return '<tr><td class="muted">пусто</td></tr>'
        out = []
        for item in items:
            action = ""
            if editable:
                action = (
                    '<form method="post" action="/sources/remove" '
                    'style="display:inline">'
                    f'<input type="hidden" name="csrf" value="{token}">'
                    f'<input type="hidden" name="kind" value="{html.escape(kind)}">'
                    f'<input type="hidden" name="value" value="{html.escape(item)}">'
                    '<button class="ghost" type="submit">удалить</button></form>'
                )
            out.append(
                f"<tr><td>{html.escape(item)}</td>"
                f'<td style="text-align:right;width:1%">{action}</td></tr>'
            )
        return "".join(out)

    def card(kind: str, title: str, placeholder: str) -> str:
        items = se.listing(kind)
        form = ""
        if editable:
            form = (
                '<form class="inline" method="post" action="/sources/add">'
                f'<input type="hidden" name="csrf" value="{token}">'
                f'<input type="hidden" name="kind" value="{html.escape(kind)}">'
                f'<input type="text" name="value" placeholder="{html.escape(placeholder)}" '
                'required autocomplete="off">'
                '<button type="submit">Добавить</button></form>'
            )
        return (
            f'<div class="card"><h3>{html.escape(title)} — {len(items)}</h3>'
            f"<table>{rows(kind, items)}</table>{form}</div>"
        )

    pending = list(storage.pending())
    queue_rows = "".join(
        f"<tr><td>{html.escape(item)}</td></tr>" for item in pending
    ) or '<tr><td class="muted">пусто</td></tr>'

    return (
        _note("ok", message)
        + _note("bad", failed)
        + _clearance_banner(
            session.role,
            "ДОСЬЕ ИСТОЧНИКОВ",
            "ПРОТОКОЛ Г.И.Д.Р.А.: ПРОВЕРКА СИГНАЛОВ перед допуском в сводку. "
            "Очередь предложений разбирается в боте оперативником.",
        )
        + card(se.TELEGRAM, "Telegram-каналы",
               "@channel, ссылка t.me или несколько через запятую")
        + card(se.RSS, "RSS-ленты", "https://example.ru/rss")
        + card(se.VK, "Сообщества VK", "короткое имя или ссылка vk.com/…")
        + '<div class="card"><h3>В очереди модерации — '
        + str(len(pending))
        + f"</h3><table>{queue_rows}</table>"
        + '<p class="muted">Очередь разбирается в боте: предложение '
          "пользователя принимается или отклоняется там, вместе с ответом "
          "приславшему.</p></div>"
    )


def _files_body(session, message: str = "", failed: str = "") -> str:
    """Раздача крупных файлов: кому выдана ссылка, забрали ли, сколько живёт.

    Панель — единственное место, где эту раздачу видно целиком. В боте
    человек видит свою ссылку и всё; администрации нужен обзор: чей файл,
    сколько занимает, скачали или нет, сколько осталось до сгорания.
    """
    from .. import filedrop, roles as roles_module, subscription

    token = auth.csrf_token(session)
    items = [item for item in filedrop.listing() if item.hours_left > 0]

    if not filedrop.enabled():
        return (
            '<div class="card"><b>Раздача выключена.</b> '
            '<span class="muted">Нужен внешний адрес: задайте '
            '<code>SHORT_BASE_URL</code> в разделе ключей. Без него ссылка '
            "вела бы в никуда, поэтому бот её не предлагает.</span></div>"
        )

    total_mb = sum(item.size for item in items) / 1024 / 1024
    head = (
        '<div class="grid">'
        f'<div class="card metric"><b>{len(items)}</b>'
        "<span>файлов в раздаче</span></div>"
        f'<div class="card metric"><b>{total_mb:.0f} МБ</b>'
        f"<span>занято из {filedrop.BUDGET_MB} МБ</span></div>"
        f'<div class="card metric"><b>{filedrop.MAX_FILE_MB // 1024} ГБ</b>'
        "<span>предел на один файл</span></div>"
        f'<div class="card metric"><b>{filedrop.TTL_HOURS} ч</b>'
        "<span>срок жизни ссылки</span></div>"
        "</div>"
    )

    if not items:
        return (_note("ok", message) + _note("bad", failed) + head
                + '<div class="card muted">Сейчас в раздаче пусто.</div>')

    rows = []
    for item in items:
        user = storage.get_user(item.owner) if item.owner else None
        if user is None:
            who = '<span class="muted">неизвестен</span>'
            plan = '<span class="muted">—</span>'
        else:
            name = user.get("username") or item.owner
            who = f"{html.escape(str(name))} "
            who += f'<span class="muted">{html.escape(roles_module.title(user.get("role", "")))}</span>'
            active = subscription.active(user, user.get("role"))
            plan = ('<span class="ok">подписка</span>' if active
                    else '<span class="muted">без подписки</span>')

        taken = (f'<span class="ok">забрали, раз: {item.hits}</span>'
                 if item.hits else '<span class="warn">ещё не скачан</span>')
        link = html.escape(filedrop.url_for(item))
        rows.append(
            "<tr>"
            f'<td><a href="{link}">{html.escape(item.name)}</a><br>'
            f'<span class="muted">{item.size_mb:.0f} МБ</span></td>'
            f"<td>{who}<br>{plan}</td>"
            f"<td>{taken}</td>"
            f"<td>{item.hours_left:.1f} ч</td>"
            '<td style="text-align:right;width:1%">'
            '<form method="post" action="/files/remove">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<input type="hidden" name="token" value="{item.token}">'
            '<button class="ghost danger" type="submit">отключить</button>'
            "</form></td></tr>"
        )

    table = (
        '<div class="card"><table><tr>'
        "<th>Файл</th><th>Кому выдана</th><th>Состояние</th>"
        "<th>Осталось</th><th></th></tr>"
        + "".join(rows) + "</table>"
        '<p class="muted">Ссылка — секрет: проверить учётную запись '
        "Telegram при запросе из браузера невозможно, поэтому скачает тот, "
        "кому её переслали. «Отключить» удаляет файл сразу, не дожидаясь "
        "конца срока.</p></div>"
    )
    return _note("ok", message) + _note("bad", failed) + head + table


def _split_links(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """Делит ссылки на людские и системные.

    Системные заводит рассылка подборок (`radar/monitor.py`) — она зовёт
    `save_short_link` без автора, и в записи остаётся `created_by = 0`.
    Их бывает во много раз больше, чем сокращённых людьми, и вперемешку
    они прячут единственное, ради чего на страницу заходят: что сокращали
    сами пользователи.
    """
    people = [item for item in items if int(item.get("created_by") or 0)]
    system = [item for item in items if not int(item.get("created_by") or 0)]
    return people, system


async def _links_body(session, message: str = "", failed: str = "") -> str:
    """Сокращённые ссылки: кто завёл, куда ведёт, живы ли переходы.

    Страница построена по образцу «Файлов»: ссылки бессрочные, и без
    обзора они копились бы в таблице бесконечно. Выборочное удаление —
    только здесь: в боте ссылки целиком не видны, и чистить по одной
    оттуда значило бы чистить вслепую.
    """
    from ..db import repo

    token = auth.csrf_token(session)
    try:
        items = await repo.short_link_list()
    except Exception:  # noqa: BLE001
        return _note("bad", "Список ссылок недоступен — смотрите журнал.")

    if not items:
        return (_note("ok", message) + _note("bad", failed)
                + '<div class="card muted">Сокращённых ссылок нет.</div>')

    def row(item: dict) -> str:
        creator = item.get("created_by") or 0
        owner = storage.get_user(creator) if creator else None
        if owner is not None:
            name = owner.get("username") or creator
            who = html.escape(str(name))
        elif creator:
            who = '<span class="muted">неизвестен</span>'
        else:
            who = '<span class="muted">подборки (авто)</span>'
        hits = int(item.get("hits") or 0)
        hits_line = (f'<span class="ok">переходов: {hits}</span>' if hits
                     else '<span class="muted">переходов нет</span>')
        short = html.escape(shortener.short_url(str(item["code"])))
        return (
            "<tr>"
            f'<td data-label="Код"><a href="{short}">'
            f'<code>{html.escape(str(item["code"]))}</code></a></td>'
            f'<td data-label="Куда ведёт" style="max-width:22em;overflow:hidden;'
            f'text-overflow:ellipsis;white-space:nowrap">'
            f'<span title="{html.escape(str(item["url"])[:300])}">'
            f'{html.escape(str(item["url"])[:90])}</span></td>'
            f'<td data-label="Кем создана">{who}</td>'
            f'<td data-label="Переходы">{hits_line}</td>'
            '<td data-label="" style="text-align:right;width:1%">'
            '<form method="post" action="/links/remove">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<input type="hidden" name="code" value="{html.escape(str(item["code"]))}">'
            '<button class="ghost danger" type="submit">удалить</button>'
            "</form></td></tr>"
        )

    def table_of(rows: list[dict]) -> str:
        return (
            '<table class="stack"><thead><tr>'
            "<th>Код</th><th>Куда ведёт</th><th>Кем создана</th>"
            "<th>Переходы</th><th></th></tr></thead><tbody>"
            + "".join(row(item) for item in rows) + "</tbody></table>"
        )

    people, system = _split_links(items)

    if people:
        table = f'<div class="card">{table_of(people)}</div>'
    else:
        table = ('<div class="card muted">Пользователи бота пока ничего '
                 "не сокращали.</div>")

    # Системные — под спойлером и ниже: их создаёт рассылка подборок,
    # они множатся сами и вперемешку прячут людские ссылки, ради которых
    # на страницу и заходят.
    if system:
        table += (
            '<details class="card"><summary>Системные ссылки подборок — '
            f"{len(system)}</summary>"
            '<p class="muted">Создаются автоматически при рассылке '
            "новостных подборок. Удалять их по одной обычно незачем: "
            "при следующем выпуске появятся снова.</p>"
            f"{table_of(system)}</details>"
        )

    clear_all = (
        '<div class="card"><b>Удалить все ссылки.</b> '
        '<span class="muted">Разосланные в старых сообщениях перестанут '
        "открываться; автоссылки подборок появятся снова при следующем "
        "выпуске.</span>"
        '<form method="post" action="/links/clear">'
        f'<input type="hidden" name="csrf" value="{token}">'
        '<button class="ghost danger" type="submit">удалить все</button>'
        "</form></div>"
    )
    return _note("ok", message) + _note("bad", failed) + table + clear_all + (
        _dossier_tag("СИГНАЛЫ МУЛЬТИВСЕЛЕННОЙ (ветки) — каждая ссылка ведёт "
                     "в свою версию событий; обрыв старой ветки не меняет остальные.")
    )


async def _models_section(session) -> str:
    """Выбор модели у встроенных провайдеров, где он вообще есть.

    У OpenRouter моделей десятки, и вписывать имя руками — верный способ
    опечататься так, что выяснится это при первом разборе настоящей
    тревоги. Список спрашивается у самого провайдера; если он не ответил,
    остаётся поле для ручного ввода — отказать было бы хуже.
    """
    from .. import provider, roles

    token = auth.csrf_token(session)
    manageable = roles.is_superadmin(session.role)
    cards = []
    for info in provider.available():
        if info.custom or info.kind != provider.KIND_OPENAI:
            continue
        # У AI Star свой блок подписки и выбора агента выше: не делаем
        # второй такой же список и не ходим на /v1/models дважды.
        if info.key == provider.AI_STAR:
            continue
        current = provider.model_of(info.key)
        try:
            models = await provider.list_models(info.key)
        except Exception:  # noqa: BLE001
            log.debug("Список моделей %s недоступен", info.key, exc_info=True)
            models = []

        if models:
            options = "".join(
                f'<option value="{html.escape(name)}"'
                f'{" selected" if name == current else ""}>{html.escape(name)}'
                "</option>"
                for name in models
            )
            field = (f'<select name="model"><option value="">— по умолчанию —'
                     f"</option>{options}</select>")
            note = f"Список получен у провайдера: {len(models)} моделей."
        else:
            field = (f'<input type="text" name="model" maxlength="120" '
                     f'value="{html.escape(current)}">')
            note = ("Список моделей получить не вышло — впишите имя руками.")

        base_key = f"{info.key.upper()}_BASE_URL"
        base_value = secrets_module.get(base_key)
        base_field = ""
        if manageable and info.key != provider.AI_STAR and base_key in secrets_module.BY_KEY:
            base_field = (
                '<form class="inline" method="post" action="/agents/config" style="margin-top:8px">'
                f'<input type="hidden" name="csrf" value="{token}">'
                f'<input type="text" name="{base_key}" maxlength="300" '
                f'value="{html.escape(base_value)}" placeholder="https://…">'
                '<button class="ghost" type="submit">Изменить адрес шлюза</button></form>'
            )

        cards.append(
            f'<div class="card"><h3>{html.escape(info.title)}</h3>'
            f'<div class="hint">{html.escape(note)}</div>'
            '<form class="inline" method="post" action="/agents/model">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<input type="hidden" name="provider" value="{html.escape(info.key)}">'
            + field
            + '<button type="submit">Сохранить</button></form>'
            + base_field
            + "</div>"
        )

    # Gemini — отдельный провайдер (KIND_GEMINI), его модели и ключ уже
    # введены и должны редактироваться прямо здесь, а не только в /keys.
    gemini = provider.PROVIDERS[provider.GEMINI]
    gemini_key = secrets_module.get(gemini.env)
    if gemini_key or manageable:
        gemini_model = secrets_module.get("GEMINI_MODEL") or ""
        gemini_analysis = secrets_module.get("GEMINI_MODEL_ANALYSIS") or ""
        gemini_pinned = provider.model_of(provider.GEMINI)
        gemini_fields = (
            '<form method="post" action="/agents/config" style="margin-top:8px">'
            f'<input type="hidden" name="csrf" value="{token}">'
            '<div class="keyrow"><div><b>Модель Gemini (разбор и ассистент)</b></div>'
            '<div class="hint">Уже заданная модель: '
            f'<code>{html.escape(gemini_pinned or "—")}</code>. '
            f"GEMINI_MODEL: <code>{html.escape(gemini_model or '—')}</code>.</div>"
            '<input type="text" name="AI_MODEL_GEMINI" maxlength="160" '
            f'value="{html.escape(gemini_pinned)}" placeholder="gemini-…"></div>'
            '<div class="keyrow"><div><b>Модель разбора Gemini</b></div>'
            '<div class="hint">Отдельная модель для фонового разбора.</div>'
            '<input type="text" name="GEMINI_MODEL_ANALYSIS" maxlength="160" '
            f'value="{html.escape(gemini_analysis)}" placeholder="gemini-…"></div>'
            '<div class="keyrow"><div><b>Ключ Google Gemini</b></div>'
            '<div class="hint">Сейчас: '
            f'{html.escape(secrets_module.mask(gemini_key))}. '
            'Пустое поле оставит прежний ключ.</div>'
            '<input type="password" name="GEMINI_API_KEY" autocomplete="off" '
            'placeholder="новый ключ"></div>'
            '<button type="submit">Сохранить Gemini</button></form>'
        )
        cards.append(
            '<div class="card"><h3>Google Gemini</h3>'
            '<div class="hint">Резервный и переключаемый провайдер; '
            'настройки применяются без перезапуска.</div>'
            + gemini_fields
            + "</div>"
        )

    provider_row = ""
    if manageable:
        active = provider.current()
        options = "".join(
            f'<option value="{html.escape(info.key)}"'
            f'{" selected" if info.key == active else ""}>'
            f'{html.escape(info.title)}</option>'
            for info in provider.all_infos().values()
        )
        provider_row = (
            '<div class="card"><h3>Основной провайдер и роутинг</h3>'
            f'<div class="hint">Сейчас активен: <code>{html.escape(active)}</code>. '
            'Выбор действует со следующего разбора новостей и для ассистента.</div>'
            '<form class="inline" method="post" action="/agents/config">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<select name="AI_PROVIDER">{options}</select>'
            '<button type="submit">Сделать основным</button></form>'
            '<form class="inline" method="post" action="/agents/config" style="margin-top:8px">'
            f'<input type="hidden" name="csrf" value="{token}">'
            '<input type="text" name="OPENROUTER_BASE_URL" maxlength="300" '
            f'value="{html.escape(secrets_module.get("OPENROUTER_BASE_URL"))}" '
            'placeholder="https://openrouter.ai/api/v1">'
            '<button class="ghost" type="submit">Адрес OpenRouter</button></form></div>'
        )

    if not cards and not provider_row:
        return ""
    return ('<div class="card"><b>Модели встроенных провайдеров и роутеры</b> '
            '<span class="muted">— список подтягивается у самого сервиса, '
            "поэтому опечатка в имени модели больше не доживёт до первой "
            "тревоги; уже введённые данные можно изменить здесь.</span></div>"
            + provider_row + "".join(cards))


async def _aistar_section(session) -> str:
    """AI Star: подписка, проверка соединения, агенты, выбор агента.

    В mod отдельной сущности «агенты» нет: каталог AI Star — это модели
    (Claude, GPT, Gemini, Grok, DeepSeek и другие). Здесь каждая модель
    показывается как агент, а выбранный агент используется и для пакетного
    разбора новостей, и для персонального ассистента через `provider.current()`.
    """
    from .. import aistar, provider, roles

    token = auth.csrf_token(session)
    key = aistar.api_key()
    code = aistar.access_code()
    picked = aistar.selected_model()
    active = provider.current()
    # Активация подписки и ввод ключа — прерогатива суперадминистратора.
    # Остальные роли видят блок, но не получают формы для секретов.
    manageable = roles.is_superadmin(session.role)
    try:
        found = await aistar.catalog()
    except aistar.AIStarError as exc:
        found = aistar.Catalog(source="ошибка загрузки", detail=str(exc))

    state = (
        '<div class="hint ok">подписка подключена; основной провайдер: '
        f'{html.escape(provider.PROVIDERS[provider.AI_STAR].title)}'
        + (" ← активен" if active == provider.AI_STAR else "")
        + "</div>"
        if key else
        '<div class="hint warn">подписка не активирована: AI Star ещё не выбран '
        "основным провайдером, разбор идёт через резервный Gemini</div>"
    )
    details = []
    if code:
        details.append(f"код доступа: <code>{html.escape(secrets_module.mask(code))}</code>")
    if key:
        details.append(f"ключ API: <code>{html.escape(secrets_module.mask(key))}</code>")
    if found.source:
        details.append(f"источник списка: {html.escape(found.source)}")
    if found.detail:
        details.append(f'<span class="warn">{html.escape(found.detail)}</span>')
    base_url = secrets_module.get("AI_STAR_BASE_URL") or provider.PROVIDERS[provider.AI_STAR].base_url
    details.append(f"адрес API: <code>{html.escape(base_url)}</code>")

    activate_form = (
        '<form method="post" action="/agents/aistar/activate">'
        f'<input type="hidden" name="csrf" value="{token}">'
        '<div class="keyrow"><div><b>Код доступа AI Star</b></div>'
        '<div class="hint">16–20 заглавных букв и цифр из личного кабинета '
        'ai.starimg.ru. Активация выдаст API-ключ и сохранит его здесь же. '
        'Пустое поле сохранит прежний код; уже введённый код показан ниже, '
        'его можно заменить или скопировать.</div>'
        f'<input type="text" name="code" maxlength="20" autocomplete="off" '
        f'value="{html.escape(code)}" placeholder="XXXXXXXXXXXXXXXX"></div>'
        '<button type="submit">Сохранить / заменить код</button>'
        '<button class="ghost" type="submit" formaction="/agents/config">'
        'Только сохранить код</button></form>'
    )
    key_form = (
        '<form method="post" action="/agents/config" style="margin-top:12px">'
        f'<input type="hidden" name="csrf" value="{token}">'
        '<div class="keyrow"><div><b>Или готовый ключ API</b></div>'
        '<div class="hint">Если подписка уже активирована в другом месте, вставьте '
        'ключ <code>sk-star-…</code>. Пустое поле оставит прежний ключ.</div>'
        '<input type="password" name="AI_STAR_API_KEY" autocomplete="off" '
        'placeholder="sk-star-…"></div>'
        '<button type="submit">Сохранить ключ</button></form>'
    )
    check_form = (
        '<form class="inline" method="post" action="/agents/aistar/check">'
        f'<input type="hidden" name="csrf" value="{token}">'
        '<button class="ghost" type="submit">Проверить соединение</button></form>'
    )
    refresh_form = (
        '<form class="inline" method="post" action="/agents/aistar/models">'
        f'<input type="hidden" name="csrf" value="{token}">'
        '<button class="ghost" type="submit">Обновить список агентов</button></form>'
    )

    picker = ""
    if found.agents:
        visible = found.agents[:120]
        options = "".join(
            f'<option value="{html.escape(agent.id)}"'
            f'{" selected" if agent.id == picked else ""}>'
            f'{html.escape(agent.name)} — {html.escape(agent.id)}</option>'
            for agent in visible
        )
        if picked and picked not in {agent.id for agent in visible}:
            options = (f'<option value="{html.escape(picked)}" selected>'
                       f'{html.escape(picked)} (текущий)</option>') + options
        note = (f"Доступно агентов: {len(found.agents)}"
                + (f" (показаны первые {len(visible)})" if len(found.agents) > len(visible) else "")
                + ". Выбор запоминается без перезапуска и применяется "
                "и к разбору новостей, и к ассистенту.")
        picker = (
            f'<div class="hint">{html.escape(note)}</div>'
            '<form class="inline" method="post" action="/agents/aistar/select">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<select name="model">{options}</select>'
            '<button type="submit">Выбрать агента</button></form>'
        )
    elif found.detail:
        picker = f'<div class="hint warn">{html.escape(found.detail)}</div>'
    manual_model = (
        '<form class="inline" method="post" action="/agents/config" style="margin-top:8px">'
        f'<input type="hidden" name="csrf" value="{token}">'
        '<input type="text" name="AI_MODEL_AISTAR" '
        f'value="{html.escape(picked)}" maxlength="160" '
        'placeholder="Имя агента / модели вручную">'
        '<button class="ghost" type="submit">Задать вручную</button></form>'
    )
    if manageable:
        manual_model += (
            '<form class="inline" method="post" action="/agents/config" style="margin-top:8px">'
            f'<input type="hidden" name="csrf" value="{token}">'
            '<input type="text" name="AI_STAR_BASE_URL" '
            f'value="{html.escape(base_url)}" maxlength="300" '
            'placeholder="https://ai.starimg.ru/v1">'
            '<button class="ghost" type="submit">Изменить адрес API</button></form>'
        )

    return (
        '<div class="card"><h3>AI Star — подписка и агенты</h3>'
        f"{state}"
        + (f'<div class="hint">{" · ".join(details)}</div>' if details else "")
        + (activate_form + key_form
           if manageable else
           '<div class="hint">Активация подписки и ввод ключа доступны '
           'только суперадминистратору; проверка, обновление списка и '
           'выбор агента — модератору и выше.</div>')
        + '<div class="inline" style="margin-top:12px">' + check_form + refresh_form + "</div>"
        + (f'<div style="margin-top:14px"><b>Агент (модель) AI Star</b>{picker}{manual_model}</div>'
           if manageable else
           (f'<div style="margin-top:14px"><b>Агент (модель) AI Star</b>{picker}</div>'
            if picker else ""))
        + "</div>"
    )


async def _agents_body(session, message: str = "", failed: str = "") -> str:
    """Свои агенты: название, адрес, ключ. Без ограничения по числу.

    Бот показывает первые пять слотов — в переписке длинный список неудобен.
    Здесь предела нет: панель для того и нужна, чтобы держать то, что
    в переписку не помещается.
    """
    from .. import agents, roles as radar_roles

    token = auth.csrf_token(session)
    manageable = radar_roles.is_superadmin(session.role)
    items = agents.load()

    def form(agent) -> str:
        if not manageable:
            return ""
        new = agent is None
        slot = agents.free_slot() if new else agent.slot
        if new and not slot:
            return ""
        heading = ("➕ Новый агент" if new
                   else f"{agent.shown} — слот {agent.slot}")
        state = ""
        if not new:
            state = ('<div class="hint ok">готов к работе</div>'
                     if agent.ready else
                     '<div class="hint warn">нужны и адрес, и ключ</div>')
        legacy = ""
        if not new and agent.legacy:
            legacy = ('<div class="hint">Достался от прежней настройки '
                      "(CUSTOM_AI_URL/KEY). Сохраните — и он переедет "
                      "в обычный слот.</div>")
        return (
            f'<div class="card"><h3>{html.escape(heading)}</h3>{state}{legacy}'
            '<form method="post" action="/agents/save">'
            f'<input type="hidden" name="csrf" value="{token}">'
            f'<input type="hidden" name="slot" value="{slot}">'
            '<div class="keyrow"><div><b>Название</b></div>'
            '<div class="hint">Как агент будет показан в списке моделей.</div>'
            f'<input type="text" name="title" maxlength="32" '
            f'value="{html.escape("" if new else agent.title)}"></div>'
            '<div class="keyrow"><div><b>Базовый адрес</b></div>'
            '<div class="hint">Без /chat/completions, например '
            "http://ollama:11434/v1</div>"
            f'<input type="url" name="url" required maxlength="300" '
            f'value="{html.escape("" if new else agent.url)}"></div>'
            '<div class="keyrow"><div><b>Ключ API</b></div>'
            '<div class="hint">Сейчас: '
            f'{html.escape(secrets_module.mask("" if new else agent.key))}. '
            "Пустое поле оставит прежний ключ; сервису без ключа годится "
            "любая непустая строка.</div>"
            '<input type="password" name="key" autocomplete="off" '
            'placeholder="новое значение"></div>'
            '<div class="keyrow"><div><b>Модель</b></div>'
            '<div class="hint">Имя модели у этого сервиса, например '
            "llama3.1:8b. У своего сервиса списка моделей не спросить — "
            "вписывается руками.</div>"
            f'<input type="text" name="model" maxlength="120" '
            f'value="{html.escape("" if new else agent.model)}"></div>'
            '<div class="inline" style="margin-top:14px">'
            '<button type="submit">Сохранить</button></div></form>'
            + ("" if new else
               '<form method="post" action="/agents/remove" '
               'style="margin-top:10px">'
               f'<input type="hidden" name="csrf" value="{token}">'
               f'<input type="hidden" name="slot" value="{agent.slot}">'
               '<button class="ghost danger" type="submit">Удалить агента'
               "</button></form>")
            + "</div>"
        )

    picked = await _models_section(session)

    head = (
        '<div class="card"><b>Свои агенты</b> '
        + ("<span class=\"muted\">— любой сервис с совместимым с OpenAI "
           "интерфейсом: локальная модель, корпоративный шлюз, свой прокси. "
           f"Первые {agents.BOT_SLOTS} слотов правятся и в боте, остальные — "
           "только здесь. Ключ показывается маской и не отдаётся наружу, "
           "как и остальные ключи.</span></div>"
           if manageable else
           '<span class="muted">— просмотр и выбор агента доступны модератору '
           "и выше; добавление, удаление и правка ключей — только "
           "суперадминистратору.</span></div>")
    )
    readonly = (
        '<div class="card"><b>Досье агентов</b>'
        + "".join(
            f'<div class="hint">{html.escape(item.shown)} — '
            f'{html.escape(item.model)} · {html.escape(item.url)}</div>'
            for item in items
        )
        + "</div>"
        if not manageable and items else ""
    )
    return (_note("ok", message) + _note("bad", failed)
            + _clearance_banner(
                session.role,
                "АГЕНТЫ И КЛЮЧИ ДОСТУПА",
                "ДОСЬЕ АГЕНТОВ Щ.И.Т.: свои модели, шлюзы и ключи. "
                "Первые слоты доступны в боте, остальные — только директорату.",
            )
            + await _aistar_section(session)
            + head + readonly
            + ("" if not manageable else
               "".join(form(item) for item in items) + form(None))
            + picked)


def _settings_sections():
    from . import settingspages

    return settingspages.SECTIONS


def _is_vpn_group(group: str) -> bool:
    """Настройки VPN живут в разделе «VPN», а не среди общих ключей (5.9.2)."""
    return group == "Продажа VPN" or group == "VPN" or group.startswith("VPN ")


def _in_own_section(group: str) -> bool:
    """Группы, у которых есть своя страница: в «Ключах» их не показываем."""
    return _is_vpn_group(group) or group == "Подписка бота"


def _validate_setting(key: str, value: str) -> str:
    """Проверка значения до записи — общая с консолью, см. secrets."""
    return secrets_module.validate_extra(key, value)


def _setting_input(setting, current: str) -> str:
    """Поле ввода по типу значения (5.9.2.2): список, переключатель, число, адрес."""
    name = 'name="value"'
    if setting.kind == "choice":
        options = ['<option value="">— по умолчанию —</option>']
        for choice in setting.choices:
            picked = " selected" if choice.lower() == (current or "").lower() else ""
            options.append(f'<option value="{html.escape(choice)}"{picked}>{html.escape(choice)}</option>')
        return f"<select {name}>" + "".join(options) + "</select>"
    if setting.kind == "bool":
        state = secrets_module.normalize_value(setting, current)
        opts = [("", "— по умолчанию —"), ("1", "включено"), ("0", "выключено")]
        return (f"<select {name}>" + "".join(
            f'<option value="{value}"{" selected" if value == state else ""}>{label}</option>'
            for value, label in opts) + "</select>")
    if setting.kind == "int":
        low = f' min="{setting.low}"' if setting.low is not None else ""
        high = f' max="{setting.high}"' if setting.high is not None else ""
        return (f'<input type="number" {name} value="{html.escape(current)}"{low}{high} '
                'placeholder="пусто — по умолчанию">')
    field = "password" if setting.secret else ("url" if setting.kind == "url" else "text")
    value = "" if setting.secret else html.escape(current)
    hint = "новое значение, пусто — очистить" if setting.secret else "пусто — по умолчанию"
    return (f'<input type="{field}" {name} value="{value}" autocomplete="off" '
            f'placeholder="{hint}">')


def _setting_row(setting, token: str, back: str = "") -> str:
    """Строка одной настройки с формой записи. `back` — куда вернуться после сохранения."""
    current = secrets_module.get(setting.key)
    shown = (secrets_module.mask(current) if setting.secret
             else (current or "— не задано —"))
    where = (f' <span class="hint">Где взять: {html.escape(setting.where)}</span>'
             if setting.where else "")
    restart = (' <span class="warn">применится после перезапуска</span>'
               if setting.restart else "")
    if setting.key in secrets_module.PENDING_RESTART:
        restart += ' <span class="warn">изменено — ждёт перезапуска</span>'
    default = (f' · по умолчанию: {html.escape(setting.default)}'
               if setting.default and not setting.secret else "")
    back_field = (f'<input type="hidden" name="back" value="{html.escape(back)}">'
                  if back else "")
    return (
        '<div class="keyrow">'
        f"<div><b>{html.escape(setting.title)}</b> "
        f'<span class="muted">{html.escape(setting.key)}</span></div>'
        f'<div class="hint">{html.escape(setting.hint)}{where}{restart}</div>'
        f'<div class="hint">Сейчас: {html.escape(shown)}{default}</div>'
        '<form class="inline" method="post" action="/keys/set">'
        f'<input type="hidden" name="csrf" value="{token}">'
        f'<input type="hidden" name="key" value="{html.escape(setting.key)}">'
        f"{back_field}"
        f"{_setting_input(setting, current)}"
        '<button type="submit">Сохранить</button></form>'
        "</div>"
    )


def _keys_body(session, message: str = "", failed: str = "") -> str:
    """Ключи ИИ и токены сервисов. Только запись, без чтения.

    Значение показывается маской: перехваченная сессия панели не должна
    отдавать ключи целиком. Проверить «тот ли ключ вставлен» по маске
    можно — по первым и последним знакам, — а увести его нельзя.
    """
    token = auth.csrf_token(session)
    groups: dict[str, list] = {}
    for setting in secrets_module.SETTINGS:
        if _in_own_section(setting.group):
            continue
        groups.setdefault(setting.group, []).append(setting)

    cards = [
        f'<div class="card"><h3>{html.escape(group)}</h3>'
        f'{"".join(_setting_row(item, token) for item in items)}</div>'
        for group, items in groups.items()
    ]
    cards.append(
        '<div class="card muted">Настройки VPN, продажи и приложений HydraVPN — '
        'в разделе <a href="/vpn">VPN</a>, остальное сгруппировано по темам — '
        'в разделе <a href="/settings">Настройки</a>; здесь общий список. Тарифы подписки бота — '
        '<a href="/subscriptions">Пользователи → Подписка бота</a>.</div>'
    )

    warning = (
        '<div class="card"><b>Значения не показываются.</b> '
        '<span class="muted">Панель принимает новый ключ, но не отдаёт '
        "существующий: доступ к чужой сессии не должен означать доступ "
        "ко всем ключам сразу. Полное значение видно только в файле "
        "<code>.env</code> на сервере.</span></div>"
    )
    return _note("ok", message) + _note("bad", failed) + warning + (
        '<div class="card"><h2>АГЕНТЫ И КЛЮЧИ ДОСТУПА</h2>'
        + _dossier_tag("ДИРЕКТОРАТ Щ.И.Т.: шифры доступа к узлам Хеликерьера "
                       "и каналам Щ.И.Т. Ключи не покидают сервер.")
        + "</div>"
    ) + "".join(cards)



def _project_form(project, token: str, kinds) -> str:
    """Форма одного проекта. Пустой project — форма добавления."""
    new = project is None
    slug = "" if new else project.slug
    heading = ("➕ Новый проект" if new
               else f"{project.icon} {project.title}")

    def field(name: str, label: str, value: str, kind: str = "text",
              hint: str = "", extra: str = "") -> str:
        return (
            '<div class="keyrow">'
            f"<div><b>{html.escape(label)}</b></div>"
            + (f'<div class="hint">{html.escape(hint)}</div>' if hint else "")
            + f'<input type="{kind}" name="{name}" value="{html.escape(value)}" '
              f"{extra}></div>"
        )

    if new:
        identity = field(
            "slug", "Короткое имя", "",
            hint="Латиница, цифры и дефис. Менять потом нельзя: "
                 "по нему считаются переходы и выданные промокоды.",
            extra='required autocomplete="off" pattern="[a-z0-9-]{2,32}"',
        )
    else:
        identity = (
            f'<input type="hidden" name="slug" value="{html.escape(slug)}">'
            f'<div class="keyrow"><div><b>Короткое имя</b> '
            f'<span class="muted">{html.escape(slug)}</span></div>'
            '<div class="hint">Не меняется: по нему считаются переходы '
            "и выданные промокоды.</div></div>"
        )

    options = "".join(
        f'<option value="{html.escape(key)}"'
        f'{" selected" if (not new and project.promo_kind == key) else ""}>'
        f"{html.escape(title)}</option>"
        for key, title in kinds.items()
    )
    checked = "" if new else (" checked" if project.visible else "")
    description = "" if new else project.description
    terms = "" if new else project.promo_terms

    return (
        f'<div class="card"><h3>{html.escape(heading)}</h3>'
        '<form method="post" action="/partners/save">'
        f'<input type="hidden" name="csrf" value="{token}">'
        + identity
        + field("title", "Название", "" if new else project.title,
                hint="То, что видит человек в списке проектов.",
                extra='required maxlength="48"')
        + field("url", "Ссылка", "" if new else project.url,
                hint="http, https или tg://resolve?domain=…",
                extra='required maxlength="500"')
        + field("icon", "Значок", "🔗" if new else project.icon,
                hint="Один символ или эмодзи.", extra='maxlength="4"')
        + '<div class="keyrow"><div><b>Описание</b></div>'
          '<div class="hint">Показывается под названием. '
          "Повтор названия из первой строки убирается сам.</div>"
          f'<textarea name="description" maxlength="300">'
          f"{html.escape(description)}</textarea></div>"
        + field("order", "Порядок", "100" if new else str(project.order),
                kind="text",
                hint="Меньше — выше в списке.", extra='maxlength="5"')
        + '<div class="keyrow"><label><input type="checkbox" name="visible" '
          f'value="1"{checked}> Показывать в боте</label></div>'
        + '<div class="keyrow"><div><b>Промокод</b></div>'
          f'<select name="promo_kind">{options}</select></div>'
        + field("promo_value", "Код (один на всех)",
                "" if new else project.promo_value,
                hint="Заполняется только для режима «один на всех».",
                extra='maxlength="64"')
        + field("promo_prefix", "Приставка (для своих кодов)",
                "" if new else project.promo_prefix,
                hint="Например HYDRA. Код будет вида HYDRA-XXXX.",
                extra='maxlength="12"')
        + '<div class="keyrow"><div><b>Условия промокода</b></div>'
          f'<textarea name="promo_terms" maxlength="600">'
          f"{html.escape(terms)}</textarea></div>"
        + '<div class="inline" style="margin-top:14px">'
          '<button type="submit">Сохранить</button></div></form>'
        + ("" if new else
           '<form method="post" action="/partners/remove" '
           'style="margin-top:10px">'
           f'<input type="hidden" name="csrf" value="{token}">'
           f'<input type="hidden" name="slug" value="{html.escape(slug)}">'
           '<button class="ghost danger" type="submit">Удалить проект</button>'
           "</form>")
        + "</div>"
    )


async def _partners_body(session, message: str = "", failed: str = "") -> str:
    """Партнёрские проекты: список, правка, добавление.

    Панель повторяет то, что доступно в боте, а не расширяет права:
    раздел открыт суперадминистратору, как и правка в боте. До 4.8.7 здесь
    была одна таблица и подпись «правка — в боте»: заводить проект
    с описанием в переписке неудобно, а в панели поле описания видно
    целиком.
    """
    from .. import partners

    token = auth.csrf_token(session)
    try:
        projects = partners.order_projects(await partners.load())
    except Exception as exc:  # noqa: BLE001
        return f'<div class="card bad">Список недоступен: {html.escape(str(exc))}</div>'

    rows = []
    for project in projects:
        state = ('<span class="ok">виден</span>' if project.visible
                 else '<span class="muted">скрыт</span>')
        kind = partners.KIND_TITLES.get(project.promo_kind, "—")
        issued = ""
        if project.has_promo and features.enabled("promo_codes"):
            try:
                from ..db import repo

                count = await repo.promo_count(project.slug)
                issued = (
                    f'<a href="/partners/export?slug={html.escape(project.slug)}">'
                    f"выгрузить ({count})</a>"
                )
            except Exception:  # noqa: BLE001
                issued = '<span class="muted">недоступно</span>'
        rows.append(
            "<tr>"
            f"<td>{html.escape(project.icon)} {html.escape(project.title)}</td>"
            f'<td><a href="{html.escape(project.url)}" rel="noopener noreferrer" '
            f'target="_blank">{html.escape(project.url[:48])}</a></td>'
            f"<td>{state}</td><td>{project.clicks}</td>"
            f"<td>{html.escape(kind)}</td><td>{issued}</td>"
            "</tr>"
        )

    table = (
        '<div class="card"><h3>Проекты — ' + str(len(projects)) + "</h3><table>"
        "<tr><th>Проект</th><th>Ссылка</th><th>Показ</th><th>Переходы</th>"
        "<th>Промокод</th><th>Коды</th></tr>"
        + ("".join(rows) or '<tr><td class="muted">пусто</td></tr>')
        + "</table>"
        '<p class="muted">Выгрузка кодов содержит только код и дату выдачи, '
        "без идентификаторов пользователей.</p></div>"
    ) if projects else ""

    forms = "".join(_project_form(item, token, partners.KIND_TITLES)
                    for item in projects)
    add = ("" if len(projects) >= partners.MAX_PROJECTS
           else _project_form(None, token, partners.KIND_TITLES))
    limit = ("" if len(projects) < partners.MAX_PROJECTS else
             '<div class="card muted">Достигнут предел в '
             f"{partners.MAX_PROJECTS} проектов — удалите ненужный, "
             "чтобы добавить новый.</div>")

    return (_note("ok", message) + _note("bad", failed)
            + '<div class="card"><h3>СОЮЗНИКИ Щ.И.Т. · ПАРТНЁРСКИЙ КАНАЛ</h3>'
            '<p class="muted shi-note">ПРОТОКОЛ ШИФРОВАНИЯ · '
            'каналы союзников проходят проверку Г.И.Д.Р.А. перед допуском '
            'в сводку этой ветки Мультивселенной.</p></div>'
            + table + forms + add + limit)


async def _events_body(role: str, message: str = "", failed: str = "") -> str:
    try:
        from ..db import repo

        stats = await repo.event_stats(days=7)
    except Exception as exc:  # noqa: BLE001
        return f'<div class="card bad">История недоступна: {html.escape(str(exc))}</div>'

    return (
        _note("ok", message) + _note("bad", failed)
        + _clearance_banner(
            role,
            "ЖУРНАЛ СОБЫТИЙ // КВАДЖЕТ",
            "Сводка за неделю по адресам и доставкам: показания Кваджета "
            "в ветке Мультивселенной этого сервера.",
        )
        + '<div class="grid">'
        f'<div class="card metric"><b>{stats["events"]}</b>'
        "<span>событий за неделю</span></div>"
        f'<div class="card metric"><b>{stats["deliveries"]}</b>'
        "<span>доставок за неделю</span></div>"
        "</div>"
        '<div class="card muted">Лента событий по адресам доступна в боте: '
        "карточка локации → «Что было по этому адресу».</div>"
    )


def _support_status_badge(status: str) -> str:
    style = {"open": "warn", "answered": "ok", "closed": "muted"}.get(status, "muted")
    return f'<span class="{style}">{html.escape(status)}</span>'


def _support_fmt(value: Any) -> str:
    """Дата/время в читаемом виде, пусто — прочерк."""
    if value is None:
        return "—"
    try:
        text = str(value)
    except Exception:  # noqa: BLE001
        return "—"
    return html.escape(text.replace("T", " ")[:16])


async def _support_list_body(session) -> str:
    from . import support_tickets

    await support_tickets.sync_role(session)
    try:
        tickets = await support_tickets.list_tickets(session)
    except Exception as exc:  # noqa: BLE001
        log.warning("Тикеты поддержки недоступны: %s", exc)
        return ('<div class="card bad">База поддержки недоступна: '
                f'{html.escape(str(exc))}</div>')
    if not tickets:
        return '<div class="card muted">Очередь поддержки пуста.</div>'
    rows = []
    for ticket in tickets:
        number = html.escape(str(ticket.get("number") or ticket.get("id")))
        rows.append(
            "<tr>"
            f'<td><a href="/support-tickets/{int(ticket["id"])}">{number}</a></td>'
            f"<td>{html.escape(str(ticket.get('subject') or 'Без темы')[:70])}</td>"
            f"<td>{_support_status_badge(str(ticket.get('status') or ''))}</td>"
            f"<td>{html.escape(str(ticket.get('priority') or ''))}</td>"
            f"<td>{_support_fmt(ticket.get('updated_at'))}</td>"
            "</tr>"
        )
    return (
        _clearance_banner(
            session.role,
            "ДЕЛА / ТИКЕТЫ ОПЕРАТИВНИКА",
            "Отдел Щ.И.Т. по работе с обращениями: протокол Г.И.Д.Р.А. — "
            "проверка сигналов, приоритеты и ответы заявителям.",
        )
        + '<div class="card"><table>'
        "<tr><th>№</th><th>Тема</th><th>Статус</th><th>Приоритет</th>"
        "<th>Обновлён</th></tr>"
        + "".join(rows)
        + "</table></div>"
    )


async def _support_detail_body(session, reference: str, message: str = "",
                               failed: str = "") -> str:
    from . import support_tickets

    await support_tickets.sync_role(session)
    try:
        data = await support_tickets.ticket_detail(session, reference)
    except Exception as exc:  # noqa: BLE001
        log.warning("Тикет %s недоступен: %s", reference, exc)
        return ('<div class="card bad">Тикет недоступен: '
                f'{html.escape(str(exc))}</div>')
    if data is None:
        return ('<div class="card bad">Тикет не найден или недостаточно прав.</div>'
                '<p><a href="/support-tickets">← К списку</a></p>')

    ticket = data.get("ticket", {})
    author = data.get("author") or {}
    assignee = data.get("assignee") or {}
    token = auth.csrf_token(session)
    tid = int(ticket["id"])

    header = (
        '<div class="grid">'
        f'<div class="card metric"><b>{html.escape(str(ticket.get("number") or ""))}</b>'
        "<span>тикет</span></div>"
        f'<div class="card metric"><b>{_support_status_badge(str(ticket.get("status") or ""))}</b>'
        "<span>статус</span></div>"
        f'<div class="card metric"><b>{html.escape(str(ticket.get("priority") or ""))}</b>'
        "<span>приоритет</span></div>"
        "</div>"
        f'<div class="card"><h3>{html.escape(str(ticket.get("subject") or "Без темы"))}</h3>'
        f'<p class="muted">Автор: @{html.escape(str(author.get("username") or author.get("external_id") or "?"))}'
        f' · Категория: {html.escape(str(ticket.get("category") or "—"))}'
        f' · Назначен: @{html.escape(str(assignee.get("username") or assignee.get("external_id") or "—"))}'
        f' · SLA: {_support_fmt(ticket.get("sla_due_at"))}</p></div>'
    )

    messages = []
    for row in data.get("messages", []):
        sender = row.get("sender") or {}
        name = html.escape(str(sender.get("username") or sender.get("external_id") or "система"))
        kind = str(row.get("kind") or "text")
        body = html.escape(str(row.get("body") or ""))
        if kind == "system":
            messages.append(
                f'<div class="msg system"><span class="muted">система · '
                f'{_support_fmt(row.get("created_at"))}</span><br>{body}</div>'
            )
        elif sender.get("role") in ("moderator", "admin", "superadmin"):
            messages.append(
                f'<div class="msg system"><span class="muted">система · '
                f'{_support_fmt(row.get("created_at"))}</span><br>{body}</div>'
            )
        else:
            attachment = ""
            if row.get("attachment_name"):
                attachment = " · 📎 " + html.escape(str(row.get("attachment_name")))
            messages.append(
                f'<div class="msg"><b>{name}</b> <span class="muted">· '
                f'{_support_fmt(row.get("created_at"))}{attachment}</span>'
                f"<br>{body}</div>"
            )

    notice = f'<p class="ok">{html.escape(message)}</p>' if message else ""
    error = f'<p class="bad">{html.escape(failed)}</p>' if failed else ""

    closed = ticket.get("status") == "closed"
    reply_form = ""
    if not closed:
        reply_form = (
            '<div class="card"><h3>Системный ответ</h3>'
            '<p class="muted">Ответ уходит в чат поддержки от имени системы.</p>'
            f'<form method="post" action="/support-tickets/{tid}/reply">'
            f'<input type="hidden" name="csrf" value="{token}">'
            '<textarea name="text" rows="4" style="width:100%" required>'
            "</textarea><br>"
            '<button type="submit">Отправить системный ответ</button></form>'
            f'<form method="post" action="/support-tickets/{tid}/close" '
            'style="display:inline;margin-top:8px">'
            f'<input type="hidden" name="csrf" value="{token}">'
            '<button type="submit" class="danger">Закрыть тикет</button></form>'
            f'<form method="post" action="/support-tickets/{tid}/priority" '
            'style="display:inline;margin-top:8px">'
            f'<input type="hidden" name="csrf" value="{token}">'
            '<select name="priority">'
            '<option value="low">low</option>'
            '<option value="normal" selected>normal</option>'
            '<option value="high">high</option>'
            '</select>'
            '<button type="submit">Приоритет</button></form></div>'
        )

    return (
        _clearance_banner(
            session.role,
            "ДЕЛО ОПЕРАТИВНИКА № "
            + html.escape(str(ticket.get("number") or tid)),
            "Отдел Щ.И.Т.: переписка по обращению и протокол Г.И.Д.Р.А. "
            "по проверке сигнала. Флаг подозрительного контента выставляется "
            "приоритетом и ответом оперативника.",
        )
        + '<p><a href="/support-tickets">← К списку</a></p>'
        + header + notice + error
        + '<div class="card"><h3>Переписка</h3>'
        + ("".join(messages) if messages else '<p class="muted">Сообщений нет.</p>')
        + "</div>"
        + reply_form
    )


def _features_body(session, message: str = "", failed: str = "") -> str:
    """Возможности с переключателями.

    До 4.9.1 панель их только показывала, а подпись объясняла это тем, что
    «критичные переключатели остаются за подтверждённым каналом». Довод
    не выдержал проверки: вход в панель — тот же Telegram Login, та же
    учётная запись и та же роль, что в боте. Разница была не в надёжности,
    а в том, что форм у панели тогда не было вовсе.

    Права те же, что в боте: переключает только суперадминистратор.
    """
    token = auth.csrf_token(session)
    editable = roles.is_superadmin(session.role)

    rows = []
    for group, items in features.by_group().items():
        rows.append(f'<tr><th colspan="3">{html.escape(group)}</th></tr>')
        for flag in items:
            on = features.enabled(flag.key)
            state = (
                '<span class="muted">всегда включено</span>' if flag.locked
                else ('<span class="ok">включено</span>' if on
                      else '<span class="muted">выключено</span>')
            )
            action = ""
            if editable and not flag.locked:
                action = (
                    '<form method="post" action="/features/toggle">'
                    f'<input type="hidden" name="csrf" value="{token}">'
                    f'<input type="hidden" name="key" value="{html.escape(flag.key)}">'
                    f'<button class="ghost" type="submit">'
                    f'{"выключить" if on else "включить"}</button></form>'
                )
            since = (f' <span class="muted">с {html.escape(flag.since)}</span>'
                     if flag.since else "")
            rows.append(
                f"<tr><td>{html.escape(flag.title)}{since}<br>"
                f'<span class="muted">{html.escape(flag.description)}</span></td>'
                f"<td>{state}</td>"
                f'<td style="text-align:right;width:1%">{action}</td></tr>'
            )

    note = (
        '<div class="card muted">Переключать может суперадминистратор — '
        "здесь и в боте, командой /features. Удобнее по темам, вместе со "
        'значениями: раздел <a href="/settings">Настройки</a>. Режим обслуживания '
        "останавливает рассылку оповещений: включайте его понимая это.</div>"
        if editable else
        '<div class="card muted">Переключение доступно '
        "суперадминистратору.</div>"
    )
    parts = [
        _note("ok", message),
        _note("bad", failed),
        _clearance_banner(
            session.role,
            "ПРОЕКТ: ИНСАЙТ — УПРАВЛЕНИЕ ВОЗМОЖНОСТЯМИ",
            "Директорат Щ.И.Т. регистрирует флаги и протоколы: что включено "
            "в этой ветке Мультивселенной, а что остаётся в архиве.",
        ),
        f'<div class="card"><table>{"".join(rows)}</table></div>',
        note,
    ]
    return "".join(parts)


def _audit_body() -> str:
    from . import audit

    rows = "".join(
        f"<tr><td>{html.escape(item.when)}</td>"
        f"<td><code>{html.escape(item.actor)}</code></td>"
        f"<td>{html.escape(item.action)}</td>"
        f"<td>{html.escape(item.detail)}</td></tr>"
        for item in audit.recent(120)
    )
    return (
        '<div class="card">'
        '<h2>ЦЕНТР АУДИТА Г.И.Д.Р.А.</h2>'
        '<p class="muted">◇ СОВЕТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА 7 · '
        "ПРОТОКОЛ ЗИМНИЙ СОЛДАТ · КОД_17: ПОДТВЕРЖДЁН · "
        "ТЕРМИНАЛ ЗОЛЫ // ПРОЕКТ ИНСАЙТ · "
        "МУЛЬТИВСЕЛЕННАЯ: ВЕТКА #6.1.14 / КОНТРОЛЬ ВЕТОК (TVA) · "
        "АКТИВАЦИЯ H.Y.D.R.A. ПРОТОКОЛИРУЕТСЯ, СЕКРЕТНЫЙ КАНАЛ / "
        "АССИМИЛЯЦИЯ ОТКЛЮЧЕНА</p>"
        '<table><tr><th>Время</th><th>Кто</th>'
        f"<th>Действие</th><th>Подробности</th></tr>"
        f"{rows or '<tr><td colspan=4 class=muted>записей нет</td></tr>'}</table></div>"
    )


# --------------------------------------------------------------------------
#  Сервер
# --------------------------------------------------------------------------

async def create_app() -> Any:
    """Собирает приложение. Импорт aiohttp внутри — панель необязательна."""
    from aiohttp import web
    from . import audit

    application = web.Application()
    bot_username = {"value": ""}

    async def resolve_username(_app) -> None:
        try:
            from ..tg import bot

            me = await bot.get_me()
            bot_username["value"] = me.username or ""
        except Exception:  # noqa: BLE001
            log.warning("Имя бота для виджета входа не определено")

    application.on_startup.append(resolve_username)

    def current_session(request):
        return auth.session_by_token(request.cookies.get(auth.SESSION_COOKIE, ""))

    def guard(handler, minimum: str = "moderator"):
        """Доступ к странице. Роль проверяется на каждом запросе, а не при входе."""
        async def wrapper(request):
            session = current_session(request)
            if session is None:
                raise web.HTTPFound("/login")
            if not roles.at_least(session.role, minimum):
                audit.record(session.user_key, "отказ в доступе", request.path)
                raise web.HTTPFound("/")
            return await handler(request, session)
        return wrapper

    def admin_only(handler):
        return guard(handler, "admin")

    def owner_only(handler):
        return guard(handler, "superadmin")

    async def login(request):
        # Адрес берём из настроек сократителя: он же и есть внешний адрес
        # панели, если сертификат выдавался установщиком. Так подсказка
        # показывает конкретный адрес, а не «ваш-домен».
        from .. import shortener

        public = shortener.base_url()
        if not public:
            host = request.headers.get("Host", "")
            if host and not host.replace(".", "").replace(":", "").isdigit():
                scheme = request.headers.get("X-Forwarded-Proto", "https")
                public = f"{scheme}://{host}"

        return web.Response(
            text=_login_page(
                bot_username["value"], request.query.get("error", ""), public
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    def _redirect_for_role(role: str) -> str:
        """Стартовая страница по роли: у каждой своя точка входа."""
        if roles.at_least(role, "superadmin"):
            return "/settings"
        if roles.at_least(role, "admin"):
            return "/users"
        if roles.at_least(role, "moderator"):
            return "/sources"
        return "/profile"

    async def authenticate(request):
        data = dict(request.query)
        # Заголовку верим только когда панель заведомо стоит за обратным
        # прокси (WEB_HTTPS=1). Иначе его пишет кто угодно: ротацией
        # значения обходился лимит попыток, а чужим адресом можно было
        # закрыть вход конкретному человеку на десять минут.
        if config.WEB_HTTPS:
            address = request.headers.get("X-Forwarded-For",
                                          request.remote or "").split(",")[0].strip()
        else:
            address = request.remote or ""

        def role_lookup(key: str) -> str:
            user = storage.get_user(key)
            return user.get("role", "") if user else ""

        session, reason = auth.authenticate(
            data, config.BOT_TOKEN, role_lookup, address
        )
        if session is None:
            audit.record("—", "неудачный вход", reason)
            raise web.HTTPFound(f"/login?error={reason}")

        audit.record(session.user_key, "вход в панель", session.role)
        response = web.HTTPFound(_redirect_for_role(session.role))
        response.set_cookie(
            auth.SESSION_COOKIE, session.token,
            max_age=auth.SESSION_TTL, httponly=True, samesite="Lax",
            secure=config.WEB_HTTPS,
        )
        raise response

    async def authenticate_code(request):
        """Вход по одноразовому коду, выданному ботом по /panel (5.7)."""
        form = await request.post()
        if config.WEB_HTTPS:
            address = request.headers.get("X-Forwarded-For",
                                          request.remote or "").split(",")[0].strip()
        else:
            address = request.remote or ""

        def role_lookup(key: str) -> str:
            user = storage.get_user(key)
            return user.get("role", "") if user else ""

        session, reason = auth.authenticate_code(str(form.get("code") or ""),
                                                 role_lookup, address)
        if session is None:
            audit.record("—", "неудачный вход по коду", reason)
            raise web.HTTPFound(f"/login?error={reason}")
        audit.record(session.user_key, "вход в панель по коду", session.role)
        response = web.HTTPFound(_redirect_for_role(session.role))
        response.set_cookie(
            auth.SESSION_COOKIE, session.token,
            max_age=auth.SESSION_TTL, httponly=True, samesite="Lax",
            secure=config.WEB_HTTPS,
        )
        raise response

    async def logout(request):
        token = request.cookies.get(auth.SESSION_COOKIE, "")
        session = auth.session_by_token(token)
        if session is not None:
            audit.record(session.user_key, "выход из панели", "")
        auth.drop_session(token)
        response = web.HTTPFound("/login")
        response.del_cookie(auth.SESSION_COOKIE)
        raise response

    # ============================================================
    # PUBLIC PAGES (no auth required)
    # ============================================================

    async def landing_page(request, page: str = "home"):
        """Public landing page with Hero, Features, TG Login Widget, etc."""
        from .. import github_releases, secrets as secrets_module

        public = (secrets_module.get("WEB_PUBLIC_URL") or "").strip().rstrip("/")
        if not public:
            # Host из запроса подставлять нельзя: заголовок клиентский,
            # он позволяет подменить адрес авторизации Telegram Login Widget
            # и увести пользователя на чужой домен.
            public = ""

        versions = await github_releases.load_versions()
        content = await landing.load_content()
        html_content = landing.render_landing_page(
            bot_username["value"], public, content, versions, page=page,
        )
        return web.Response(text=html_content, content_type="text/html",
            headers=_security_headers()
        )

    def wants_fallback(request) -> bool:
        """Резервная серверная страница без JavaScript: ?fallback=1."""
        return request.rel_url.query.get("fallback", "").lower() in ("1", "true", "yes")

    async def privacy_page(request):
        """Лендинг политики; без JS — статичный HTML для модерации Platega."""
        if wants_fallback(request):
            return web.Response(text=public_pages.render_privacy_page(), content_type="text/html",
                headers=_security_headers()
            )
        return await landing_page(request, "privacy")

    async def terms_page(request):
        """Лендинг соглашения; без JS — статичный HTML для модерации Platega."""
        if wants_fallback(request):
            return web.Response(text=public_pages.render_terms_page(), content_type="text/html",
                headers=_security_headers()
            )
        return await landing_page(request, "terms")

    async def support_page(request):
        """Support page — SPA-оболочка лендинга (React Router)."""
        return await landing_page(request)

    async def pricing_page(request):
        """Pricing page — SPA-оболочка лендинга (React Router)."""
        return await landing_page(request)

    async def downloads_page(request):
        """Downloads page — SPA-оболочка лендинга (React Router)."""
        return await landing_page(request)

    async def projects_page(request):
        """Projects page — SPA-оболочка лендинга (React Router)."""
        return await landing_page(request)

    @guard
    async def overview(_request, session):
        role_title = roles.title(session.role)
        shield_banner = (
            '<div class="card">'
            '<h3>СВОДКА Щ.И.Т. <span class="badge ok">ПРОТОКОЛ НАБЛЮДЕНИЯ АКТИВЕН</span></h3>'
            '<p class="muted shi-note">ХЕЛИКЕРЬЕР: НА СВЯЗИ · КВАДЖЕТ-КАНАЛ · '
            f'УРОВЕНЬ ДОПУСКА: {html.escape(role_title)}</p>'
            '</div>'
        )
        return web.Response(
            text=_layout("Обзор", shield_banner + _overview_body(),
                         "home", role_title, session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    # Личный кабинет доступен обычному пользователю (роль «user»), а не
    # только модераторам: это его стартовая страница после входа.
    async def profile_page(request, session):
        user = storage.get_user(session.user_key) or {}
        return web.Response(
            text=_layout("Личный кабинет · ДОСЬЕ АГЕНТА",
                         _profile_body(user, session,
                                       request.query.get("ok", ""),
                                       request.query.get("err", "")),
                         "profile", roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def profile_loc_add(request):
        """Добавление локации по адресу из личного кабинета."""
        from .. import geocode

        session, data = await _guarded_form(request, "user")
        user = storage.get_user(session.user_key) or {}
        if config.MAX_LOCATIONS and len(user.get("locs") or []) >= config.MAX_LOCATIONS:
            raise web.HTTPFound(f"/profile?err=" + quote(
                f"Достигнут лимит локаций ({config.MAX_LOCATIONS})"))
        address = str(data.get("address", "")).strip()
        if len(address) < 3:
            raise web.HTTPFound("/profile?err=" + quote("Слишком короткий адрес"))
        import aiohttp

        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=25),
            headers={"User-Agent": config.USER_AGENT},
        ) as http:
            found = await geocode.forward(http, address, config.DEFAULT_CITY)
        if not found:
            raise web.HTTPFound("/profile?err=" + quote("Адрес не найден"))
        pick = found[0]
        location = storage.new_location(
            pick["name"], pick["lat"], pick["lon"],
            street=pick["street"], house=pick["house"],
            city=pick["city"], district=pick["district"], region=pick["region"],
        )
        user["locs"].append(location)
        await storage.save(session.user_key)
        audit.record(session.user_key, "локация добавлена", pick["name"])
        raise web.HTTPFound("/profile?ok=" + quote("КВАДЖЕТ-КАНАЛ: локация добавлена: " + pick['name']))

    async def profile_loc_remove(request):
        session, data = await _guarded_form(request, "user")
        loc_id = str(data.get("loc_id", ""))
        if storage.remove_location(session.user_key, loc_id):
            await storage.save(session.user_key)
            audit.record(session.user_key, "локация удалена", loc_id)
            raise web.HTTPFound("/profile?ok=" + quote("КАРТА ЛОКАЦИЙ: локация удалена"))
        raise web.HTTPFound("/profile?err=" + quote("Локация не найдена"))

    async def profile_suggest(request):
        """Предложение источника из личного кабинета (в очередь модерации)."""
        from .. import sourceedit as se

        session, data = await _guarded_form(request, "user")
        if not features.enabled("digest_suggestions"):
            raise web.HTTPFound("/profile?err=" + quote("Приём предложений закрыт"))
        channel = se.normalize_channel(str(data.get("value", "")))
        if not se.valid(se.TELEGRAM, channel):
            raise web.HTTPFound("/profile?err=" + quote("Некорректный юзернейм канала"))
        if channel in storage.channels() or channel in storage.pending():
            raise web.HTTPFound("/profile?err=" + quote("Источник уже в базе или в очереди"))
        storage.pending().append(channel)
        await storage.save()
        audit.record(session.user_key, "предложен источник", channel)
        raise web.HTTPFound("/profile?ok=" + quote(
            "ПРОВЕРКА Г.И.Д.Р.А.: ИСТОЧНИК ЧИСТ. Канал @" + channel + " отправлен модераторам"))

    async def profile_trial(request):
        """Пробный период подписки из личного кабинета."""
        from .. import subscription

        session, data = await _guarded_form(request, "user")
        user = storage.get_user(session.user_key) or {}
        if not subscription.start_trial(user):
            raise web.HTTPFound("/profile?err=" + quote(
                "Пробный период уже был или подписка активна"))
        await storage.save(session.user_key)
        audit.record(session.user_key, "пробный период начат", "")
        raise web.HTTPFound("/profile?ok=" + quote(
            f"АРХИВ ВЕТОК: ПРОБНАЯ ВЕТКА — пробный период на "
            f"{subscription.TRIAL_DAYS} дней включён"))

    @guard
    async def users_page(request, session):
        banner = _clearance_banner(
            session.role,
            "ДИРЕКТОРАТ Щ.И.Т." if roles.is_admin(session.role)
            else "ОТДЕЛ НАБЛЮДЕНИЯ Щ.И.Т.",
            "Личные досье и уровни допуска агентов.",
        )
        return web.Response(
            text=_layout("Пользователи",
                         banner + _users_body(session,
                                              request.query.get("ok", ""),
                                              request.query.get("err", "")),
                         "users",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    @guard
    async def sources_page(request, session):
        return web.Response(
            text=_layout(
                "Источники",
                _clearance_banner(
                    session.role,
                    "ДОСЬЕ ИСТОЧНИКОВ",
                    "ПРОТОКОЛ Г.И.Д.Р.А.: ПРОВЕРКА СИГНАЛОВ и ведение реестра.",
                ) + _sources_body(session,
                                  request.query.get("ok", ""),
                                  request.query.get("err", "")),
                "sources", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    @owner_only
    async def keys_page(request, session):
        return web.Response(
            text=_layout(
                "Ключи",
                _clearance_banner(
                    session.role,
                    "АГЕНТЫ И КЛЮЧИ ДОСТУПА",
                    "ДОСЬЕ АГЕНТОВ Щ.И.Т.: шифры узлов и сервисов, только запись.",
                ) + _keys_body(session,
                               request.query.get("ok", ""),
                               request.query.get("err", "")),
                "keys", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    @owner_only
    async def files_page(request, session):
        return web.Response(
            text=_layout(
                "Файлы",
                _files_body(session,
                            request.query.get("ok", ""),
                            request.query.get("err", "")),
                "files", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def files_remove(request):
        from .. import filedrop

        session, data = await _guarded_form(request, "superadmin")
        token = str(data.get("token", ""))
        if filedrop.remove(token):
            audit.record(session.user_key, "ссылка на файл отключена", token[:8])
            raise web.HTTPFound("/files?ok=" + quote("Ссылка отключена, файл удалён"))
        raise web.HTTPFound("/files?err=" + quote("Такой ссылки уже нет"))

    @admin_only
    async def links_page(request, session):
        return web.Response(
            text=_layout(
                "Ссылки",
                _clearance_banner(
                    session.role,
                    "АРХИВ МУЛЬТИВСЕЛЕННОЙ / ВЕРСИЙ",
                    "СИГНАЛЫ МУЛЬТИВСЕЛЕННОЙ (ветки): сокращённые каналы "
                    "и переходы по ним.",
                ) + await _links_body(session,
                                      request.query.get("ok", ""),
                                      request.query.get("err", "")),
                "links", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def links_remove(request):
        from ..db import repo

        session, data = await _guarded_form(request, "admin")
        code = str(data.get("code", ""))
        try:
            removed = await repo.remove_short_link(code)
        except Exception:  # noqa: BLE001
            log.exception("Удаление ссылки не удалось")
            raise web.HTTPFound("/links?err=" + quote("Не удалось удалить — журнал"))
        if removed:
            audit.record(session.user_key, "короткая ссылка удалена", code)
            raise web.HTTPFound("/links?ok=" + quote(f"Ссылка {code} удалена"))
        raise web.HTTPFound("/links?err=" + quote("Такой ссылки уже нет"))

    async def links_clear(request):
        from ..db import repo

        session, data = await _guarded_form(request, "admin")
        try:
            removed = await repo.clear_short_links()
        except Exception:  # noqa: BLE001
            log.exception("Очистка ссылок не удалась")
            raise web.HTTPFound("/links?err=" + quote("Не удалось очистить — журнал"))
        audit.record(session.user_key, "короткие ссылки очищены", f"штук: {removed}")
        raise web.HTTPFound("/links?ok=" + quote(f"Удалено ссылок: {removed}"))

    async def aistar_activate(request):
        from .. import ops

        session, data = await _guarded_form(request, "superadmin")
        code = str(data.get("code", "")).strip() or secrets_module.get("AI_STAR_ACCESS_CODE")
        result = await ops.aistar_activate(code)
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        audit.record(session.user_key, "подписка AI Star активирована", "aistar")
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    async def aistar_key(request):
        from .. import ops

        session, data = await _guarded_form(request, "superadmin")
        token = str(data.get("key", "")).strip() or secrets_module.get("AI_STAR_API_KEY")
        result = await ops.aistar_key(token)
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        audit.record(session.user_key, "ключ AI Star сохранён", "aistar")
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    async def aistar_check(request):
        from .. import ops

        _session, _data = await _guarded_form(request, "moderator")
        result = await ops.aistar_check()
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    async def aistar_models(request):
        from .. import ops

        _session, _data = await _guarded_form(request, "moderator")
        result = await ops.aistar_models(refresh=True)
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    async def aistar_select(request):
        from .. import ops

        _session, data = await _guarded_form(request, "moderator")
        model = str(data.get("model", ""))
        result = await ops.aistar_select(model)
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        audit.record(_session.user_key, "агент AI Star выбран", result.extra)
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    @guard
    async def agents_page(request, session):
        return web.Response(
            text=_layout(
                "Агенты",
                _clearance_banner(
                    session.role,
                    "АГЕНТЫ И КЛЮЧИ ДОСТУПА",
                    "Досье агентов Щ.И.Т. и встроенных провайдеров модели.",
                ) + await _agents_body(session,
                                       request.query.get("ok", ""),
                                       request.query.get("err", "")),
                "agents", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def agents_save(request):
        from .. import ops

        session, data = await _guarded_form(request, "superadmin")
        result = await ops.agent_save(data)
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        audit.record(session.user_key, "свой агент сохранён", f"слот {result.extra}")
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    async def agents_model(request):
        from .. import ops

        session, data = await _guarded_form(request, "superadmin")
        result = await ops.agent_model(str(data.get("provider", "")), str(data.get("model", "")))
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        audit.record(session.user_key, "модель провайдера изменена", result.extra)
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    async def agents_remove(request):
        from .. import ops

        session, data = await _guarded_form(request, "superadmin")
        result = await ops.agent_remove(str(data.get("slot", "")))
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        audit.record(session.user_key, "свой агент удалён", f"слот {result.extra}")
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    async def agents_config(request):
        from .. import ops

        session, data = await _guarded_form(request, "superadmin")
        values = {k: v for k, v in data.items() if k != "csrf"}
        result = await ops.agent_config(values)
        if not result.ok:
            raise web.HTTPFound("/agents?err=" + quote(result.message))
        audit.record(session.user_key, "настройки агентов обновлены", result.extra)
        raise web.HTTPFound("/agents?ok=" + quote(result.message))

    async def _guarded_form(request, minimum: str):
        """Общая часть записи: сессия, роль, токен формы.

        Возвращает (сессия, поля) либо бросает перенаправление. Проверки
        собраны в одном месте намеренно: пропустить одну из них в новом
        обработчике — самый лёгкий способ открыть панель наружу.
        """
        session = current_session(request)
        if session is None:
            raise web.HTTPFound("/login")
        if not roles.at_least(session.role, minimum):
            audit.record(session.user_key, "отказ в доступе", request.path)
            raise web.HTTPFound("/")
        data = await request.post()
        if not auth.csrf_valid(session, data.get("csrf", "")):
            audit.record(session.user_key, "форма отклонена", request.path)
            parent = _PARENT_PAGE.get(request.path.strip("/"))
            # POST-маршруты (/site/{page}, /api/* и др.) не имеют записи в
            # _PARENT_PAGE: редирект на сам POST-путь дал бы браузеру 405
            # вместо страницы с сообщением. Возвращаем на главную, где баннер
            # с ошибкой виден и откуда есть ссылки на все разделы.
            target = parent[1] if parent else "/"
            raise web.HTTPFound(target + "?err=Форма устарела, откройте страницу заново "
                                "(СОВЕТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА 7: КОД_17 не подтверждён)")
        return session, data

    async def sources_add(request):
        from .. import sourceedit as se

        session, data = await _guarded_form(request, "superadmin")
        kind = str(data.get("kind", ""))
        if kind not in se.KINDS:
            raise web.HTTPFound("/sources?err=Неизвестный вид источника")

        added, skipped = se.add(kind, str(data.get("value", "")))
        if added:
            await storage.save()
            audit.record(session.user_key, "источники добавлены",
                         f"{kind}: {', '.join(added)}")
        parts = []
        if added:
            parts.append("Добавлено: " + ", ".join(added))
        if skipped:
            # Молчать про пропущенные нельзя: человек видит «добавлено 0»
            # и не понимает, ошибся он или источник уже был.
            parts.append("Пропущено (неверный формат или уже есть): "
                         + ", ".join(skipped))
        key = "ok" if added else "err"
        raise web.HTTPFound(f"/sources?{key}=" + quote("; ".join(parts) or "Ничего не добавлено"))

    async def sources_remove(request):
        from .. import sourceedit as se

        session, data = await _guarded_form(request, "superadmin")
        kind = str(data.get("kind", ""))
        value = str(data.get("value", ""))
        if se.remove(kind, value):
            await storage.save()
            audit.record(session.user_key, "источник удалён", f"{kind}: {value}")
            raise web.HTTPFound("/sources?ok=" + quote(f"Удалён: {value}"))
        raise web.HTTPFound("/sources?err=" + quote("Такого источника нет"))

    async def download_drop(request):
        """Отдаёт крупный файл по ссылке из бота.

        Без входа в панель намеренно: ссылку человек открывает в браузере
        или качалкой, где сессии Telegram нет и быть не может. Защита —
        в непредсказуемом имени и в сроке жизни: ссылку выдаёт бот лично
        тому, кто с ним разговаривает.
        """
        from .. import filedrop

        drop = filedrop.find(request.match_info.get("token", ""))
        if drop is None:
            raise web.HTTPNotFound(
                text="Файл не найден или срок ссылки истёк.",
                content_type="text/plain",
            )
        filedrop.note_download(drop.token)
        log.info("Файл отдан по ссылке: %s (%.1f МБ)", drop.name, drop.size_mb)
        return web.FileResponse(
            drop.path,
            headers={
                **_security_headers(csp=False),
                # Имя из токена, а не из адреса: адрес человек может
                # обрезать, а имя файла должно остаться узнаваемым.
                "Content-Disposition":
                    f'attachment; filename="{drop.token}"; '
                    f"filename*=UTF-8''{quote(drop.name)}",
            },
        )

    async def keys_set(request):
        session, data = await _guarded_form(request, "superadmin")
        key = str(data.get("key", ""))
        back = str(data.get("back", "")) or "/keys"
        if back not in ("/keys", "/vpn", "/subscriptions") and not back.startswith("/settings"):
            back = "/keys"
        if back.startswith("//") or "?" in back or "\\" in back:
            back = "/keys"
        if key not in secrets_module.BY_KEY:
            raise web.HTTPFound(back + "?err=" + quote("Неизвестный ключ"))

        value = str(data.get("value", "")).strip()
        setting = secrets_module.BY_KEY[key]
        value = secrets_module.normalize_value(setting, value)
        problem = secrets_module.check_value(setting, value) or _validate_setting(key, value)
        if problem:
            raise web.HTTPFound(back + "?err=" + quote(problem))
        if not secrets_module.write(key, value):
            raise web.HTTPFound(back + "?err=" + quote(
                "Записать не удалось — проверьте права на .env"))

        # В журнал уходит имя ключа, но НИКОГДА значение: журнал панели
        # читается в самой панели, и записанный туда ключ свёл бы на нет
        # то, ради чего значения скрыты.
        audit.record(session.user_key,
                     "ключ очищен" if not value else "ключ изменён", key)
        done = "очищен" if not value else "сохранён"
        raise web.HTTPFound(back + "?ok=" + quote(f"{key} {done}"))

    @admin_only
    async def events_page(_request, session):
        body = await _events_body(session.role)
        return web.Response(
            text=_layout("События", body, "events", roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    def support_guard(handler):
        """Доступ к тикетам: модератор и выше + слой поддержки сконфигурирован."""
        from . import support_tickets

        async def wrapper(request):
            session = current_session(request)
            if session is None:
                raise web.HTTPFound("/login")
            if not support_tickets.can_moderate(session) or not support_tickets.available():
                audit.record(session.user_key, "отказ в доступе", request.path)
                raise web.HTTPFound("/")
            return await handler(request, session)
        return wrapper

    @support_guard
    async def support_tickets_page(_request, session):
        body = (
            _clearance_banner(
                session.role,
                "ДЕЛА / ТИКЕТЫ ОПЕРАТИВНИКА",
                "Отдел Щ.И.Т.: очередь обращений и ПРОТОКОЛ Г.И.Д.Р.А.: ПРОВЕРКА СИГНАЛОВ.",
            )
            + await _support_list_body(session)
        )
        return web.Response(
            text=_layout("Поддержка · КАНАЛ СВЯЗИ С Щ.И.Т.", body, "support_tickets",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    @support_guard
    async def support_ticket_page(request, session):
        reference = request.match_info.get("ticket_id", "")
        body = (
            _clearance_banner(
                session.role,
                "ДЕЛО ОПЕРАТИВНИКА № " + html.escape(str(reference)),
                "ОПЕРАТИВНИК НА ЛИНИИ · Отдел Щ.И.Т.: ответы, приоритеты "
                "и закрытие дела по протоколу Г.И.Д.Р.А.",
            )
            + await _support_detail_body(
                session, reference,
                request.query.get("ok", ""), request.query.get("err", ""))
        )
        return web.Response(
            text=_layout("ДЕЛО ОПЕРАТИВНИКА", body,
                         "support_tickets",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def support_reply(request):
        from . import support_tickets

        session, data = await _guarded_form(request, "moderator")
        reference = request.match_info.get("ticket_id", "")
        ok, message = await support_tickets.reply(session, reference, str(data.get("text", "")))
        audit.record(session.user_key, "ответ в тикете", reference)
        target = f"/support-tickets/{quote(reference)}"
        raise web.HTTPFound(target + ("?ok=" if ok else "?err=") + quote(message))

    async def support_close(request):
        from . import support_tickets

        session, data = await _guarded_form(request, "moderator")
        reference = request.match_info.get("ticket_id", "")
        ok, message = await support_tickets.close_ticket(session, reference)
        audit.record(session.user_key, "тикет закрыт", reference)
        raise web.HTTPFound(f"/support-tickets/{quote(reference)}"
                            + ("?ok=" if ok else "?err=") + quote(message))

    async def support_priority(request):
        from . import support_tickets

        session, data = await _guarded_form(request, "moderator")
        reference = request.match_info.get("ticket_id", "")
        ok, message = await support_tickets.set_priority(
            session, reference, str(data.get("priority", "normal")))
        audit.record(session.user_key, "приоритет тикета", reference)
        raise web.HTTPFound(f"/support-tickets/{quote(reference)}"
                            + ("?ok=" if ok else "?err=") + quote(message))

    @owner_only
    async def partners_page(request, session):
        body = await _partners_body(session,
                                    request.query.get("ok", ""),
                                    request.query.get("err", ""))
        return web.Response(
            text=_layout("Партнёры · СОЮЗНИКИ Щ.И.Т.", body, "partners",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def partners_save(request):
        from .. import ops

        session, data = await _guarded_form(request, "superadmin")
        result = await ops.partner_save(data)
        if not result.ok:
            raise web.HTTPFound("/partners?err=" + quote(result.message))
        kind, _, slug = result.extra.partition(":")
        audit.record(session.user_key,
                     "партнёр изменён" if kind == "changed" else "партнёр добавлен", slug)
        raise web.HTTPFound("/partners?ok=" + quote(result.message))

    async def partners_remove(request):
        from .. import ops

        session, data = await _guarded_form(request, "superadmin")
        result = await ops.partner_remove(str(data.get("slug", "")))
        if not result.ok:
            raise web.HTTPFound("/partners?err=" + quote(result.message))
        audit.record(session.user_key, "партнёр удалён", result.extra)
        raise web.HTTPFound("/partners?ok=" + quote(result.message))

    @owner_only
    async def partners_export(request, _session):
        """Выгрузка кодов файлом. Отдаём то же, что и бот, — код и дату."""
        from .. import promo

        slug = request.query.get("slug", "")
        if not slug or len(slug) > 32:
            raise web.HTTPBadRequest(text="Не указан проект")
        rows = await promo.export_for_partner(slug)
        payload = promo.render_csv(rows)
        return web.Response(
            body=payload.encode("utf-8"),
            content_type="text/csv",
            headers={
                **_security_headers(csp=False),
                # slug приходит из адреса: кавычка в нём разорвала бы
                # заголовок, поэтому оставляем только безопасные знаки.
                "Content-Disposition":
                    f'attachment; filename="promo-{_safe_slug(slug)}.csv"',
            },
        )

    @owner_only
    async def features_page(request, session):
        return web.Response(
            text=_layout(
                "ПРОЕКТ: ИНСАЙТ — УПРАВЛЕНИЕ ВОЗМОЖНОСТЯМИ",
                _features_body(session,
                               request.query.get("ok", ""),
                               request.query.get("err", "")),
                "features", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def features_toggle(request):
        from ..db import repo as feature_repo

        session, data = await _guarded_form(request, "superadmin")
        key = str(data.get("key", ""))
        flag = features.resolve(key)
        if flag is None:
            raise web.HTTPFound("/features?err=" + quote("Неизвестная возможность"))
        if flag.locked:
            raise web.HTTPFound("/features?err=" + quote(
                "Это ядро системы, выключить нельзя"))

        value = not features.enabled(flag.key)
        features.set_local(flag.key, value)
        await feature_repo.set_feature(flag.key, value, session.user_key)
        audit.record(session.user_key,
                     "возможность включена" if value else "возможность выключена",
                     flag.key)
        # Возврат туда, откуда включали: тумблер доступен не только
        # со страницы возможностей, и выбрасывать человека в другой
        # раздел — значит заставлять его искать дорогу обратно.
        back = str(data.get("back", "")) or "/features"
        if not back.startswith("/") or back.startswith("//") or "\\" in back or "?" in back:
            back = "/features"
        raise web.HTTPFound(back + "?ok=" + quote(
            f"{flag.title}: {'включено' if value else 'выключено'}"))

    async def user_time(request):
        """Часовой пояс и время погоды у конкретного человека.

        Города пользователей в разных поясах, и «погода в 8:00» без пояса
        означает восемь утра у сервера. В боте это правит сам человек;
        администрации оно нужно, когда правит не он — по просьбе или
        при разборе «почему пришло ночью».
        """
        from .. import timezones

        session, data = await _guarded_form(request, "moderator")
        key = str(data.get("user", ""))
        target = storage.get_user(key)
        if target is None:
            raise web.HTTPFound("/users?err=" + quote("Пользователь не найден"))

        # В боте эта же правка закрыта can_edit_user, а здесь проверки
        # не было: модератор менял пояс и время погоды суперадминистратору.
        # Панель повторяет права бота, а не расширяет их.
        if not roles.can_edit_user(session.role, target.get("role")):
            audit.record(session.user_key, "отказ в правке пользователя", key)
            raise web.HTTPFound("/users?err=" + quote("Недостаточно прав"))

        changed = []
        tz = str(data.get("tz", "")).strip()
        if tz:
            if timezones.parse(tz) is None:
                raise web.HTTPFound("/users?err=" + quote("Часовой пояс не разобран"))
            target["tz"] = tz
            changed.append("пояс")

        moment = str(data.get("weather_time", "")).strip()
        if moment:
            from ..quiet import parse_time

            if parse_time(moment) is None:
                raise web.HTTPFound("/users?err=" + quote(
                    "Время нужно в виде 08:00"))
            target["weather_time"] = moment
            target["weather_mode"] = "time"
            changed.append("время погоды")

        if not changed:
            raise web.HTTPFound("/users?err=" + quote("Нечего менять"))

        await storage.save()
        audit.record(session.user_key, "время пользователя изменено",
                     f"{key}: {', '.join(changed)}")
        raise web.HTTPFound("/users?ok=" + quote(
            f"Сохранено: {', '.join(changed)}"))


    @owner_only
    async def audit_page(_request, session):
        return web.Response(
            text=_layout("ЦЕНТР АУДИТА Г.И.Д.Р.А. // Журнал действий",
                         _audit_body(), "audit",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    @owner_only
    async def backup_page(_request, session):
        from . import backup as backup_module

        banner = _clearance_banner(
            session.role,
            "СКЛАД ДОСЬЕ (бэкапы)",
            "АРХИВ МУЛЬТИВСЕЛЕННОЙ / ВЕРСИЙ: снимки базы и настроек "
            "этой ветки Радара под контролем директората.",
        )
        return web.Response(
            text=_layout("СКЛАД ДОСЬЕ (бэкапы)",
                         banner + backup_module.body(auth.csrf_token(session)), "backup",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def backup_create(request):
        # Было GET: чужая страница редиректом заставляла панель собрать
        # архив (а в нём копия .env) и занять место на диске. Теперь это
        # POST с токеном формы, как остальные изменяющие действия.
        session, _data = await _guarded_form(request, "superadmin")
        from . import backup as backup_module

        path, error = await backup_module.create(f"панель:{session.user_key}")
        if error:
            audit.record(session.user_key, "копия не создана", error)
            raise web.HTTPFound("/backup?error=1")
        audit.record(session.user_key, "создана копия", path.name)
        raise web.HTTPFound("/backup")

    @owner_only
    async def backup_download(request, session):
        from . import backup as backup_module

        name = request.query.get("name", "")
        target = backup_module.find(name)
        if target is None:
            raise web.HTTPFound("/backup")
        audit.record(session.user_key, "скачана копия", name)
        return web.FileResponse(target, headers=_security_headers(csp=False))

    @owner_only
    async def maintenance_page(_request, session):
        return web.Response(
            text=_layout("АРХИВ МУЛЬТИВСЕЛЕННОЙ / ВЕРСИЙ",
                         _maintenance_body(session.role), "maintenance",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    @owner_only
    async def media_page(_request, session):
        return web.Response(
            text=_layout("ХЕЛИКЕРЬЕР: УЗЛЫ И РЕСУРСЫ · Плейлисты", _media_body(), "media",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    @owner_only
    async def update_page(request, session):
        from .. import updater

        busy = await updater.running()
        return web.Response(
            text=_layout(
                "ПЕРЕЗАПУСК ХЕЛИКЕРЬЕРА / ПЕРЕХОД В НОВУЮ ВЕТКУ МУЛЬТИВСЕЛЕННОЙ",
                _update_body(session, busy,
                             request.query.get("ok", ""),
                             request.query.get("err", "")),
                "update", roles.title(session.role), session.role,
                refresh=5 if busy else 0,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def update_start(request):
        from .. import updater

        session, _data = await _guarded_form(request, "superadmin")
        started, reason = await updater.start(f"панель:{session.user_key}")
        if not started:
            audit.record(session.user_key, "обновление не запущено", reason)
            raise web.HTTPFound("/update?err=" + quote(
                reason + " · ПЕРЕХОД В НОВУЮ ВЕТКУ МУЛЬТИВСЕЛЕННОЙ ОТКЛОНЁН"))
        audit.record(session.user_key, "запущено обновление системы",
                     config.VERSION)
        raise web.HTTPFound("/update?ok=" + quote(
            "ПЕРЕЗАПУСК ХЕЛИКЕРЬЕРА НАЧАТ — ПЕРЕХОД В НОВУЮ ВЕТКУ "
            "МУЛЬТИВСЕЛЕННОЙ: КОД_17: ПОДТВЕРЖДЁН, шаги ниже"))

    @owner_only
    async def rustdesk_page(request, session):
        return web.Response(
            text=_layout(
                "ХЕЛИКЕРЬЕР: УЗЛЫ И РЕСУРСЫ · RustDesk",
                await _rustdesk_body(session,
                                     request.query.get("ok", ""),
                                     request.query.get("err", "")),
                "rustdesk", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def rustdesk_action(request):
        from .. import rustdesk

        session, data = await _guarded_form(request, "superadmin")
        action = data.get("action", "")
        ok, reason = await rustdesk.control(action)
        if not ok:
            audit.record(session.user_key, f"rustdesk {action} не выполнен", reason)
            raise web.HTTPFound("/rustdesk?err=" + quote(reason))
        audit.record(session.user_key, f"rustdesk {action}", "")
        raise web.HTTPFound("/rustdesk?ok=" + quote(f"{action}: готово"))

    @admin_only
    async def chats_page(request, session):
        return web.Response(
            text=_layout(
                "КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ" if roles.is_superadmin(session.role)
                else "КАНАЛ СВЯЗИ ГРУПП Щ.И.Т.",
                await _chats_body(session,
                                  request.query.get("ok", ""),
                                  request.query.get("err", "")),
                "chats", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def chats_toggle(request):
        from ..db import repo

        session, data = await _guarded_form(request, "admin")
        try:
            chat_id = int(str(data.get("chat", "")))
        except ValueError:
            raise web.HTTPFound("/chats?err=" + quote("Неизвестный чат · СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА"))

        row = await repo.chat_get(chat_id)
        if row is None:
            raise web.HTTPFound("/chats?err=" + quote("Чат не найден · КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ — канал не зарегистрирован"))
        value = not row["enabled"]
        await repo.chat_save(chat_id, enabled=value)
        audit.record(session.user_key,
                     "модерация включена" if value else "модерация выключена",
                     str(chat_id))
        raise web.HTTPFound("/chats?ok=" + quote(
            f"{chat_id}: модерация {'включена' if value else 'выключена'} · "
            "СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА"))

    @owner_only
    async def vpn_page(request, session):
        return web.Response(
            text=_layout(
                "VPN · ЗАЩИЩЁННЫЙ КАНАЛ Щ.И.Т. / ХЕЛИКЕРЬЕР-ТУННЕЛЬ",
                await _vpn_body(session,
                                request.query.get("ok", ""),
                                request.query.get("err", "")),
                "vpn", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def vpn_sales_mode(request):
        """Переключить внешний бот ↔ встроенная продажа. Только суперадминистратор."""
        from .. import vpnbot

        session, _data = await _guarded_form(request, "superadmin")
        ok, message = vpnbot.toggle(session.role)
        audit.record(session.user_key,
                     "режим продажи VPN изменён" if ok else "отказ в смене режима VPN",
                     vpnbot.mode())
        raise web.HTTPFound("/vpn?" + ("ok=" if ok else "err=") + quote(message))

    async def vpn_app_revoke(request):
        from .. import appapi

        session, data = await _guarded_form(request, "superadmin")
        uid = str(data.get("uid", ""))
        device_id = str(data.get("id", "")) or None
        count = await appapi.revoke(uid, device_id) if uid else 0
        # В журнал — чьё устройство, без токенов.
        audit.record(session.user_key, "устройство приложения отключено", uid)
        raise web.HTTPFound("/vpn?ok=" + quote(f"Отключено устройств: {count}"))

    @owner_only
    async def vpn_panels_page(request, session):
        from . import adminpages

        slot = request.query.get("slot", "")
        edit = int(slot) if slot.isdigit() else None
        body = (
            _clearance_banner(
                session.role,
                "КАНАЛЫ Щ.И.Т. / VPN-ПАНЕЛИ",
                "Директорат Щ.И.Т. держит узлы защищённых каналов: "
                "слоты панелей и проверка связи с ними.",
            )
            + await adminpages.panels_body(
                auth.csrf_token(session), request.query.get("ok", ""),
                request.query.get("err", ""), edit)
        )
        return web.Response(
            text=_layout("КАНАЛЫ Щ.И.Т. / VPN-ПАНЕЛИ", body, "vpn_panels",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers()
        )

    async def vpn_panels_save(request):
        from .. import vpnslots

        session, data = await _guarded_form(request, "superadmin")
        number = str(data.get("slot", ""))
        if not number.isdigit():
            raise web.HTTPFound("/vpn/panels?err=" + quote("Нет такого слота"))
        problem = vpnslots.save(int(number), {k: str(data.get(k, "")) for k in vpnslots.FIELDS})
        if problem:
            raise web.HTTPFound(f"/vpn/panels?slot={number}&err=" + quote(problem))
        # В журнал — слот и вид, без адреса и секретов.
        audit.record(session.user_key, "VPN-панель сохранена", f"слот {number}")
        raise web.HTTPFound("/vpn/panels?ok=" + quote(
            f"Слот {number} сохранён. Проверьте работу кнопкой «проверить»."))

    async def vpn_panels_remove(request):
        from .. import vpnslots

        session, data = await _guarded_form(request, "superadmin")
        number = str(data.get("slot", ""))
        if not number.isdigit() or not vpnslots.remove(int(number)):
            raise web.HTTPFound("/vpn/panels?err=" + quote("Удалить не удалось"))
        audit.record(session.user_key, "VPN-панель удалена", f"слот {number}")
        raise web.HTTPFound("/vpn/panels?ok=" + quote(f"Слот {number} освобождён"))

    async def vpn_panels_check(request):
        from .. import vpnslots

        session, data = await _guarded_form(request, "superadmin")
        number = str(data.get("slot", ""))
        if not number.isdigit():
            raise web.HTTPFound("/vpn/panels?err=" + quote("Нет такого слота"))
        ok, note = await vpnslots.check(int(number))
        key = "ok" if ok else "err"
        raise web.HTTPFound(f"/vpn/panels?{key}=" + quote(f"Слот {number}: {note}"))

    @owner_only
    async def vpn_access_page(request, session):
        from . import adminpages

        body = (
            _clearance_banner(
                session.role,
                "КАНАЛЫ Щ.И.Т. / VPN-ПАНЕЛИ",
                "Выдача и отзыв доступов по протоколу Щ.И.Т.: заявки, продление и заказы.",
            )
            + await adminpages.access_body(
                auth.csrf_token(session), request.query.get("ok", ""),
                request.query.get("err", ""), request.query.get("uid", ""))
        )
        return web.Response(
            text=_layout("КАНАЛЫ Щ.И.Т. / ДОСТУПЫ И ЗАКАЗЫ VPN", body, "vpn_access",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers()
        )

    async def vpn_access_act(request):
        from . import adminpages

        session, data = await _guarded_form(request, "superadmin")
        action = str(data.get("action", ""))
        uid = str(data.get("uid", "")).strip()
        done, failed = await adminpages.access_act(data, session.user_key, session.role)
        audit.record(session.user_key, "VPN: " + action, uid)
        tail = "&uid=" + quote(uid) if action in ("extend", "toggle", "revoke") and uid else ""
        if failed:
            raise web.HTTPFound("/vpn/access?err=" + quote(failed) + tail)
        raise web.HTTPFound("/vpn/access?ok=" + quote(done) + tail)

    @owner_only
    async def subscriptions_page(request, session):
        from . import adminpages

        body = await adminpages.subscriptions_body(
            auth.csrf_token(session), request.query.get("ok", ""),
            request.query.get("err", ""), request.query.get("q", ""))
        return web.Response(
            text=_layout("Подписка бота · ПОВЫШЕНИЕ УРОВНЯ ДОПУСКА",
                         '<div class="card"><h3>ПРОЕКТ ИНСАЙТ · ДОСТУП К АРХИВУ ВЕТОК</h3>'
                         '<p class="muted shi-note">ПОВЫШЕНИЕ УРОВНЯ ДОПУСКА: '
                         'тарифы и промокоды открывают доступ к архиву веток '
                         'этой Мультивселенной · Щ.И.Т. // ОТДЕЛ ГОРОДСКОЙ РАЗВЕДКИ</p>'
                         '</div>' + body, "subscriptions",
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers()
        )

    async def subscriptions_act(request):
        from . import adminpages

        session, data = await _guarded_form(request, "superadmin")
        done, failed = await adminpages.subscriptions_act(data)
        audit.record(session.user_key, "подписка бота: " + str(data.get("action", "")),
                     str(data.get("uid", "")))
        if failed:
            raise web.HTTPFound("/subscriptions?err=" + quote(failed))
        raise web.HTTPFound("/subscriptions?ok=" + quote(done))

    @owner_only
    async def site_overview(request, session):
        from ..db import repo
        from . import landing_content, sitepages

        stored = await repo.get_meta(landing_content.META_KEY, {})
        body = sitepages.overview_body(stored, request.query.get("ok", ""),
                                       request.query.get("err", ""))
        return web.Response(
            text=_layout("Сайт", body, "site", roles.title(session.role),
                         session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    @owner_only
    async def site_edit(request, session):
        from . import landing_content, sitepages

        page_key = request.match_info.get("page", "")
        if page_key not in landing_content.PAGES:
            raise web.HTTPNotFound(text="Страница не найдена")
        content = await landing_content.load_content()
        body = sitepages.edit_body(page_key, auth.csrf_token(session), content[page_key],
                                   request.query.get("ok", ""), request.query.get("err", ""))
        return web.Response(
            text=_layout("Сайт: " + landing_content.PAGES[page_key].title,
                         body, "site_" + page_key,
                         roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def site_save(request):
        from . import landing_content, sitepages

        session, data = await _guarded_form(request, "superadmin")
        page_key = request.match_info.get("page", "")
        target = "/site/" + quote(page_key)
        if page_key not in landing_content.PAGES:
            raise web.HTTPNotFound(text="Страница не найдена")
        content = await landing_content.load_content()
        if data.get("reset") or request.query.get("reset"):
            content[page_key] = landing_content.default_content()[page_key]
            action = "тексты сайта сброшены"
            done = "Значения по умолчанию восстановлены"
        else:
            target_field = str(data.get("reset_field") or request.query.get("reset_field") or "")
            reset = sitepages._reset_target(page_key, target_field) if target_field else None
            if reset is not None:
                key, index = reset
                defaults = landing_content.default_content()[page_key]
                if index is None:
                    if key not in defaults:
                        raise web.HTTPFound(target + "?err=" + quote("Неизвестный блок"))
                    content[page_key][key] = copy.deepcopy(defaults[key])
                elif (key in defaults
                      and isinstance(content[page_key].get(key), list)
                      and 0 <= index < len(defaults[key])
                      and index < len(content[page_key][key])):
                    content[page_key][key][index] = copy.deepcopy(defaults[key][index])
                else:
                    raise web.HTTPFound(target + "?err=" + quote("Неизвестный блок"))
                action = "блок текстов сайта сброшен"
                done = "Блок восстановлен из значения по умолчанию"
            else:
                values, problem = sitepages.apply_form(page_key, data, content[page_key])
                if problem:
                    raise web.HTTPFound(target + "?err=" + quote(problem))
                content[page_key].update(values)
                action = "тексты сайта изменены"
                done = "Сохранено — изменения уже видны на сайте"
        await landing_content.save_content(content)
        audit.record(session.user_key, action, page_key)
        raise web.HTTPFound(target + "?ok=" + quote(done))

    def _settings_page(section):
        @owner_only
        async def page(request, session):
            from .. import dockerapi
            from . import settingspages

            body = settingspages.section_body(
                section, auth.csrf_token(session), request.query.get("ok", ""),
                request.query.get("err", ""), dockerapi.available())
            return web.Response(
                text=_layout(section.title, body, "settings_" + section.key,
                             roles.title(session.role), session.role),
                content_type="text/html",
            headers=_security_headers()
        )
        return page

    @owner_only
    async def settings_overview(request, session):
        from .. import dockerapi
        from . import settingspages

        body = settingspages.overview_body(
            auth.csrf_token(session), request.query.get("ok", ""),
            request.query.get("err", ""), dockerapi.available())
        return web.Response(
            text=_layout("СОВЕТ Щ.И.Т. // УРОВЕНЬ ДОПУСКА 7 · Настройки",
                         body, "settings", roles.title(session.role), session.role),
            content_type="text/html",
            headers=_security_headers()
        )

    async def settings_restart(request):
        from .. import ops

        session, _data = await _guarded_form(request, "superadmin")
        result = await ops.restart_bot()
        if not result.ok:
            raise web.HTTPFound("/settings?err=" + quote(
                result.message + " · ПЕРЕЗАПУСК ХЕЛИКЕРЬЕРА ОТКЛОНЁН"))
        audit.record(session.user_key, "перезапуск бота из панели", "")
        raise web.HTTPFound("/settings?ok=" + quote(
            "ПЕРЕЗАПУСК ХЕЛИКЕРЬЕРА НАЧАТ — КОД_17: ПОДТВЕРЖДЁН, "
            "через полминуты обновите страницу"))

    @owner_only
    async def cloud_page(request, session):
        return web.Response(
            text=_layout(
                "ОБЛАЧНЫЙ АРХИВ Г.И.Д.Р.А.",
                await _cloud_body(session,
                                  request.query.get("ok", ""),
                                  request.query.get("err", "")),
                "cloud", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def cloud_add(request):
        from .. import rclonerc

        session, data = await _guarded_form(request, "superadmin")
        name = str(data.get("name", "")).strip()
        kind = str(data.get("kind", ""))

        # Поля формы помечены видом хранилища: на странице их несколько
        # наборов сразу, и без разделения s3-ключ попал бы в webdav.
        values = {
            key.split("__", 1)[1]: str(value)
            for key, value in data.items()
            if key.startswith(f"{kind}__")
        }

        ok, reason = await rclonerc.create(name, kind, values)
        if not ok:
            audit.record(session.user_key, "облако не заведено", reason[:80])
            raise web.HTTPFound("/cloud?err=" + quote(reason))

        audit.record(session.user_key, "заведено облако", f"{name} ({kind})")
        raise web.HTTPFound("/cloud?ok=" + quote(
            f"Хранилище «{name}» заведено. Чтобы бот начал им пользоваться, "
            f"впишите его имя в MUSIC_CLOUD_REMOTE и перезапустите "
            f"профиль cloud."))

    async def cloud_forget(request):
        from .. import rclonerc

        session, data = await _guarded_form(request, "superadmin")
        name = str(data.get("name", "")).strip()
        ok, reason = await rclonerc.forget(name)
        if not ok:
            raise web.HTTPFound("/cloud?err=" + quote(reason))
        audit.record(session.user_key, "убрано облако", name)
        raise web.HTTPFound("/cloud?ok=" + quote(
            f"Запись о «{name}» убрана. Файлы в самом облаке остались."))

    async def chats_invite(request):
        """Своя ссылка приглашения в чат (с 4.9.9.1)."""
        from .. import chatlink
        from ..db import repo

        session, data = await _guarded_form(request, "superadmin")
        try:
            chat_id = int(str(data.get("chat", "")))
        except ValueError:
            raise web.HTTPFound("/chats?err=" + quote("Неизвестный чат · СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА"))

        link = str(data.get("link", "")).strip()
        if link and not chatlink.valid_invite(link):
            raise web.HTTPFound("/chats?err=" + quote(
                "Это не похоже на ссылку Telegram — нужен адрес вида "
                "https://t.me/… (КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ)"))

        if not await repo.chat_set_invite(chat_id, link):
            raise web.HTTPFound("/chats?err=" + quote("Чат не найден"))

        # Запомненное сбрасываем: иначе кнопка ещё сутки вела бы
        # по прежнему адресу.
        chatlink.forget(chat_id)
        # Меню пользователей строится из этого списка — обновляем сразу.
        await chatlink.refresh_published()
        audit.record(session.user_key,
                     "задана ссылка чата" if link else "снята ссылка чата",
                     str(chat_id))
        raise web.HTTPFound("/chats?ok=" + quote(
            ("Ссылка сохранена" if link
             else "Своя ссылка снята — бот снова ищет её сам")
            + " · КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ, СЕКРЕТНЫЙ КАНАЛ / "
              "АССИМИЛЯЦИЯ ОТКЛЮЧЕНА"))

    # Подготовленные объявления ждут подтверждения. В памяти, а не в базе:
    # живут минуты и нужны только тому, кто их набрал.
    _panel_drafts: dict[str, Any] = {}

    async def chats_announce(request):
        """Первый шаг: проверить текст и показать, как его увидят."""
        from .. import chatpost
        from ..db import repo

        session, data = await _guarded_form(request, "superadmin")
        if not features.enabled("chat_post"):
            raise web.HTTPFound("/chats?err=" + quote(
                "Возможность «Сообщения в группы» выключена · "
                "ПРОТОКОЛ ОПОВЕЩЕНИЯ Щ.И.Т. // ПРЕДПРОСМОТР недоступен"))

        try:
            chat_id = int(str(data.get("chat", "")))
        except ValueError:
            raise web.HTTPFound("/chats?err=" + quote("Неизвестный чат · СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА"))

        row = await repo.chat_get(chat_id)
        if row is None:
            raise web.HTTPFound("/chats?err=" + quote("Чат не найден · КВАДЖЕТ: ПРЯМАЯ ЛИНИЯ — канал не зарегистрирован"))

        text = str(data.get("text", ""))
        ok, reason = chatpost.validate(text)
        if not ok:
            raise web.HTTPFound("/chats?err=" + quote(
                reason + " · ПРОТОКОЛ ОПОВЕЩЕНИЯ Щ.И.Т. // ПРЕДПРОСМОТР"))

        draft = chatpost.Draft(
            chat_id=chat_id,
            title=row.get("title") or str(chat_id),
            text=text.strip(),
        )
        # Истёкшие черновики не должны копить текст объявлений в памяти.
        now = time.monotonic()
        for key, old in list(_panel_drafts.items()):
            if now - old[1] > 1800:
                _panel_drafts.pop(key, None)
        _panel_drafts[session.user_key] = (draft, now)
        return web.Response(
            text=_layout(
                "ПРОТОКОЛ ОПОВЕЩЕНИЯ Щ.И.Т. // ПРЕДПРОСМОТР",
                _announce_preview(auth.csrf_token(session), draft),
                "chats", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def chats_drop(request):
        session, _data = await _guarded_form(request, "superadmin")
        _panel_drafts.pop(session.user_key, None)
        raise web.HTTPFound("/chats?ok=" + quote(
            "Объявление отменено · СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА"))

    async def chats_send(request):
        """Второй шаг: отправить подтверждённое объявление."""
        session, _data = await _guarded_form(request, "superadmin")
        if not features.enabled("chat_post"):
            raise web.HTTPFound("/chats?err=" + quote(
                "Возможность «Сообщения в группы» выключена · "
                "ПРОТОКОЛ ОПОВЕЩЕНИЯ Щ.И.Т. // ПРЕДПРОСМОТР недоступен"))

        entry = _panel_drafts.pop(session.user_key, None)
        draft = entry[0] if entry else None
        if draft is None:
            raise web.HTTPFound("/chats?err=" + quote(
                "Объявление не найдено — наберите заново "
                "(СЕКРЕТНЫЙ КАНАЛ / АССИМИЛЯЦИЯ ОТКЛЮЧЕНА)"))
        if draft.expired():
            raise web.HTTPFound("/chats?err=" + quote(
                "Прошло слишком много времени — наберите заново "
                "(ПРОТОКОЛ ОПОВЕЩЕНИЯ Щ.И.Т. // ПРЕДПРОСМОТР)"))

        from ..tg import bot

        try:
            await bot.send_message(draft.chat_id, draft.text)
        except Exception as exc:  # noqa: BLE001
            log.warning("Объявление в %s не ушло: %s", draft.chat_id, exc)
            audit.record(session.user_key, "объявление не ушло",
                         f"{draft.chat_id}: {str(exc)[:60]}")
            raise web.HTTPFound("/chats?err=" + quote(
                f"Не отправилось: {str(exc)[:120]}. Обычные причины — "
                f"бота выгнали, сняли права или в группе запрещены "
                f"сообщения от ботов. [ЗОЛА] ПРОВЕРКА КАНАЛА НЕ ПРОЙДЕНА."))

        audit.record(session.user_key, "объявление отправлено",
                     f"{draft.chat_id} ({len(draft.text)} знаков)")
        raise web.HTTPFound("/chats?ok=" + quote(
            f"Отправлено в «{draft.title}» · [ЗОЛА] ПРОВЕРКА КАНАЛА ПРОЙДЕНА"))

    @owner_only
    async def wipe_page(request, session):
        return web.Response(
            text=_layout(
                "ПРОТОКОЛ ПОЛНОЙ ДЕАКТИВАЦИИ ВЕТКИ",
                _wipe_body(session,
                           request.query.get("ok", ""),
                           request.query.get("err", "")),
                "wipe", roles.title(session.role), session.role,
            ),
            content_type="text/html",
            headers=_security_headers(),
        )

    async def wipe_start(request):
        from .. import wipe

        session, data = await _guarded_form(request, "superadmin")
        if not wipe.confirmed(str(data.get("word", ""))):
            audit.record(session.user_key, "удаление не подтверждено", "")
            raise web.HTTPFound("/wipe?err=" + quote(
                f"Нужно ввести слово {wipe.CONFIRM_WORD} — ничего не удалено "
                "(ПРОТОКОЛ ЗИМНИЙ СОЛДАТ: КОД_17 не подтверждён)"))

        started, reason = await wipe.start(f"панель:{session.user_key}")
        if not started:
            audit.record(session.user_key, "удаление не запущено", reason)
            raise web.HTTPFound("/wipe?err=" + quote(
                reason + " · ПРОТОКОЛ ПОЛНОЙ ДЕАКТИВАЦИИ ВЕТКИ НЕ ЗАПУЩЕН"))
        audit.record(session.user_key, "ЗАПУЩЕНО УДАЛЕНИЕ СИСТЕМЫ",
                     config.VERSION)
        raise web.HTTPFound("/wipe?ok=" + quote(
            "НЕОБРАТИМАЯ АССИМИЛЯЦИЯ ДАННЫХ: деактивация ветки запущена — "
            "панель вот-вот перестанет отвечать"))

    async def health(_request):
        # Версию отсюда убрали: маршрут открыт без входа, а точная версия
        # снаружи — это готовый ответ на вопрос «что здесь уязвимо».
        return web.json_response({"status": "ok"}, headers=_security_headers())

    async def follow(request):
        """Переход по короткой ссылке.

        Единственный маршрут панели без авторизации — иначе ссылка была бы
        бесполезна. Поэтому он ничего не показывает и ничего не принимает:
        только ищет код и перенаправляет.
        """
        from ..db import repo

        code = request.match_info.get("code", "")
        if not shortener.valid_code(code):
            raise web.HTTPNotFound(text="Ссылка не найдена")
        target = await repo.resolve_short_link(code)
        if not target:
            raise web.HTTPNotFound(text="Ссылка не найдена")
        raise web.HTTPFound(target)

    application.add_routes([
        web.get("/login", login),
        web.get("/auth", authenticate),
        web.post("/login/code", authenticate_code),
        web.get("/logout", logout),
        # Public landing page
        web.get("/", landing_page),
        web.get("/landing/{asset}", landing.landing_asset),
        # Public pages (Platega compliance)
        web.get("/privacy", privacy_page),
        web.get("/terms", terms_page),
        web.get("/support", support_page),
        web.get("/pricing", pricing_page),
        web.get("/downloads", downloads_page),
        web.get("/projects", projects_page),
        web.get("/site", site_overview),
        web.get("/site/{page}", site_edit),
        web.post("/site/{page}", site_save),
        # Authenticated dashboard
        web.get("/dashboard", overview),
        web.get("/profile", guard(profile_page, "user")),
        web.post("/profile/loc/add", profile_loc_add),
        web.post("/profile/loc/remove", profile_loc_remove),
        web.post("/profile/suggest", profile_suggest),
        web.post("/profile/trial", profile_trial),
        web.get("/users", users_page),
        web.get("/sources", sources_page),
        web.post("/sources/add", sources_add),
        web.post("/sources/remove", sources_remove),
        web.get("/keys", keys_page),
        web.get("/agents", agents_page),
        web.post("/agents/save", agents_save),
        web.post("/agents/model", agents_model),
        web.post("/agents/remove", agents_remove),
        web.post("/agents/config", agents_config),
        web.post("/agents/aistar/activate", aistar_activate),
        web.post("/agents/aistar/key", aistar_key),
        web.post("/agents/aistar/check", aistar_check),
        web.post("/agents/aistar/models", aistar_models),
        web.post("/agents/aistar/select", aistar_select),
        web.get("/files", files_page),
        web.post("/files/remove", files_remove),
        web.get("/links", links_page),
        web.post("/links/remove", links_remove),
        web.post("/links/clear", links_clear),
        web.post("/keys/set", keys_set),
        web.get("/events", events_page),
        web.get("/support-tickets", support_tickets_page),
        web.get("/support-tickets/{ticket_id}", support_ticket_page),
        web.post("/support-tickets/{ticket_id}/reply", support_reply),
        web.post("/support-tickets/{ticket_id}/close", support_close),
        web.post("/support-tickets/{ticket_id}/priority", support_priority),
        web.get("/features", features_page),
        web.post("/features/toggle", features_toggle),
        web.post("/users/time", user_time),
        web.get("/audit", audit_page),
        web.get("/backup", backup_page),
        web.post("/backup/create", backup_create),
        web.get("/backup/download", backup_download),
        web.get("/maintenance", maintenance_page),
        web.get("/media", media_page),
        web.get("/update", update_page),
        web.post("/update/start", update_start),
        web.get("/rustdesk", rustdesk_page),
        web.post("/rustdesk/action", rustdesk_action),
        web.get("/wipe", wipe_page),
        web.post("/wipe/start", wipe_start),
        web.get("/chats", chats_page),
        web.post("/chats/toggle", chats_toggle),
        web.post("/chats/invite", chats_invite),
        web.post("/chats/announce", chats_announce),
        web.post("/chats/send", chats_send),
        web.post("/chats/drop", chats_drop),
        web.get("/settings", settings_overview),
        web.post("/settings/restart", settings_restart),
        *[web.get(item.path, _settings_page(item)) for item in _settings_sections()],
        web.get("/vpn", vpn_page),
        web.post("/vpn/sales-mode", vpn_sales_mode),
        web.post("/vpn/app-revoke", vpn_app_revoke),
        web.get("/vpn/panels", vpn_panels_page),
        web.post("/vpn/panels/save", vpn_panels_save),
        web.post("/vpn/panels/remove", vpn_panels_remove),
        web.post("/vpn/panels/check", vpn_panels_check),
        web.get("/vpn/access", vpn_access_page),
        web.post("/vpn/access/act", vpn_access_act),
        web.get("/subscriptions", subscriptions_page),
        web.post("/subscriptions/act", subscriptions_act),
        web.get("/cloud", cloud_page),
        web.post("/cloud/add", cloud_add),
        web.post("/cloud/forget", cloud_forget),
        web.get("/health", health),
        web.get("/s/{code}", follow),
        web.get("/d/{token}", download_drop),
        web.get("/d/{token}/{name}", download_drop),
        web.get("/partners", partners_page),
        web.post("/partners/save", partners_save),
        web.post("/partners/remove", partners_remove),
        web.get("/partners/export", partners_export),
    ])
    # API для приложений HydraVPN (5.9.1): за своим флагом app_api.
    from . import appapi as app_routes

    application.add_routes(app_routes.routes(web))
    # Telegram Mini App Widgets API
    application.add_routes(widgets.routes(web))
    return application


# Запущенный сервер. Задача `run()` возвращается сразу после старта —
# сам сервер живёт на слушающем сокете, а не в ней, — поэтому отменять
# её при остановке бессмысленно: убирать нужно вот это.
_runner: Any = None


async def shutdown() -> None:
    """Освобождает порт панели. Вызывается при остановке бота."""
    global _runner

    if _runner is None:
        return
    try:
        await _runner.cleanup()
        log.info("Веб-панель остановлена")
    except Exception:  # noqa: BLE001
        log.warning("Веб-панель остановлена с ошибкой", exc_info=True)
    finally:
        _runner = None


async def run() -> None:
    """Запускает панель. Любая ошибка здесь не должна касаться бота."""
    global _runner

    if not features.enabled("web_panel"):
        log.info("Веб-панель выключена флагом web_panel")
        return

    try:
        from aiohttp import web

        application = await create_app()
        runner = web.AppRunner(application)
        await runner.setup()
        site = web.TCPSite(runner, config.WEB_HOST, config.WEB_PORT)
        await site.start()
        _runner = runner
        log.info(
            "Веб-панель слушает %s:%d (HTTPS %s)",
            config.WEB_HOST, config.WEB_PORT,
            "через reverse proxy" if config.WEB_HTTPS else "выключен",
        )
        if not config.WEB_HTTPS:
            log.warning(
                "WEB_HTTPS выключен: панель отдаёт cookie без флага secure. "
                "Открывать её наружу в таком виде нельзя."
            )
    except Exception:  # noqa: BLE001
        log.exception("Веб-панель не запустилась — бот продолжает работу")
