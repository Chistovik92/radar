"""Кнопки соцмеханики внешнего музыкального каталога."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from .. import features, music, music_social as social, musicsearch, storage
from ..states import Form
from ..textutils import esc
from ..tg import safe_edit
from . import music_search as search
from .music_search import _PAGE_SIZE, _queue_page_key, _set_queue

router = Router(name="music_social")


async def _feature_guard(handler, event, data):
    """Единый вход соцмеханики: флаг и отмена незавершённых форм при выходе."""
    callback = str(getattr(event, "data", "") or "")
    state = data.get("state")
    if not features.enabled("music_search"):
        if state:
            await state.clear()
        if callback:
            await event.answer("Поиск музыки отключён.", show_alert=True)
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


def _back(callback: str = "msc:menu") -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text="◀️ Назад", callback_data=callback)]


@router.callback_query(F.data.startswith("mss:like:"))
async def like(call, user: dict, role: str) -> None:
    if not features.enabled("music_search"):
        await call.answer("Поиск музыки отключён.", show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    active, likes, dislikes = await social.toggle_like(track_id, call.from_user.id)
    await call.answer("Лайк поставлен" if active else "Лайк убран")
    track = await musicsearch.catalog_get(track_id)
    await _edit_or_send(call, search.track_card_text(track),
                    await search.track_kb(track_id, user, role=role, uid=call.from_user.id))


@router.callback_query(F.data.startswith("mss:dislike:"))
async def dislike(call, user: dict, role: str) -> None:
    if not features.enabled("music_search"):
        await call.answer("Поиск музыки отключён.", show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    active, _, _ = await social.toggle_dislike(track_id, call.from_user.id)
    await call.answer("Дизлайк поставлен" if active else "Дизлайк убран")
    track = await musicsearch.catalog_get(track_id)
    await _edit_or_send(call, search.track_card_text(track),
                    await search.track_kb(track_id, user, role=role, uid=call.from_user.id))


@router.callback_query(F.data.startswith("mss:save:"))
async def save(call, user: dict, role: str) -> None:
    if not features.enabled("music_search"):
        await call.answer("Поиск музыки отключён.", show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    changed = music.toggle_saved(user, track_id)
    if changed is None:
        await call.answer(f"Лимит избранного: {music.MAX_SAVED}.", show_alert=True)
        return
    await storage.save(call.from_user.id)
    await call.answer("Добавлено в избранное" if changed else "Убрано из избранного")
    track = await musicsearch.catalog_get(track_id)
    await _edit_or_send(call, search.track_card_text(track),
                    await search.track_kb(track_id, user, role=role, uid=call.from_user.id))


@router.callback_query(F.data.startswith("mss:add:"))
async def add_to_playlist(call) -> None:
    if not features.enabled("music_search"):
        await call.answer("Поиск музыки отключён.", show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    playlists = await social.user_playlists(call.from_user.id)
    rows = [[InlineKeyboardButton(
        text=f"{'➖' if track_id in item['tracks'] else '➕'} {item['name'][:45]}",
        callback_data=f"mss:toggle:{item['id']}:{track_id}"
    )] for item in playlists]
    rows.append([InlineKeyboardButton(text="➕ Новый плейлист",
                                      callback_data=f"mss:newfor:{track_id}")])
    rows.append(_back(f"msc:track:{track_id}"))
    await call.answer()
    text = ("Выберите плейлист:" if playlists
            else "У вас пока нет плейлистов. Введите название — плейлист "
                 "будет создан, и трек добавится в него сразу.")
    await _edit_or_send(call, text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("mss:toggle:"))
async def toggle_track(call) -> None:
    _, _, playlist_id, track_id = call.data.split(":", 3)
    changed = await social.toggle_public_track(playlist_id, call.from_user.id, track_id)
    if changed is None:
        await call.answer("Нет доступа или плейлист заполнен.", show_alert=True)
        return
    await call.answer("Трек добавлен" if changed else "Трек убран")
    playlists = await social.user_playlists(call.from_user.id)
    rows = [[InlineKeyboardButton(
        text=f"{'➖' if track_id in item['tracks'] else '➕'} {item['name'][:45]}",
        callback_data=f"mss:toggle:{item['id']}:{track_id}"
    )] for item in playlists]
    rows.extend([[InlineKeyboardButton(text="➕ Новый плейлист",
                                       callback_data=f"mss:newfor:{track_id}")],
                 _back(f"msc:track:{track_id}")])
    await _edit_or_send(call, "Выберите плейлист:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "mss:list")
async def playlists(call) -> None:
    if not features.enabled("music_search"):
        await call.answer("Поиск музыки отключён.", show_alert=True)
        return
    own = await social.user_playlists(call.from_user.id)
    rows = [[InlineKeyboardButton(
        text=f"{'🌐' if item['is_public'] else '🔒'} {item['name'][:40]} ({len(item['tracks'])})",
        callback_data=f"mss:pl:{item['id']}"
    )] for item in own]
    rows.append([InlineKeyboardButton(text="➕ Новый плейлист", callback_data="mss:new")])
    rows.append([InlineKeyboardButton(text="🏆 Публичные плейлисты", callback_data="mss:toppl")])
    rows.append(_back())
    await call.answer()
    await _edit_or_send(call, "📚 <b>Мои плейлисты</b>" + ("\n\nПока пусто." if not own else ""),
                    InlineKeyboardMarkup(inline_keyboard=rows))


async def _ask_name(call, state, track_id: str = "") -> None:
    await state.set_state(Form.public_playlist_name)
    await state.update_data(music_pending_track=track_id)
    await call.answer()
    await _edit_or_send(call, "Введите название нового публичного плейлиста (до 60 символов):",
                    InlineKeyboardMarkup(inline_keyboard=[_back("mss:list")]))


@router.callback_query(F.data == "mss:new")
async def new_playlist(call, state) -> None:
    await _ask_name(call, state)


@router.callback_query(F.data.startswith("mss:newfor:"))
async def new_playlist_for(call, state) -> None:
    await _ask_name(call, state, call.data.split(":", 2)[2])


@router.message(Form.public_playlist_name)
async def create_playlist(message: Message, state) -> None:
    if not features.enabled("music_search"):
        await state.clear()
        return
    if (message.text or "").strip().lower() == "/cancel":
        await state.clear()
        await message.answer("Создание плейлиста отменено.", reply_markup=search.menu_kb())
        return
    data = await state.get_data()
    item = await social.create_public_playlist(message.from_user.id, message.text or "")
    await state.clear()
    if not item:
        await message.answer("❌ Достигнут лимит плейлистов.", reply_markup=search.menu_kb())
        return
    track_id = str(data.get("music_pending_track") or "")
    if track_id:
        await social.toggle_public_track(item["id"], message.from_user.id, track_id)
    await message.answer(f"✅ Плейлист «{esc(item['name'])}» создан.",
                         reply_markup=search.menu_kb())


@router.callback_query(F.data.startswith("mss:pl:"))
async def playlist(call) -> None:
    playlist_id = call.data.split(":", 2)[2]
    item = await social.public_playlist_view(playlist_id, call.from_user.id)
    if not item:
        await call.answer("Плейлист недоступен.", show_alert=True)
        return
    await call.answer()
    await _render_playlist(call, item)


async def _render_playlist(call, item: dict, offset: int = 0) -> None:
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
        row = [InlineKeyboardButton(text=f"▶️ {search.track_label(full)[:40]}",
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
                text="◀️ Предыдущие", callback_data=f"mss:plpage:{playlist_id}:{max(0, offset - 50)}"))
        if offset + 50 < total:
            nav.append(InlineKeyboardButton(
                text="Следующие ▶️", callback_data=f"mss:plpage:{playlist_id}:{offset + 50}"))
        if nav:
            rows.append(nav)
    if tracks and offset == 0:
        rows.append([InlineKeyboardButton(text="▶️ Слушать всё",
                                          callback_data=f"mss:playall:{playlist_id}")])
    rows.append([InlineKeyboardButton(text=f"❤️ {item['likes']}",
                                      callback_data=f"mss:pllike:{playlist_id}"),
                 InlineKeyboardButton(text=f"👁 {item['views']}", callback_data="msc:noop")])
    rows.append([InlineKeyboardButton(text="✈️ Поделиться",
                                      switch_inline_query=f"playlist:{playlist_id}")])
    if owner:
        rows.append([InlineKeyboardButton(text="🗑 Очистить плейлист",
                                          callback_data=f"mss:plclr:{playlist_id}")])
        rows.append([InlineKeyboardButton(text="🗑 Удалить плейлист",
                                          callback_data=f"mss:pldel:{playlist_id}")])
    rows.append(_back("mss:list" if owner else "mss:toppl"))
    text = (f"🎶 <b>{esc(item['name'])}</b>\n"
            f"Треков: {len(item['tracks'])} · 👁 {item['views']} · 👍 {item['likes']}\n\n"
            + (search._tracks_text(tracks) or "Пока нет доступных треков."))
    await _edit_or_send(call, text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("mss:plpage:"))
async def playlist_page(call) -> None:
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
        await call.answer("Плейлист недоступен.", show_alert=True)
        return
    await call.answer()
    await _render_playlist(call, item, int(offset))


@router.callback_query(F.data.startswith("mss:playall:"))
async def playlist_play_all(call, user: dict, state) -> None:
    playlist_id = call.data.split(":", 2)[2]
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if not item:
        await call.answer("Плейлист недоступен.", show_alert=True)
        return
    queue = [str(track_id) for track_id in item["tracks"] if track_id]
    if not queue:
        await call.answer("В плейлисте нет треков.", show_alert=True)
        return
    await call.answer()
    await _set_queue(state, _queue_page_key("playlist", playlist_id), queue)
    await state.update_data(music_queue=queue, music_queue_index=0)
    await search.send_track(call, user, queue[0])
    if len(queue) > 1:
        track = await musicsearch.catalog_get(queue[0])
        if track:
            await call.bot.send_message(
                call.from_user.id, search.track_card_text(track),
                reply_markup=await search.track_kb(
                    queue[0], user, role=None, uid=call.from_user.id,
                    next_cb="msc:next",
                ),
            )


@router.callback_query(F.data.startswith("mss:plrem:"))
async def playlist_remove_track(call) -> None:
    _, _, playlist_id, track_id = call.data.split(":", 3)
    changed = await social.toggle_public_track(playlist_id, call.from_user.id, track_id)
    if changed is None:
        await call.answer("Удалить трек может только владелец.", show_alert=True)
        return
    await call.answer("Трек убран из плейлиста" if not changed else "Трек добавлен в плейлист")
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if item:
        await _render_playlist(call, item)


@router.callback_query(F.data.startswith("mss:plclr:"))
async def playlist_clear(call) -> None:
    playlist_id = call.data.split(":", 2)[2]
    if not await social.clear_public_playlist(playlist_id, call.from_user.id):
        await call.answer("Очистить может только владелец.", show_alert=True)
        return
    await call.answer("Плейлист очищен")
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if item:
        await _render_playlist(call, item)


@router.callback_query(F.data.startswith("mss:pllike:"))
async def playlist_like(call) -> None:
    playlist_id = call.data.split(":", 2)[2]
    active = await social.toggle_playlist_like(playlist_id, call.from_user.id)
    if active is None:
        await call.answer("Плейлист недоступен.", show_alert=True)
        return
    await call.answer("Лайк поставлен" if active else "Лайк убран")
    item = await social.public_playlist_view(playlist_id, call.from_user.id, count_view=False)
    if item:
        await _render_playlist(call, item)


@router.callback_query(F.data.startswith("mss:pldel:"))
async def playlist_delete(call) -> None:
    playlist_id = call.data.split(":", 2)[2]
    if not await social.delete_public_playlist(playlist_id, call.from_user.id):
        await call.answer("Удалить может только владелец.", show_alert=True)
        return
    await call.answer("Плейлист удалён")
    await _edit_or_send(call, "🗑 Плейлист удалён.", search.menu_kb())


@router.callback_query(F.data == "mss:tops")
async def tops(call, state) -> None:
    tracks = await social.top_tracks(_PAGE_SIZE)
    queue = [str(item["id"]) for item in tracks if item.get("id")]
    await _set_queue(state, _queue_page_key("tops", 1), queue)
    await call.answer()
    await _edit_or_send(call, "🏆 <b>Топ треков</b>\n\n" +
                    (search._tracks_text(tracks) or "Пока нет прослушиваний."),
                    search._tracks_kb(tracks, back="msc:menu"))


@router.callback_query(F.data == "mss:toppl")
async def top_playlists(call) -> None:
    items = await social.top_playlists(20)
    rows = [[InlineKeyboardButton(text=f"🎶 {item['name'][:40]} · 👍 {item['likes']}",
                                  callback_data=f"mss:pl:{item['id']}")] for item in items]
    rows.append(_back())
    await call.answer()
    await _edit_or_send(call, "🏆 <b>Публичные плейлисты</b>" +
                    ("\n\nПока пусто." if not items else ""),
                    InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "mss:profile")
async def profile(call, user: dict) -> None:
    value = social.profile(user)
    numbers = await social.stats(user, call.from_user.id)
    text = (
        "👤 <b>Музыкальный профиль</b>\n\n"
        f"Прослушано: {numbers['played']}\nЛайков: {numbers['likes']}\n"
        f"Избранное: {numbers['saved']}\nПлейлисты: {numbers['playlists']}\n"
        f"Видимость: {'скрыт' if value['hidden'] else 'виден'}\n"
        f"О себе: {esc(value['about']) if value['about'] else 'не заполнено'}"
    )
    await call.answer()
    await _edit_or_send(call, text, InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ О себе", callback_data="mss:about")],
        [InlineKeyboardButton(text="🙈 Показывать профиль" if value["hidden"] else "🙈 Скрыть профиль",
                              callback_data="mss:visible")],
        _back(),
    ]))


@router.callback_query(F.data == "mss:visible")
async def visible(call, user: dict) -> None:
    social.set_profile(user, hidden=not social.profile(user)["hidden"])
    await storage.save(call.from_user.id)
    await call.answer("Настройка сохранена")
    await profile(call, user)


@router.callback_query(F.data == "mss:about")
async def about(call, state) -> None:
    await state.set_state(Form.music_about)
    await call.answer()
    await _edit_or_send(call, "Введите текст «О себе» (до 500 символов):",
                    InlineKeyboardMarkup(inline_keyboard=[_back("mss:profile")]))


@router.message(Form.music_about)
async def take_about(message: Message, user: dict, state) -> None:
    if (message.text or "").strip().lower() == "/cancel":
        await state.clear()
        await message.answer("Изменение профиля отменено.", reply_markup=search.menu_kb())
        return
    social.set_profile(user, about=message.text or "")
    await storage.save(message.from_user.id)
    await state.clear()
    await message.answer("✅ Профиль обновлён.", reply_markup=search.menu_kb())
