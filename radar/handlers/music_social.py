"""Кнопки соцмеханики внешнего музыкального каталога."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from .. import features, i18n, music, music_social as social, musicsearch, storage
from ..states import Form
from ..textutils import esc
from ..tg import safe_edit
from . import music_search as search
from .music_search import _PAGE_SIZE, _queue_page_key, _set_queue

router = Router(name="music_social")


def _lang(call) -> str:
    return i18n.language_of(storage.get_user(call.from_user.id))


def _tr(lang: str, key: str, russian: str) -> str:
    return i18n.t(key, lang, russian)


async def _feature_guard(handler, event, data):
    """Единый вход соцмеханики: флаг и отмена незавершённых форм при выходе."""
    callback = str(getattr(event, "data", "") or "")
    state = data.get("state")
    if not features.enabled("music_search"):
        if state:
            await state.clear()
        if callback:
            await event.answer(_tr(_lang(event), "msc.disabled_alert",
                                   "Поиск музыки отключён."), show_alert=True)
        return None
    starts_form = callback in ("mss:new", "mss:about") or callback.startswith("mss:newfor:")
    if callback and state and not starts_form:
        await state.clear()
    return await handler(event, data)


if hasattr(router.message, "middleware"):
    router.message.middleware(_feature_guard)
    router.callback_query.middleware(_feature_guard)


async def _edit_or_send(call, text: str, markup: InlineKeyboardMarkup) -> None:
    """Inline-сообщение нельзя редактировать через callback без message."""
    if call.message is not None:
        await safe_edit(call, text, markup)
    else:
        await call.bot.send_message(call.from_user.id, text, reply_markup=markup)


def _back(callback: str = "msc:menu", lang: str = i18n.DEFAULT) -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text=_tr(lang, "msc.back", "◀️ Назад"),
                                 callback_data=callback)]


@router.callback_query(F.data.startswith("mss:like:"))
async def like(call, user: dict, role: str) -> None:
    lang = i18n.language_of(user)
    if not features.enabled("music_search"):
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    active, likes, dislikes = await social.toggle_like(track_id, call.from_user.id)
    await call.answer(_tr(lang, "mss.like_on", "Лайк поставлен")
                      if active else _tr(lang, "mss.like_off", "Лайк убран"))
    track = await musicsearch.catalog_get(track_id)
    await _edit_or_send(call, search.track_card_text(track, lang),
                    await search.track_kb(track_id, user, role=role, uid=call.from_user.id,
                                          lang=lang))


@router.callback_query(F.data.startswith("mss:dislike:"))
async def dislike(call, user: dict, role: str) -> None:
    lang = i18n.language_of(user)
    if not features.enabled("music_search"):
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    active, _, _ = await social.toggle_dislike(track_id, call.from_user.id)
    await call.answer(_tr(lang, "mss.dislike_on", "Дизлайк поставлен")
                      if active else _tr(lang, "mss.dislike_off", "Дизлайк убран"))
    track = await musicsearch.catalog_get(track_id)
    await _edit_or_send(call, search.track_card_text(track, lang),
                    await search.track_kb(track_id, user, role=role, uid=call.from_user.id,
                                          lang=lang))


@router.callback_query(F.data.startswith("mss:save:"))
async def save(call, user: dict, role: str) -> None:
    lang = i18n.language_of(user)
    if not features.enabled("music_search"):
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    changed = music.toggle_saved(user, track_id)
    if changed is None:
        await call.answer(_tr(lang, "mss.fav_limit", "Лимит избранного: {n}.")
                          .format(n=music.MAX_SAVED), show_alert=True)
        return
    await storage.save(call.from_user.id)
    await call.answer(_tr(lang, "mss.fav_on", "Добавлено в избранное")
                      if changed else _tr(lang, "msc.removed_fav", "Убрано из избранного"))
    track = await musicsearch.catalog_get(track_id)
    await _edit_or_send(call, search.track_card_text(track, lang),
                    await search.track_kb(track_id, user, role=role, uid=call.from_user.id,
                                          lang=lang))


@router.callback_query(F.data.startswith("mss:add:"))
async def add_to_playlist(call) -> None:
    lang = _lang(call)
    tr = lambda key, ru: _tr(lang, key, ru)
    if not features.enabled("music_search"):
        await call.answer(tr("msc.disabled_alert", "Поиск музыки отключён."), show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    playlists = await social.user_playlists(call.from_user.id)
    rows = [[InlineKeyboardButton(
        text=f"{'➖' if track_id in item['tracks'] else '➕'} {item['name'][:45]}",
        callback_data=f"mss:toggle:{item['id']}:{track_id}"
    )] for item in playlists]
    rows.append([InlineKeyboardButton(text=tr("mss.new_playlist", "➕ Новый плейлист"),
                                      callback_data=f"mss:newfor:{track_id}")])
    rows.append(_back(f"msc:track:{track_id}", lang))
    await call.answer()
    text = (tr("mss.choose_playlist", "Выберите плейлист:") if playlists
            else tr("mss.no_playlists",
                    "У вас пока нет плейлистов. Введите название — плейлист "
                    "будет создан, и трек добавится в него сразу."))
    await _edit_or_send(call, text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("mss:toggle:"))
async def toggle_track(call) -> None:
    lang = _lang(call)
    tr = lambda key, ru: _tr(lang, key, ru)
    _, _, playlist_id, track_id = call.data.split(":", 3)
    changed = await social.toggle_public_track(playlist_id, call.from_user.id, track_id)
    if changed is None:
        await call.answer(tr("mss.no_access", "Нет доступа или плейлист заполнен."),
                          show_alert=True)
        return
    await call.answer(tr("mss.track_added", "Трек добавлен")
                      if changed else tr("mss.track_removed", "Трек убран"))
    playlists = await social.user_playlists(call.from_user.id)
    rows = [[InlineKeyboardButton(
        text=f"{'➖' if track_id in item['tracks'] else '➕'} {item['name'][:45]}",
        callback_data=f"mss:toggle:{item['id']}:{track_id}"
    )] for item in playlists]
    rows.extend([[InlineKeyboardButton(text=tr("mss.new_playlist", "➕ Новый плейлист"),
                                       callback_data=f"mss:newfor:{track_id}")],
                 _back(f"msc:track:{track_id}", lang)])
    await _edit_or_send(call, tr("mss.choose_playlist", "Выберите плейлист:"),
                        InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "mss:list")
async def playlists(call) -> None:
    lang = _lang(call)
    tr = lambda key, ru: _tr(lang, key, ru)
    if not features.enabled("music_search"):
        await call.answer(tr("msc.disabled_alert", "Поиск музыки отключён."), show_alert=True)
        return
    own = await social.user_playlists(call.from_user.id)
    rows = [[InlineKeyboardButton(
        text=f"{'🌐' if item['is_public'] else '🔒'} {item['name'][:40]} ({len(item['tracks'])})",
        callback_data=f"mss:pl:{item['id']}"
    )] for item in own]
    rows.append([InlineKeyboardButton(text=tr("mss.new_playlist", "➕ Новый плейлист"),
                                      callback_data="mss:new")])
    rows.append([InlineKeyboardButton(text=tr("mss.public_playlists", "🏆 Публичные плейлисты"),
                                      callback_data="mss:toppl")])
    rows.append(_back(lang=lang))
    await call.answer()
    await _edit_or_send(call,
                        tr("mss.my_playlists", "📚 <b>Мои плейлисты</b>")
                        + (("\n\n" + tr("msc.empty", "Пока пусто.")) if not own else ""),
                        InlineKeyboardMarkup(inline_keyboard=rows))


async def _ask_name(call, state, track_id: str = "") -> None:
    lang = _lang(call)
    await state.set_state(Form.public_playlist_name)
    await state.update_data(music_pending_track=track_id)
    await call.answer()
    await _edit_or_send(call, _tr(lang, "mss.ask_name",
                                  "Введите название нового публичного плейлиста (до 60 символов):"),
                        InlineKeyboardMarkup(inline_keyboard=[_back("mss:list", lang)]))


@router.callback_query(F.data == "mss:new")
async def new_playlist(call, state) -> None:
    await _ask_name(call, state)


@router.callback_query(F.data.startswith("mss:newfor:"))
async def new_playlist_for(call, state) -> None:
    await _ask_name(call, state, call.data.split(":", 2)[2])


@router.message(Form.public_playlist_name)
async def create_playlist(message: Message, state, user: dict) -> None:
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr(lang, key, ru)
    if not features.enabled("music_search"):
        await state.clear()
        return
    if (message.text or "").strip().lower() == "/cancel":
        await state.clear()
        await message.answer(tr("mss.create_cancelled", "Создание плейлиста отменено."),
                             reply_markup=search.menu_kb(lang))
        return
    data = await state.get_data()
    item = await social.create_public_playlist(message.from_user.id, message.text or "")
    await state.clear()
    if not item:
        await message.answer(tr("mss.limit_reached", "❌ Достигнут лимит плейлистов."),
                             reply_markup=search.menu_kb(lang))
        return
    track_id = str(data.get("music_pending_track") or "")
    if track_id:
        await social.toggle_public_track(item["id"], message.from_user.id, track_id)
    await message.answer(tr("mss.created", "✅ Плейлист «{name}» создан.")
                         .format(name=esc(item['name'])),
                         reply_markup=search.menu_kb(lang))


@router.callback_query(F.data.startswith("mss:pl:"))
async def playlist(call) -> None:
    lang = _lang(call)
    playlist_id = call.data.split(":", 2)[2]
    item = await social.public_playlist_view(playlist_id, call.from_user.id)
    if not item:
        await call.answer(_tr(lang, "mss.unavailable", "Плейлист недоступен."), show_alert=True)
        return
    await call.answer()
    await _render_playlist(call, item, lang=lang)


async def _render_playlist(call, item: dict, offset: int = 0,
                           lang: str = i18n.DEFAULT) -> None:
    tr = lambda key, ru: _tr(lang, key, ru)
    playlist_id = item["id"]
    rows = []
    tracks = []
    total = len(item["tracks"])
    offset = max(0, min(offset, max(0, total - 1)))
    for track_id in item["tracks"][offset:offset + 50]:
        track = await musicsearch.catalog_get(track_id)
        if not track:
            continue
        full = {**track, "id": track_id}
        tracks.append(full)
        owner = item["founder_id"] == str(call.from_user.id)
        row = [InlineKeyboardButton(text=f"▶️ {search.track_label(full, lang)[:40]}",
                                    callback_data=f"msc:play:{track_id}")]
        if owner:
            row.append(InlineKeyboardButton(text="🗑",
                                            callback_data=f"mss:plrem:{playlist_id}:{track_id}"))
        rows.append(row)
    owner = item["founder_id"] == str(call.from_user.id)
    if tracks and total > 50:
        nav = []
        if offset > 0:
            nav.append(InlineKeyboardButton(
                text=tr("mss.prev", "◀️ Предыдущие"),
                callback_data=f"mss:plpage:{playlist_id}:{max(0, offset - 50)}"))
        if offset + 50 < total:
            nav.append(InlineKeyboardButton(
                text=tr("mss.next", "Следующие ▶️"),
                callback_data=f"mss:plpage:{playlist_id}:{offset + 50}"))
        if nav:
            rows.append(nav)
    if tracks and offset == 0:
        rows.append([InlineKeyboardButton(text=tr("msc.play_all", "▶️ Слушать всё"),
                                          callback_data=f"mss:playall:{playlist_id}")])
    rows.append([InlineKeyboardButton(text=f"❤️ {item['likes']}",
                                      callback_data=f"mss:pllike:{playlist_id}"),
                 InlineKeyboardButton(text=f"👁 {item['views']}", callback_data="msc:noop")])
    rows.append([InlineKeyboardButton(text=tr("msc.share", "✈️ Поделиться"),
                                      switch_inline_query=f"playlist:{playlist_id}")])
    if owner:
        rows.append([InlineKeyboardButton(text=tr("mss.clear_playlist", "🗑 Очистить плейлист"),
                                          callback_data=f"mss:plclr:{playlist_id}")])
        rows.append([InlineKeyboardButton(text=tr("mss.delete_playlist", "🗑 Удалить плейлист"),
                                          callback_data=f"mss:pldel:{playlist_id}")])
    rows.append(_back("mss:list" if owner else "mss:toppl", lang))
    text = (tr("msc.playlist_header", "🎶 <b>{name}</b>")
            .format(name=esc(item['name'])) + "\n"
            + tr("mss.playlist_line", "Треков: {count} · 👁 {views} · 👍 {likes}")
              .format(count=len(item['tracks']), views=item['views'], likes=item['likes'])
            + "\n\n"
            + (search._tracks_text(tracks, lang) or tr("mss.no_tracks",
                                                        "Пока нет доступных треков.")))
    await _edit_or_send(call, text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("mss:plpage:"))
async def playlist_page(call) -> None:
    lang = _lang(call)
    parts = call.data.split(":")
    if len(parts) != 4:
        await call.answer()
        return
    playlist_id, offset = parts[2], parts[3]
    if not offset.isdigit():
        await call.answer()
        return
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if not item:
        await call.answer(_tr(lang, "mss.unavailable", "Плейлист недоступен."), show_alert=True)
        return
    await call.answer()
    await _render_playlist(call, item, int(offset), lang=lang)


@router.callback_query(F.data.startswith("mss:playall:"))
async def playlist_play_all(call, user: dict, state) -> None:
    lang = i18n.language_of(user)
    playlist_id = call.data.split(":", 2)[2]
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if not item:
        await call.answer(_tr(lang, "mss.unavailable", "Плейлист недоступен."), show_alert=True)
        return
    queue = [str(track_id) for track_id in item["tracks"] if track_id]
    if not queue:
        await call.answer(_tr(lang, "mss.playlist_empty", "В плейлисте нет треков."),
                          show_alert=True)
        return
    await call.answer()
    await _set_queue(state, _queue_page_key("playlist", playlist_id), queue)
    await state.update_data(music_queue=queue, music_queue_index=0)
    await search.send_track(call, user, queue[0])
    if len(queue) > 1:
        track = await musicsearch.catalog_get(queue[0])
        if track:
            await call.bot.send_message(
                call.from_user.id, search.track_card_text(track, lang),
                reply_markup=await search.track_kb(
                    queue[0], user, role=None, uid=call.from_user.id,
                    next_cb="msc:next", lang=lang,
                ),
            )


@router.callback_query(F.data.startswith("mss:plrem:"))
async def playlist_remove_track(call) -> None:
    lang = _lang(call)
    tr = lambda key, ru: _tr(lang, key, ru)
    _, _, playlist_id, track_id = call.data.split(":", 3)
    changed = await social.toggle_public_track(playlist_id, call.from_user.id, track_id)
    if changed is None:
        await call.answer(tr("mss.owner_remove", "Удалить трек может только владелец."),
                          show_alert=True)
        return
    await call.answer(tr("mss.track_removed_from", "Трек убран из плейлиста")
                      if not changed else tr("mss.track_added_to", "Трек добавлен в плейлист"))
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if item:
        await _render_playlist(call, item, lang=lang)


@router.callback_query(F.data.startswith("mss:plclr:"))
async def playlist_clear(call) -> None:
    lang = _lang(call)
    playlist_id = call.data.split(":", 2)[2]
    if not await social.clear_public_playlist(playlist_id, call.from_user.id):
        await call.answer(_tr(lang, "mss.owner_clear", "Очистить может только владелец."),
                          show_alert=True)
        return
    await call.answer(_tr(lang, "mss.cleared", "Плейлист очищен"))
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if item:
        await _render_playlist(call, item, lang=lang)


@router.callback_query(F.data.startswith("mss:pllike:"))
async def playlist_like(call) -> None:
    lang = _lang(call)
    playlist_id = call.data.split(":", 2)[2]
    active = await social.toggle_playlist_like(playlist_id, call.from_user.id)
    if active is None:
        await call.answer(_tr(lang, "mss.unavailable", "Плейлист недоступен."), show_alert=True)
        return
    await call.answer(_tr(lang, "mss.like_on", "Лайк поставлен")
                      if active else _tr(lang, "mss.like_off", "Лайк убран"))
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if item:
        await _render_playlist(call, item, lang=lang)


@router.callback_query(F.data.startswith("mss:pldel:"))
async def playlist_delete(call) -> None:
    lang = _lang(call)
    playlist_id = call.data.split(":", 2)[2]
    if not await social.delete_public_playlist(playlist_id, call.from_user.id):
        await call.answer(_tr(lang, "mss.owner_delete", "Удалить может только владелец."),
                          show_alert=True)
        return
    await call.answer(_tr(lang, "mss.deleted", "Плейлист удалён"))
    await _edit_or_send(call, _tr(lang, "mss.deleted_msg", "🗑 Плейлист удалён."),
                        search.menu_kb(lang))


@router.callback_query(F.data == "mss:tops")
async def tops(call, state) -> None:
    lang = _lang(call)
    tracks = await social.top_tracks(_PAGE_SIZE)
    queue = [str(item["id"]) for item in tracks if item.get("id")]
    await _set_queue(state, _queue_page_key("tops", 1), queue)
    await call.answer()
    await _edit_or_send(call,
                        _tr(lang, "mss.top_tracks", "🏆 <b>Топ треков</b>\n\n{empty}")
                        .format(empty=search._tracks_text(tracks, lang)
                                or _tr(lang, "mss.no_plays", "Пока нет прослушиваний.")),
                        search._tracks_kb(tracks, back="msc:menu", lang=lang))


@router.callback_query(F.data == "mss:toppl")
async def top_playlists(call) -> None:
    lang = _lang(call)
    tr = lambda key, ru: _tr(lang, key, ru)
    items = await social.top_playlists(20)
    rows = [[InlineKeyboardButton(text=f"🎶 {item['name'][:40]} · 👍 {item['likes']}",
                                  callback_data=f"mss:pl:{item['id']}")] for item in items]
    rows.append(_back(lang=lang))
    await call.answer()
    await _edit_or_send(call,
                        tr("mss.top_playlists", "🏆 <b>Публичные плейлисты</b>")
                        + (("\n\n" + tr("msc.empty", "Пока пусто.")) if not items else ""),
                        InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "mss:profile")
async def profile(call, user: dict) -> None:
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr(lang, key, ru)
    value = social.profile(user)
    numbers = await social.stats(user, call.from_user.id)
    text = tr("mss.profile",
              "👤 <b>Музыкальный профиль</b>\n\n"
              "Прослушано: {played}\nЛайков: {likes}\n"
              "Избранное: {saved}\nПлейлисты: {playlists}\n"
              "Видимость: {visibility}\nО себе: {about}") \
        .format(played=numbers['played'], likes=numbers['likes'],
                saved=numbers['saved'], playlists=numbers['playlists'],
                visibility=tr("mss.hidden", "скрыт") if value['hidden']
                else tr("mss.visible", "виден"),
                about=esc(value['about']) if value['about']
                else tr("mss.not_filled", "не заполнено"))
    await call.answer()
    await _edit_or_send(call, text, InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=tr("mss.edit_about", "✏️ О себе"),
                              callback_data="mss:about")],
        [InlineKeyboardButton(text=tr("mss.show_profile", "🙈 Показывать профиль")
                              if value["hidden"] else tr("mss.hide_profile", "🙈 Скрыть профиль"),
                              callback_data="mss:visible")],
        _back(lang=lang),
    ]))


@router.callback_query(F.data == "mss:visible")
async def visible(call, user: dict) -> None:
    social.set_profile(user, hidden=not social.profile(user)["hidden"])
    await storage.save(call.from_user.id)
    await call.answer(_tr(i18n.language_of(user), "mss.saved", "Настройка сохранена"))
    await profile(call, user)


@router.callback_query(F.data == "mss:about")
async def about(call, state) -> None:
    lang = _lang(call)
    await state.set_state(Form.music_about)
    await call.answer()
    await _edit_or_send(call, _tr(lang, "mss.ask_about",
                                  "Введите текст «О себе» (до 500 символов):"),
                        InlineKeyboardMarkup(inline_keyboard=[_back("mss:profile", lang)]))


@router.message(Form.music_about)
async def take_about(message: Message, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if (message.text or "").strip().lower() == "/cancel":
        await state.clear()
        await message.answer(_tr(lang, "mss.about_cancelled", "Изменение профиля отменено."),
                             reply_markup=search.menu_kb(lang))
        return
    social.set_profile(user, about=message.text or "")
    await storage.save(message.from_user.id)
    await state.clear()
    await message.answer(_tr(lang, "mss.about_updated", "✅ Профиль обновлён."),
                         reply_markup=search.menu_kb(lang))
