"""Поиск и прослушивание внешнего музыкального каталога (6.0.0).

Постоянно сохраняются только метаданные и Telegram ``file_id``. Байты аудио
живут в памяти лишь на время отправки. Раздел личных файлов остаётся в
``handlers/music.py`` и здесь не изменяется.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import logging
import os
import secrets as secrets_module
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InlineQueryResultCachedAudio,
    InputTextMessageContent,
    Message,
)

from .. import features, i18n, music, music_social as social, musicsearch, shortener, storage, subscription
from ..states import Form
from ..textutils import esc
from ..tg import safe_edit

log = logging.getLogger("radar.handlers.music_search")
router = Router(name="music_search")


def _tr(lang: str, key: str, russian: str) -> str:
    return i18n.t(key, lang, russian)
_downloads = asyncio.Semaphore(2)
DOWNLOAD_TIMEOUT = 360
# Сколько секунд ждать завершения синхронного потока yt-dlp после отмены
# asyncio.wait_for: сам yt-dlp не умеет прерываться через CancelledError,
# поэтому сверху ограничиваем время жизни потока, а не только корутины.
YTDLP_THREAD_GRACE = 15
_PAGE_SIZE = 50


def _callback_safe(text: str, limit: int = 58) -> str:
    """Обрезать строку так, чтобы UTF-8 байт в callback_data не превышали limit."""
    raw = str(text or "")
    encoded = raw.encode("utf-8")
    if len(encoded) <= limit:
        return raw
    return encoded[:limit].decode("utf-8", "ignore")


def menu_kb(lang: str = i18n.DEFAULT) -> InlineKeyboardMarkup:
    """Статичная главная клавиатура каталога (для возвратов без счётчика)."""
    tr = lambda key, ru: _tr(lang, key, ru)
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=tr("msc.top", "🏆 Топ"), callback_data="mss:tops"),
         InlineKeyboardButton(text=tr("msc.favorites", "⭐ Избранное"),
                              callback_data="msc:saved")],
        [InlineKeyboardButton(text=tr("msc.search", "🔍 Поиск"), callback_data="msc:ask")],
        [InlineKeyboardButton(text=tr("msc.playlists", "🎵 Плейлисты"),
                              callback_data="mss:list")],
        [InlineKeyboardButton(text=tr("msc.history", "🕘 История"),
                              callback_data="msc:history"),
         InlineKeyboardButton(text=tr("msc.random", "🎲 Случайный"),
                              callback_data="msc:random")],
        [InlineKeyboardButton(text=tr("msc.top_playlists", "🏆 Топ плейлистов"),
                              callback_data="mss:toppl")],
        [InlineKeyboardButton(text=tr("msc.profile", "👤 Профиль"),
                              callback_data="mss:profile"),
         InlineKeyboardButton(text=tr("msc.help", "ℹ️ Помощь"), callback_data="msc:help")],
        [InlineKeyboardButton(text=tr("msc.to_my_music", "◀️ К моей музыке"),
                              callback_data="mus:menu")],
    ])


async def menu_kb_full(user_id: str | int, lang: str = i18n.DEFAULT) -> InlineKeyboardMarkup:
    """Главная клавиатура со счётчиком плейлистов, как в not_a_music."""
    playlists = await social.user_playlists(user_id)
    tr = lambda key, ru: _tr(lang, key, ru)
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=tr("msc.top", "🏆 Топ"), callback_data="mss:tops"),
         InlineKeyboardButton(text=tr("msc.favorites", "⭐ Избранное"),
                              callback_data="msc:saved")],
        [InlineKeyboardButton(text=tr("msc.search", "🔍 Поиск"), callback_data="msc:ask")],
        [InlineKeyboardButton(text=tr("msc.playlists_count", "🎵 Плейлисты ({n})")
                              .format(n=len(playlists)), callback_data="mss:list")],
        [InlineKeyboardButton(text=tr("msc.history", "🕘 История"),
                              callback_data="msc:history"),
         InlineKeyboardButton(text=tr("msc.random", "🎲 Случайный"),
                              callback_data="msc:random")],
        [InlineKeyboardButton(text=tr("msc.top_playlists", "🏆 Топ плейлистов"),
                              callback_data="mss:toppl")],
        [InlineKeyboardButton(text=tr("msc.profile", "👤 Профиль"),
                              callback_data="mss:profile"),
         InlineKeyboardButton(text=tr("msc.help", "ℹ️ Помощь"), callback_data="msc:help")],
        [InlineKeyboardButton(text=tr("msc.to_my_music", "◀️ К моей музыке"),
                              callback_data="mus:menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def menu_text(lang: str = i18n.DEFAULT) -> str:
    return _tr(
        lang, "msc.menu_text",
        "🎧 <b>Музыкальный каталог</b>\n\n"
        "Ищите бесплатные записи SoundCloud; при недоступности используется "
        "YouTube. Нажмите на трек, чтобы прослушать его в Telegram."
    )


def _enabled() -> bool:
    return features.enabled("music_search")


def track_label(track: dict[str, Any], lang: str = i18n.DEFAULT) -> str:
    return musicsearch.track_display_name(
        str(track.get("artist") or ""),
        str(track.get("title") or _tr(lang, "mus.track", "Трек"))
    ) or _tr(lang, "mus.track", "Трек")


def track_card_text(track: dict[str, Any] | None,
                    lang: str = i18n.DEFAULT) -> str:
    """Текст карточки трека: название и длительность."""
    if not track:
        return _tr(lang, "msc.track_unavailable", "🎵 <b>Трек недоступен</b>")
    duration = int(track.get("duration") or 0)
    length = f"\n⏱ {duration // 60}:{duration % 60:02d}" if duration else ""
    return f"🎵 <b>{esc(track_label(track, lang))}</b>{length}"


async def track_kb(track_id: str, user: dict, *, back: str = "msc:menu",
                   next_cb: str | None = None, role: str | None = None,
                   uid: str | int | None = None,
                   lang: str = i18n.DEFAULT) -> InlineKeyboardMarkup:
    uid_key = str(uid if uid is not None else (user.get("id") or user.get("uid") or ""))
    state = await social.reaction_state(track_id, uid_key)
    saved = track_id in music.saved_tracks(user)
    local = music.find_by_source(user, track_id)
    tr = lambda key, ru: _tr(lang, key, ru)
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=tr("msc.listen", "▶️ Слушать"),
                              callback_data=f"msc:play:{track_id}")],
        [InlineKeyboardButton(
            text=f"{'❤️' if state['liked'] else '🤍'} {state['likes']}",
            callback_data=f"mss:like:{track_id}"),
         InlineKeyboardButton(
            text=f"{'💔' if state['disliked'] else '👎'} {state['dislikes']}",
            callback_data=f"mss:dislike:{track_id}"),
         InlineKeyboardButton(text=f"👁 {state['views']}", callback_data="msc:noop")],
        [InlineKeyboardButton(text=tr("msc.remove_fav", "⭐ Убрать")
                              if saved else tr("msc.add_fav", "⭐ В избранное"),
                              callback_data=f"mss:save:{track_id}"),
         InlineKeyboardButton(text=tr("msc.add_playlist", "➕ В плейлист"),
                              callback_data=f"mss:add:{track_id}")],
    ]
    if local:
        # Трек уже в локальной библиотеке: предлагаем и локальные плейлисты.
        for idx, pl in enumerate(music.playlists_of(user)):
            mark = "➖" if local["id"] in (pl.get("tracks") or []) else "➕"
            rows.append([InlineKeyboardButton(
                text=tr("msc.local_playlist", "{mark} «{name}» (мои треки)")
                    .format(mark=mark, name=pl['name'][:30]),
                callback_data=f"mss:localpl:{idx}:{track_id}")])
    if subscription.active(user, role):
        if local:
            rows.append([InlineKeyboardButton(
                text=tr("msc.already_local", "✅ Уже в «Моих треках»"),
                callback_data="msc:noop")])
        else:
            rows.append([InlineKeyboardButton(
                text=tr("msc.save_local", "💾 Сохранить в мои треки"),
                callback_data=f"mss:tolocal:{track_id}")])
    if next_cb:
        rows.append([InlineKeyboardButton(
            text=tr("msc.listen_next", "▶️ Слушать следующий"), callback_data=next_cb)])
    rows.append([InlineKeyboardButton(text=tr("msc.share", "✈️ Поделиться"),
                                      switch_inline_query=f"track:{track_id}")])
    rows.append([InlineKeyboardButton(text=tr("msc.back", "◀️ Назад"),
                                      callback_data=back)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _tracks_text(tracks: list[dict[str, Any]],
                 lang: str = i18n.DEFAULT) -> str:
    lines = []
    for index, track in enumerate(tracks, 1):
        duration = int(track.get("duration") or 0)
        length = f" · {duration // 60}:{duration % 60:02d}" if duration else ""
        lines.append(f"{index}. {esc(track_label(track, lang))}{length}")
    return "\n".join(lines)


def _tracks_kb(tracks: list[dict[str, Any]], *, page: int = 1,
               has_next: bool = False, back: str = "msc:menu",
               lang: str = i18n.DEFAULT) -> InlineKeyboardMarkup:
    tr = lambda key, ru: _tr(lang, key, ru)
    rows = [[InlineKeyboardButton(text=f"🎵 {track_label(track, lang)[:55]}",
                                  callback_data=f"msc:track:{track['id']}")]
            for track in tracks if track.get("id")]
    if page > 1 or has_next:
        nav = []
        if page > 1:
            nav.append(InlineKeyboardButton(text="◀️", callback_data=f"msc:page:{page - 1}"))
        nav.append(InlineKeyboardButton(text=tr("msc.page", "Стр. {page}")
                                        .format(page=page), callback_data="msc:noop"))
        if has_next:
            nav.append(InlineKeyboardButton(text="▶️", callback_data=f"msc:page:{page + 1}"))
        rows.append(nav)
    rows.append([InlineKeyboardButton(text=tr("msc.catalog", "◀️ Каталог"),
                                      callback_data=back)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _queue_page_key(prefix: str, page: int) -> str:
    """Ключ очереди в FSM: страницы не перемешивают чужие списки."""
    return f"music_queue:{prefix}:{page}"


async def _set_queue(state, key: str, queue: list[str], index: int = 0) -> None:
    if state is None:
        return
    await state.update_data(**{
        "music_queue": queue,
        "music_queue_index": index,
        "music_queue_key": key,
    })


async def _show_search(target: Message | Any, query: str, page: int = 1,
                       *, edit: bool = False, state=None,
                       lang: str = i18n.DEFAULT) -> None:
    client = musicsearch.MusicSearchClient(metadata=musicsearch.catalog_get)
    tr = lambda key, ru: _tr(lang, key, ru)
    try:
        result = await client.search_track(query, page=page)
    except Exception as exc:  # noqa: BLE001
        log.info("Музыкальный поиск недоступен: %s", exc)
        text = tr("msc.catalog_unavailable",
                  "❌ Каталог сейчас недоступен. Попробуйте ещё раз немного позже.")
        if edit:
            await safe_edit(target, text, menu_kb(lang))
        else:
            await target.answer(text, reply_markup=menu_kb(lang))
        return
    tracks = result.get("items") or []
    await musicsearch.catalog_merge(tracks)
    if not tracks:
        text = tr("msc.not_found", "😔 По запросу «{query}» ничего не найдено.")\
            .format(query=esc(query))
    else:
        text = f"🔍 <b>{esc(query)}</b>\n\n{_tracks_text(tracks, lang)}"
    last_page = int((result.get("paginationInfo") or {}).get("lastPage") or page)
    markup = _tracks_kb(tracks, page=page, has_next=last_page > page, lang=lang)
    if state is not None:
        await state.update_data(music_query=query)
        await _set_queue(
            state,
            _queue_page_key("search", page),
            [str(item.get("id") or "") for item in tracks if item.get("id")],
        )
    if edit:
        await safe_edit(target, text, markup)
    else:
        await target.answer(text, reply_markup=markup)


@router.message(Command("findmusic", "catalog"))
async def cmd_catalog(message: Message, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await message.answer(_tr(lang, "msc.disabled_admin",
                                 "🎧 Поиск музыки отключён администратором."))
        return
    query = (message.text or "").split(maxsplit=1)
    if len(query) > 1 and query[1].strip():
        social.remember_query(user, query[1])
        await state.update_data(music_query=query[1].strip())
        await storage.save(message.from_user.id)
        await _show_search(message, query[1].strip(), state=state, lang=lang)
        return
    await message.answer(menu_text(lang), reply_markup=menu_kb(lang))


@router.callback_query(F.data == "msc:menu")
async def catalog_menu(call, state) -> None:
    await state.clear()
    if not _enabled():
        await call.answer(i18n.t("msc.disabled_alert", i18n.DEFAULT,
                                 "Поиск музыки отключён."), show_alert=True)
        return
    lang = i18n.language_of(storage.get_user(call.from_user.id))
    await call.answer()
    await safe_edit(call, menu_text(lang), await menu_kb_full(call.from_user.id, lang))


@router.callback_query(F.data == "msc:noop")
async def noop(call) -> None:
    await call.answer()


@router.callback_query(F.data == "msc:ask")
async def ask_query(call, user: dict) -> None:
    if not _enabled():
        await call.answer(_tr(i18n.language_of(user), "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr(lang, key, ru)
    queries = social.recent_queries(user)
    rows: list[list[InlineKeyboardButton]] = []
    for index, item in enumerate(queries):
        rows.append([InlineKeyboardButton(
            text=f"🔁 {item[:35]}",
            callback_data=f"msc:q:{index}")])
    rows.append([InlineKeyboardButton(text=tr("msc.new_query", "✏️ Новый запрос"),
                                      callback_data="msc:typed")])
    rows.append([InlineKeyboardButton(text=tr("msc.catalog", "◀️ Каталог"),
                                      callback_data="msc:cancel")])
    await call.answer()
    await safe_edit(call,
                    tr("msc.search_prompt",
                       "🔍 <b>Поиск</b>\n\nНажмите недавний запрос или введите новый."),
                    InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("msc:q:"))
async def quick_query(call, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    # Индекс в списке недавних запросов, а не обрезанный текст: иначе
    # длинный запрос (до MAX_QUERY=200) сохранялся в истории усечённым.
    raw = call.data.split(":", 2)[2].strip()
    if raw.isdigit():
        queries = social.recent_queries(user)
        index = int(raw)
        query = queries[index] if 0 <= index < len(queries) else ""
    else:
        query = raw
    if not query:
        await call.answer(_tr(lang, "msc.stale_query",
                              "Запрос устарел — введите новый."), show_alert=True)
        return
    social.remember_query(user, query)
    await state.update_data(music_query=query)
    await storage.save(call.from_user.id)
    await call.answer()
    await _show_search(call, query, edit=True, state=state, lang=lang)


@router.callback_query(F.data == "msc:typed")
async def typed_query(call, state) -> None:
    lang = i18n.language_of(storage.get_user(call.from_user.id))
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    await state.set_state(Form.music_query)
    await call.answer()
    await safe_edit(call, _tr(lang, "msc.type_query",
                              "🔍 Введите исполнителя и название трека:"),
                    InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(text=_tr(lang, "msc.cancel", "◀️ Отмена"),
                                             callback_data="msc:cancel")
                    ]]))


@router.callback_query(F.data == "msc:cancel")
async def cancel(call, state) -> None:
    await state.clear()
    await call.answer()
    lang = i18n.language_of(storage.get_user(call.from_user.id))
    await safe_edit(call, menu_text(lang), await menu_kb_full(call.from_user.id, lang))


@router.message(Form.music_query)
async def take_query(message: Message, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await state.clear()
        return
    if (message.text or "").strip().lower() == "/cancel":
        await state.clear()
        await message.answer(_tr(lang, "msc.query_cancelled", "Поиск отменён."),
                             reply_markup=menu_kb(lang))
        return
    query = (message.text or "").strip()[:musicsearch.MusicSearchClient.MAX_QUERY]
    if not query:
        await message.answer(_tr(lang, "msc.enter_query", "Введите текст запроса."))
        return
    social.remember_query(user, query)
    await state.update_data(music_query=query)
    await _show_search(message, query, state=state, lang=lang)


@router.callback_query(F.data.startswith("msc:page:"))
async def search_page(call, state) -> None:
    lang = i18n.language_of(storage.get_user(call.from_user.id))
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    raw_page = call.data.rsplit(":", 1)[1]
    if not raw_page.isdigit():
        await call.answer(_tr(lang, "mus.stale", "Запрос устарел."), show_alert=True)
        return
    page = max(1, int(raw_page))
    query = str((await state.get_data()).get("music_query") or "")
    await call.answer()
    if not query:
        await safe_edit(call, _tr(lang, "msc.stale_retry",
                                  "Запрос устарел. Найдите трек ещё раз."),
                        menu_kb(lang))
        return
    await _show_search(call, query, page, edit=True, state=state, lang=lang)


@router.callback_query(F.data == "msc:next")
async def play_next(call, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    data = await state.get_data()
    queue = list(data.get("music_queue") or [])
    index = int(data.get("music_queue_index") or 0) + 1
    if index >= len(queue):
        await call.answer(_tr(lang, "msc.last_track",
                              "Это последний трек в выдаче."), show_alert=True)
        return
    await state.update_data(music_queue_index=index)
    track_id = str(queue[index])
    await call.answer()
    await send_track(call, user, track_id)
    track = await musicsearch.catalog_get(track_id)
    if track:
        next_cb = "msc:next" if index < len(queue) - 1 else None
        await call.bot.send_message(
            call.from_user.id, track_card_text(track, lang),
            reply_markup=await track_kb(track_id, user, role=None,
                                       uid=call.from_user.id, next_cb=next_cb,
                                       lang=lang),
        )


@router.callback_query(F.data.startswith("msc:track:"))
async def track_card(call, user: dict, role: str, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    track = await musicsearch.catalog_get(track_id)
    if not track:
        await call.answer(_tr(lang, "msc.meta_stale",
                              "Метаданные устарели, повторите поиск."), show_alert=True)
        return
    data = await state.get_data()
    queue = [str(item) for item in (data.get("music_queue") or []) if item]
    index = queue.index(track_id) if track_id in queue else -1
    next_cb = "msc:next" if 0 <= index < len(queue) - 1 else None
    if index >= 0:
        await state.update_data(music_queue_index=index)
    await call.answer()
    await safe_edit(call, track_card_text(track, lang),
                    await track_kb(track_id, user, role=role,
                                   uid=call.from_user.id, next_cb=next_cb,
                                   lang=lang))


async def send_track(call, user: dict, track_id: str) -> None:
    """Отдать file_id либо скачать во временный буфер и закэшировать ответ."""
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    track = await musicsearch.catalog_get(track_id)
    if not track:
        await call.answer(_tr(lang, "msc.track_not_found",
                              "Трек не найден. Повторите поиск."), show_alert=True)
        return
    await call.answer()
    chat_id = call.message.chat.id if call.message else call.from_user.id
    cached = await musicsearch.file_id_get(track_id)
    caption = f"🎵 {esc(track_label(track, lang))}"
    if cached:
        try:
            await call.bot.send_audio(
                chat_id, cached, caption=caption,
                title=str(track.get("title") or _tr(lang, "mus.track", "Трек"))[:64],
                performer=str(track.get("artist") or "")[:64] or None,
                duration=int(track.get("duration") or 0) or None,
                request_timeout=600,
            )
        except Exception as exc:  # file_id мог устареть или быть отклонён.
            log.info("Кэшированный file_id %s не принят: %s", track_id, exc)
            await musicsearch.file_id_forget(track_id)
        else:
            social.record_history(user, track_id)
            await social.register_view(track_id)
            await storage.save(call.from_user.id)
            return

    progress = await call.bot.send_message(
        chat_id, _tr(lang, "msc.picking_audio", "⏳ Подбираю аудиодорожку…"))
    reporter = musicsearch.TelegramProgressReporter(progress.edit_text,
                                                    track_label(track, lang))
    try:
        async with _downloads:
            client = musicsearch.MusicSearchClient(metadata=musicsearch.catalog_get)
            buffer = await _bounded_download(
                client, track_id, reporter.update
            )
        try:
            payload = buffer.getvalue()
            if not payload or len(payload) > musicsearch.MAX_DOWNLOAD_BYTES:
                raise musicsearch.TrackUnavailable("недопустимый размер аудио")
            ext = str(getattr(buffer, "ext", "") or "bin").lower().lstrip(".")
            filename = f"{track_label(track, lang)[:80] or 'track'}.{ext}"
            if ext in ("mp3", "m4a"):
                sent = await call.bot.send_audio(
                    chat_id, BufferedInputFile(payload, filename=filename), caption=caption,
                    title=str(track.get("title") or _tr(lang, "mus.track", "Трек"))[:64],
                    performer=str(track.get("artist") or "")[:64] or None,
                    duration=int(track.get("duration") or 0) or None,
                    request_timeout=600,
                )
            else:
                # WebM/Opus и другие контейнеры не выдаём за MP3: Telegram
                # получит документ с настоящим расширением.
                sent = await call.bot.send_document(
                    chat_id, BufferedInputFile(payload, filename=filename), caption=caption,
                    request_timeout=600,
                )
        finally:
            buffer.close()
    except (TimeoutError, asyncio.TimeoutError):
        await progress.edit_text(_tr(lang, "msc.slow_download",
                                     "⏱ Загрузка заняла слишком много времени. "
                                     "Попробуйте позже."))
        return
    except Exception as exc:  # noqa: BLE001
        log.info("Трек %s не скачан: %s", track_id, exc)
        await progress.edit_text(
            _tr(lang, "msc.download_failed",
                "❌ Не удалось получить полноценную бесплатную запись. "
                "Возможны DRM, премиум-превью или ограничение источника.")
        )
        return
    file_id = (getattr(getattr(sent, "audio", None), "file_id", "")
               or getattr(getattr(sent, "document", None), "file_id", ""))
    if file_id:
        await musicsearch.file_id_set(track_id, file_id)
    social.record_history(user, track_id)
    await social.register_view(track_id)
    await storage.save(call.from_user.id)
    try:
        await progress.delete()
    except Exception:  # noqa: BLE001
        pass


@router.callback_query(F.data.startswith("msc:play:"))
async def play(call, user: dict) -> None:
    await send_track(call, user, call.data.split(":", 2)[2])


async def _bounded_download(client, track_id: str, *args, **kwargs):
    """Ограничить время загрузки, включая синхронный поток yt-dlp.

    ``asyncio.wait_for`` отменяет только корутину, а ``run_in_executor``
    внутри ``musicsearch`` продолжает блокировать поток пула. Дополнительно
    ограничиваем ожидание завершения задачи и убираем её из активных, чтобы
    не копить зависшие задачи и не держать семафор `_downloads`.
    """
    task = asyncio.ensure_future(client.download_track(track_id, *args, **kwargs))
    try:
        return await asyncio.wait_for(asyncio.shield(task), timeout=DOWNLOAD_TIMEOUT)
    except (TimeoutError, asyncio.TimeoutError):
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=YTDLP_THREAD_GRACE)
        except (TimeoutError, asyncio.TimeoutError, asyncio.CancelledError):
            pass
        raise


async def _download_track_payload(call, track_id: str):
    """Скачать трек каталога в буфер; None — недоступен."""
    client = musicsearch.MusicSearchClient(metadata=musicsearch.catalog_get)
    buffer = None
    try:
        async with _downloads:
            buffer = await _bounded_download(client, track_id)
        payload = buffer.getvalue()
        if not payload or len(payload) > musicsearch.MAX_DOWNLOAD_BYTES:
            return None, "недопустимый размер аудио"
        ext = str(getattr(buffer, "ext", "") or "").lower().lstrip(".")
        ext = f".{ext}" if ext else ""
        if ext not in music.SUPPORTED_EXT:
            ext = ".mp3"
        return payload, ext
    except Exception as exc:  # noqa: BLE001
        log.info("Трек %s не скачан для сохранения: %s", track_id, exc)
        return None, "источник недоступен"
    finally:
        if buffer is not None:
            try:
                buffer.close()
            except Exception:  # noqa: BLE001
                pass


@router.callback_query(F.data.startswith("mss:tolocal:"))
async def save_to_local(call, user: dict, role: str, state=None) -> None:
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr(lang, key, ru)
    if not _enabled():
        await call.answer(tr("msc.disabled_alert", "Поиск музыки отключён."), show_alert=True)
        return

    if not subscription.active(user, role):
        await call.answer(tr("msc.subscription_only",
                             "Сохранение в личную библиотеку — только по подписке."),
                          show_alert=True)
        return
    if len(music.tracks_of(user)) >= music.track_limit(user, role):
        await call.answer(tr("msc.storage_full",
                             "Хранилище заполнено ({n} треков).")
                          .format(n=music.track_limit(user, role)),
                          show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    track = await musicsearch.catalog_get(track_id)
    if not track:
        await call.answer(_tr(lang, "msc.track_not_found",
                              "Трек не найден. Повторите поиск."), show_alert=True)
        return
    await call.answer(_tr(lang, "msc.saving", "Сохраняю…"))
    if call.message:
        try:
            await call.message.edit_text(_tr(lang, "msc.saving_local",
                                             "⏳ Сохраняю трек в личную библиотеку…"))
        except Exception:  # noqa: BLE001
            pass
    payload, ext = await _download_track_payload(call, track_id)
    if payload is None:
        if call.message:
            try:
                await call.message.edit_text(_tr(lang, "msc.save_failed",
                                                 "❌ Не удалось сохранить: источник недоступен."))
            except Exception:  # noqa: BLE001
                pass
        return
    # Повторная проверка квоты после скачивания: пока шёл поиск аудио,
    # пользователь мог добавить треки из другого чата или потерять подписку.
    if len(music.tracks_of(user)) >= music.track_limit(user, role):
        if call.message:
            try:
                await call.message.edit_text(_tr(lang, "msc.not_saved",
                                                 "❌ Хранилище заполнено — трек не сохранён."))
            except Exception:  # noqa: BLE001
                pass
        return
    new_id = secrets_module.token_hex(8)
    if not music.add_track(user, new_id, name=str(track.get("title") or _tr(lang, "mus.track", "Трек")),
                           ext=ext, size=len(payload), artist=str(track.get("artist") or ""),
                           title=str(track.get("title") or ""), source=track_id):
        if call.message:
            try:
                await call.message.edit_text(_tr(lang, "msc.not_saved",
                                                 "❌ Хранилище заполнено — трек не сохранён."))
            except Exception:  # noqa: BLE001
                pass
        return
    await _set_queue(state, _queue_page_key("local", 0), [new_id])
    await music.store(new_id, ext, payload)
    await storage.save(call.from_user.id)
    text = _tr(lang, "msc.saved_local",
               "✅ Сохранено в «Мои треки»: <b>{label}</b>\n{describe}") \
        .format(label=esc(track_label(track, lang))[:80],
                describe=music.describe(user, role))
    if call.message:
        try:
            await call.message.edit_text(text)
        except Exception:  # noqa: BLE001
            await call.bot.send_message(call.from_user.id, text)
    else:
        await call.bot.send_message(call.from_user.id, text)


@router.callback_query(F.data.startswith("mss:localpl:"))
async def toggle_local_playlist(call, user: dict, role: str) -> None:
    """Добавить уже скачанный трек в локальный плейлист, оставаясь в каталоге.

    ``mss:localpl:<индекс плейлиста>:<каталоговый id>`` — плейлист берём
    по индексу, чтобы имя могло содержать любые символы.
    """
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr(lang, key, ru)
    if not _enabled():
        await call.answer(tr("msc.disabled_alert", "Поиск музыки отключён."), show_alert=True)
        return
    parts = call.data.split(":", 3)
    if len(parts) < 4:
        await call.answer(tr("mus.stale", "Запрос устарел."), show_alert=True)
        return
    try:
        idx = int(parts[2])
    except ValueError:
        await call.answer(tr("mus.stale", "Запрос устарел."), show_alert=True)
        return
    catalog_id = parts[3]
    playlists = music.playlists_of(user)
    if idx < 0 or idx >= len(playlists):
        await call.answer(tr("mus.playlist_not_found", "Плейлист не найден."), show_alert=True)
        return
    local = music.find_by_source(user, catalog_id)
    if local is None:
        await call.answer(tr("msc.save_first", "Сначала сохраните трек в «Мои треки»."),
                          show_alert=True)
        return
    playlist = playlists[idx]
    result = music.toggle_in_playlist(user, playlist["name"], local["id"])
    if result is None:
        await call.answer(tr("mus.playlist_not_found", "Плейлист не найден."), show_alert=True)
        return
    await storage.save(call.from_user.id)
    await call.answer(tr("mus.added_to_playlist", "Добавлен в плейлист.")
                      if result else tr("mus.removed_from_playlist", "Убран из плейлиста."))
    # Вернуть каталоговую карточку с обновлёнными метками.
    await track_card(call, user, role)


def _list_nav(prefix: str, page: int, total: int,
              *, clear: str | None = None,
              lang: str = i18n.DEFAULT) -> list[InlineKeyboardButton]:
    """Навигация по спискам избранного и истории."""
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(
            text="◀️", callback_data=f"msc:{prefix}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=_tr(lang, "msc.page", "Стр. {page}")
                                    .format(page=page), callback_data="msc:noop"))
    if page * _PAGE_SIZE < total:
        nav.append(InlineKeyboardButton(
            text="▶️", callback_data=f"msc:{prefix}:{page + 1}"))
    return nav


async def _show_saved(call, user: dict, state, page: int = 1) -> None:
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr(lang, key, ru)
    all_ids = music.saved_tracks(user)
    start = (page - 1) * _PAGE_SIZE
    chunk = all_ids[start:start + _PAGE_SIZE]
    tracks = []
    for track_id in chunk:
        track = await musicsearch.catalog_get(track_id)
        if track:
            tracks.append({**track, "id": track_id})
    queue = [item["id"] for item in tracks]
    rows = []
    for track in tracks:
        label = track_label(track, lang)[:40]
        rows.append([
            InlineKeyboardButton(text=f"▶️ {label}", callback_data=f"msc:track:{track['id']}"),
            InlineKeyboardButton(text="❌", callback_data=f"mss:frem:{track['id']}"),
        ])
    if len(all_ids) > _PAGE_SIZE:
        rows.append(_list_nav("savedpage", page, len(all_ids), lang=lang))
    rows.append([InlineKeyboardButton(text=tr("msc.catalog", "◀️ Каталог"),
                                      callback_data="msc:menu")])
    if len(queue) > 1:
        rows.append([InlineKeyboardButton(text=tr("msc.play_all", "▶️ Слушать всё"),
                                          callback_data="msc:queue:saved")])
    await _set_queue(state, _queue_page_key("saved", page), queue)
    if state is not None:
        await state.update_data(music_saved_page=page)
    await safe_edit(call, tr("msc.favorites_title", "⭐ <b>Избранное</b> ({n})\n\n{empty}")
                    .format(n=len(all_ids),
                            empty=_tracks_text(tracks, lang) or tr("msc.empty", "Пока пусто.")),
                    InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "msc:saved")
async def saved(call, user: dict, state) -> None:
    if not _enabled():
        await call.answer(_tr(i18n.language_of(user), "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    await call.answer()
    await _show_saved(call, user, state, 1)


@router.callback_query(F.data.startswith("msc:savedpage:"))
async def saved_page(call, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    raw = call.data.rsplit(":", 1)[1]
    if not raw.isdigit():
        await call.answer(_tr(lang, "mus.stale", "Запрос устарел."), show_alert=True)
        return
    await call.answer()
    await _show_saved(call, user, state, max(1, int(raw)))


@router.callback_query(F.data.startswith("mss:frem:"))
async def fav_remove(call, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    music.toggle_saved(user, track_id)
    await storage.save(call.from_user.id)
    await call.answer(_tr(lang, "msc.removed_fav", "Убрано из избранного"))
    data = await state.get_data() if state is not None else {}
    page = max(1, int(data.get("music_saved_page") or 1))
    await _show_saved(call, user, state, page)


async def _show_history(call, user: dict, state, page: int = 1) -> None:
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr(lang, key, ru)
    all_items = social.history_of(user)
    start = (page - 1) * _PAGE_SIZE
    items = all_items[start:start + _PAGE_SIZE]
    tracks = []
    for item in items:
        track = await musicsearch.catalog_get(item["track_id"])
        if track:
            tracks.append({**track, "id": item["track_id"]})
    queue = [item["id"] for item in tracks]
    rows = []
    for track in tracks:
        label = track_label(track, lang)[:40]
        rows.append([
            InlineKeyboardButton(text=f"▶️ {label}", callback_data=f"msc:track:{track['id']}"),
            InlineKeyboardButton(text="❌", callback_data=f"mss:hrem:{track['id']}"),
        ])
    if len(all_items) > _PAGE_SIZE:
        rows.append(_list_nav("histpage", page, len(all_items), lang=lang))
    if items:
        rows.append([InlineKeyboardButton(text=tr("msc.clear_history", "🗑 Очистить историю"),
                                          callback_data="mss:hclr")])
    rows.append([InlineKeyboardButton(text=tr("msc.catalog", "◀️ Каталог"),
                                      callback_data="msc:menu")])
    if len(queue) > 1:
        rows.append([InlineKeyboardButton(text=tr("msc.play_all", "▶️ Слушать всё"),
                                          callback_data="msc:queue:history")])
    await _set_queue(state, _queue_page_key("history", page), queue)
    if state is not None:
        await state.update_data(music_history_page=page)
    await safe_edit(call, tr("msc.history_title", "🕘 <b>История за 30 дней</b> ({n})\n\n{empty}")
                    .format(n=len(all_items),
                            empty=_tracks_text(tracks, lang) or tr("msc.empty", "Пока пусто.")),
                    InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "msc:history")
async def history(call, user: dict, state) -> None:
    if not _enabled():
        await call.answer(_tr(i18n.language_of(user), "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    await call.answer()
    await _show_history(call, user, state, 1)


@router.callback_query(F.data.startswith("msc:histpage:"))
async def history_page(call, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    raw = call.data.rsplit(":", 1)[1]
    if not raw.isdigit():
        await call.answer(_tr(lang, "mus.stale", "Запрос устарел."), show_alert=True)
        return
    await call.answer()
    await _show_history(call, user, state, max(1, int(raw)))


@router.callback_query(F.data.startswith("mss:hrem:"))
async def hist_remove(call, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    track_id = call.data.split(":", 2)[2]
    social.remove_history(user, track_id)
    await storage.save(call.from_user.id)
    await call.answer(_tr(lang, "msc.removed_history", "Убрано из истории"))
    data = await state.get_data() if state is not None else {}
    page = max(1, int(data.get("music_history_page") or 1))
    await _show_history(call, user, state, page)


@router.callback_query(F.data == "mss:hclr")
async def hist_clear(call, user: dict, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    social.clear_history(user)
    await storage.save(call.from_user.id)
    await call.answer(_tr(lang, "msc.history_cleared", "История очищена"))
    await _show_history(call, user, state, 1)


@router.callback_query(F.data == "msc:queue:saved")
async def play_saved_queue(call, user: dict, state) -> None:
    """Последовательное прослушивание текущей страницы избранного."""
    await _play_list_queue(call, user, state, "saved")


@router.callback_query(F.data == "msc:queue:history")
async def play_history_queue(call, user: dict, state) -> None:
    """Последовательное прослушивание текущей страницы истории."""
    await _play_list_queue(call, user, state, "history")


async def _play_list_queue(call, user: dict, state, prefix: str) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    data = await state.get_data() if state is not None else {}
    queue = [str(item) for item in (data.get("music_queue") or []) if item]
    key = str(data.get("music_queue_key") or "")
    if not queue or not key.startswith(f"music_queue:{prefix}:"):
        await call.answer(_tr(lang, "msc.stale_list",
                              "Список устарел — откройте его заново."), show_alert=True)
        return
    await call.answer()
    await send_track(call, user, queue[0])
    track = await musicsearch.catalog_get(queue[0])
    if track:
        await call.bot.send_message(
            call.from_user.id, track_card_text(track, lang),
            reply_markup=await track_kb(
                queue[0], user, role=None, uid=call.from_user.id,
                next_cb="msc:next" if len(queue) > 1 else None, lang=lang,
            ),
        )


@router.callback_query(F.data == "msc:random")
async def random_track(call, user: dict, role: str, state) -> None:
    lang = i18n.language_of(user)
    if not _enabled():
        await call.answer(_tr(lang, "msc.disabled_alert",
                              "Поиск музыки отключён."), show_alert=True)
        return
    track = await social.random_track()
    await call.answer()
    if not track:
        await safe_edit(call, _tr(lang, "msc.catalog_empty",
                                  "Каталог пока пуст — сначала выполните поиск."),
                        menu_kb(lang))
        return
    await _set_queue(state, _queue_page_key("random", 1), [str(track["id"])])
    await safe_edit(call, _tr(lang, "msc.search_head", "🎲 <b>{query}</b>")
                    .format(query=esc(track_label(track, lang))),
                    await track_kb(track["id"], user, role=role, uid=call.from_user.id,
                                   lang=lang))


@router.callback_query(F.data == "msc:help")
async def help_section(call) -> None:
    lang = i18n.language_of(storage.get_user(call.from_user.id))
    tr = lambda key, ru: _tr(lang, key, ru)
    await call.answer()
    base = (shortener.base_url() or "").rstrip("/")
    rows = ([[InlineKeyboardButton(text=tr("msc.privacy", "📄 Политика конфиденциальности"),
                                   url=f"{base}/privacy")],
             [InlineKeyboardButton(text=tr("msc.terms", "📄 Пользовательское соглашение"),
                                   url=f"{base}/terms")]] if base else [])
    rows.append([InlineKeyboardButton(text=tr("msc.catalog", "◀️ Каталог"),
                                      callback_data="msc:menu")])
    await safe_edit(call, tr("msc.about",
        "ℹ️ <b>О каталоге</b>\n\n"
        "Источники: бесплатные общедоступные записи SoundCloud и YouTube. "
        "DRM, SoundCloud Go+ и короткие превью не загружаются.\n\n"
        "Бот хранит только Telegram file_id, названия, ссылки и ваши настройки. "
        "Аудиофайлы на сервере постоянно не сохраняются. История удаляется "
        "через 30 дней. Используйте контент в рамках правил источника и "
        "пользовательского соглашения «Радара»."),
        InlineKeyboardMarkup(inline_keyboard=rows))


async def _inline_track_result(track: dict[str, Any],
                               lang: str = i18n.DEFAULT):
    tr = lambda key, ru: _tr(lang, key, ru)
    track_id = str(track["id"])
    label = track_label(track, lang)
    cached = await musicsearch.file_id_get(track_id)
    if cached:
        return InlineQueryResultCachedAudio(
            id=f"audio_{track_id}"[:64], audio_file_id=cached,
            title=str(track.get("title") or label)[:64],
            performer=str(track.get("artist") or "")[:64] or None,
            caption=f"🎵 {esc(label)}",
        )
    values = {
        "type": "article", "id": track_id[:64], "title": label[:64],
        "description": tr("msc.inline_desc",
                          "Прослушайте трек в боте — тогда он отправится файлом"),
        "input_message_content": InputTextMessageContent(
            message_text=(
                f"🎵 {esc(label)}\n\n"
                + tr("msc.inline_hint",
                     "Чтобы отправить этот трек MP3-файлом, сначала прослушайте его "
                     "в боте (кнопка «Слушать»), после чего «Поделиться» отправит файл.")
            )
        ),
        "reply_markup": InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=tr("msc.listen_in_bot", "▶️ Слушать в боте"),
                                 callback_data=f"msc:play:{track_id}")
        ]]),
    }
    cover = str((track.get("imageInfo") or {}).get("imageUrl") or "")
    if cover.startswith("https://"):
        values["thumbnail_url"] = cover
    return InlineQueryResultArticle(**values)


def _register_inline(func):
    """Зарегистрировать handler, не подменяя его возвратом stub-декоратора."""
    router.inline_query()(func)
    return func


@_register_inline
async def inline_search(query: InlineQuery) -> None:
    lang = i18n.language_of(storage.get_user(str(query.from_user.id)))
    tr = lambda key, ru: _tr(lang, key, ru)
    if not _enabled() or storage.get_user(str(query.from_user.id)) is None:
        await query.answer([], cache_time=10, is_personal=True)
        return
    text = (query.query or "").strip()
    if text.startswith("track:"):
        track_id = text.split(":", 1)[1].strip()[:80]
        track = await musicsearch.catalog_get(track_id)
        if not track:
            await query.answer([], cache_time=5, is_personal=True)
            return
        result = await _inline_track_result({**track, "id": track_id}, lang)
        await query.answer([result], cache_time=10, is_personal=True)
        return
    if text.startswith("playlist:"):
        playlist_id = text.split(":", 1)[1].strip()[:16]
        item = await social.public_playlist_view(
            playlist_id, query.from_user.id, count_view=False
        )
        if not item:
            await query.answer([], cache_time=5, is_personal=True)
            return
        result = InlineQueryResultArticle(
            id=f"playlist_{playlist_id}",
            title=item["name"][:64],
            description=tr("msc.inline_playlist_desc",
                           "Плейлист · {count} треков · 👍 {likes}")
                        .format(count=len(item['tracks']), likes=item['likes']),
            input_message_content=InputTextMessageContent(
                message_text=tr("msc.inline_playlist_text",
                                "🎶 <b>{name}</b>\nПлейлист музыкального каталога")
                             .format(name=esc(item['name']))
            ),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text=tr("msc.open_playlist", "🎶 Открыть плейлист"),
                                     callback_data=f"mss:pl:{playlist_id}")
            ]]),
        )
        await query.answer([result], cache_time=10, is_personal=True)
        return
    if not text:
        await query.answer([], cache_time=10, is_personal=True,
                           switch_pm_text=tr("msc.switch_pm", "Найти музыку"),
                           switch_pm_parameter="music")
        return
    try:
        async with musicsearch.MusicSearchClient(metadata=musicsearch.catalog_get) as client:
            found = await client.search_track(text)
    except Exception as exc:  # noqa: BLE001
        log.info("Inline-поиск недоступен: %s", exc)
        await query.answer([], cache_time=5, is_personal=True)
        return
    tracks = found.get("items") or []
    await musicsearch.catalog_merge(tracks)
    results = [await _inline_track_result(track, lang) for track in tracks[:20]]
    await query.answer(results, cache_time=30, is_personal=True)
