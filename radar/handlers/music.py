"""Музыка: приём треков, плейлисты, воспроизведение (с 4.9.5.2).

Каркас из дорожной карты 4.9.5: трек присылается файлом, играет
встроенным проигрывателем Telegram, раскладывается по плейлистам.
Подбор похожего и внешние базы — следующие шаги.

Ограничение, которое нельзя обойти: каждый слушает то, что загрузил
сам. Общей библиотеки нет и не будет: раздача чужих фонограмм —
распространение, а платная выдача треков сделала бы бота пиратским
сервисом со всеми последствиями для домена и хостинга.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import logging
import os
import secrets as secrets_module

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .. import i18n, music, roles, storage, subscription
from ..states import Form
from ..textutils import esc
from ..tg import back_kb, safe_edit

log = logging.getLogger("radar.handlers.music")
router = Router(name="music")


def _tr(user: dict | None, key: str, russian: str) -> str:
    """Строка на языке пользователя; русский текст — запасной вариант."""
    return i18n.t(key, i18n.language_of(user), russian)


def _tr_lang(lang: str, key: str, russian: str) -> str:
    return i18n.t(key, lang, russian)


def _playlist_name(user: dict, raw: str) -> str:
    """Имя плейлиста по индексу в callback_data (или legacy-имя).

    В callback_data Telegram допускает 64 байта, а русское имя плейлиста
    длиной 40 символов занимает 80. Поэтому новые кнопки несут индекс,
    а имя берётся из профиля в том же порядке, что и при рендере меню.
    """
    parts = music.playlists_of(user)
    if raw.isdigit():
        index = int(raw)
        if 0 <= index < len(parts):
            return str(parts[index].get("name") or "")
        return ""
    return raw


def _menu(user: dict, role: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    from .. import features

    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    if features.enabled("music_search"):
        rows.append([InlineKeyboardButton(
            text=tr("mus.find_in_catalog", "🔍 Найти трек в каталоге"),
            callback_data="msc:menu")])
    if music.tracks_of(user):
        rows.append([InlineKeyboardButton(
            text=tr("mus.my_tracks", "▶️ Мои треки"), callback_data="mus:list")])
    for index, pl in enumerate(music.playlists_of(user)):
        count = len(pl.get("tracks") or [])
        rows.append([InlineKeyboardButton(
            text=f"🎵 {pl['name']} ({count})",
            callback_data=f"mus:pl:{index}")])
    rows.append([InlineKeyboardButton(
        text=tr("mus.new_playlist", "➕ Новый плейлист"), callback_data="mus:newpl")])
    # Подборки по жанру и артисту (с 4.9.9.3) — только когда собирать
    # есть из чего: пустой экран выбора обещал бы впустую.
    if music.smart_choices(user, "genre") or music.smart_choices(user, "artist"):
        rows.append([InlineKeyboardButton(
            text=tr("mus.smart", "🎛 Собрать подборку"), callback_data="mus:smart")])
    rows.append([InlineKeyboardButton(text=tr("menu.home", "🏠 В главное меню"),
                                      callback_data="menu:main")])
    del role
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _track_kb(track_id: str, playlists: list[dict],
              has_similar: bool = False,
              heavy: bool = False, lang: str = i18n.DEFAULT) -> InlineKeyboardMarkup:
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    rows = [[InlineKeyboardButton(
        text=tr("mus.play", "▶️ Играть"), callback_data=f"mus:play:{track_id}")]]
    for index, pl in enumerate(playlists):
        mark = "➖" if track_id in (pl.get("tracks") or []) else "➕"
        rows.append([InlineKeyboardButton(
            text=f"{mark} {pl['name'][:40]}",
            callback_data=f"mus:toggle:{index}:{track_id}")])
    if has_similar:
        rows.append([InlineKeyboardButton(
            text=tr("mus.similar_btn", "✨ Похожие из моих треков"),
            callback_data=f"mus:similar:{track_id}")])
    if heavy:
        # Пережатие — только когда есть чем сэкономить: кнопка на треке
        # в 2 МБ обещала бы впустую.
        rows.append([InlineKeyboardButton(
            text=tr("mus.compress_btn", "🗜 Сжать без потери качества на слух"),
            callback_data=f"mus:zip:{track_id}")])
    rows.append([InlineKeyboardButton(
        text=tr("mus.delete", "🗑 Удалить"), callback_data=f"mus:del:{track_id}")])
    rows.append([InlineKeyboardButton(text=tr("mus.to_music", "◀️ К музыке"),
                                      callback_data="mus:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _section(user: dict, role: str) -> str:
    return _tr(user, "mus.section",
               "🎵 <b>Музыка</b>\n\n"
               "{describe}\n\n"
               "Пришлите аудиофайл сообщением — он появится в ваших треках.\n"
               "Форматы: mp3, m4a, ogg, opus, flac, wav; до "
               "{max_mb} МБ.\n\n"
               "<i>Загруженные вами файлы доступны только вам. Внешний каталог "
               "и его публичные плейлисты — отдельный раздел.</i>").format(
        describe=music.describe(user, role), max_mb=music.MAX_TRACK_MB)


@router.message(Command("music"))
async def cmd_music(message: Message, user: dict, role: str, state) -> None:
    from .. import features

    if not features.enabled("music") and not features.enabled("music_search"):
        await message.answer(_tr(user, "mus.disabled", "🎵 Музыка отключена."))
        return
    # При включённом внешнем каталоге /music открывает его; локальная
    # библиотека доступна отдельной командой /mymusic и из каталога.
    if features.enabled("music_search"):
        from . import music_search
        await music_search.cmd_catalog(message, user, state)
        return
    await message.answer(_section(user, role), reply_markup=_menu(user, role))


@router.message(Command("mymusic"))
async def cmd_mymusic(message: Message, user: dict, role: str) -> None:
    from .. import features

    if not features.enabled("music"):
        await message.answer(_tr(user, "mus.personal_disabled",
                                 "🎵 Личная музыка отключена."))
        return
    await message.answer(_section(user, role), reply_markup=_menu(user, role))


@router.callback_query(F.data == "mus:menu")
async def menu(call, user: dict, role: str, state) -> None:
    from .. import features

    if features.enabled("music"):
        await state.clear()
        await call.answer()
        await safe_edit(call, _section(user, role), _menu(user, role))
        return
    # Локальная библиотека отключена, но каталог работает: старые кнопки
    # «К моей музыке» не должны уводить в тупик.
    if features.enabled("music_search"):
        from . import music_search
        await music_search.catalog_menu(call, state)
        return
    await call.answer(_tr(user, "mus.off_alert", "Музыка отключена."), show_alert=True)


@router.message(F.audio)
async def take_track(message: Message, user: dict, role: str) -> None:
    """Аудиофайл сообщением — в хранилище."""
    from .. import features

    if not (features.enabled("music") or features.enabled("music_search")):
        return  # не наш файл — пусть идёт дальше по цепочке

    audio = message.audio
    if not audio:
        return

    ext = ""
    for candidate in music.SUPPORTED_EXT:
        if (audio.file_name or "").lower().endswith(candidate):
            ext = candidate
            break
    if not ext:
        await message.answer(
            _tr(user, "mus.bad_format",
                "❌ Формат не поддерживается. Игрок Telegram понимает: {exts}.")
            .format(exts=", ".join(music.SUPPORTED_EXT)))
        return

    if audio.file_size and audio.file_size > music.MAX_TRACK_MB * 1024 * 1024:
        await message.answer(
            _tr(user, "mus.too_big",
                "❌ Файл больше {max_mb} МБ — это уже не песня в мессенджере.")
            .format(max_mb=music.MAX_TRACK_MB))
        return

    limit = music.track_limit(user, role)
    if len(music.tracks_of(user)) >= limit:
        if subscription.active(user, role):
            await message.answer(_tr(user, "mus.storage_full", "❌ Хранилище заполнено."))
        else:
            await message.answer(
                _tr(user, "mus.free_limit",
                    "🔒 Бесплатно — {free} треков. Подписка расширяет хранилище до "
                    "{subscribed}.")
                .format(free=music.FREE_TRACKS, subscribed=music.SUBSCRIBED_TRACKS))
        return

    try:
        file = await message.bot.get_file(audio.file_id)
        data = await message.bot.download_file(file.file_path)
        payload = data.read() if data else b""
    except Exception as exc:  # noqa: BLE001
        log.warning("Трек не скачан: %s", exc)
        await message.answer(_tr(user, "mus.download_failed",
                                 "❌ Не удалось скачать файл. Попробуйте ещё раз."))
        return

    # Лимит мог измениться, пока скачивался файл (другой запрос или смена
    # подписки): проверяем ещё раз перед записью, иначе трек окажется
    # сверх квоты и займёт место на диске.
    if len(music.tracks_of(user)) >= music.track_limit(user, role):
        if subscription.active(user, role):
            await message.answer(_tr(user, "mus.storage_full", "❌ Хранилище заполнено."))
        else:
            await message.answer(
                _tr(user, "mus.free_limit",
                    "🔒 Бесплатно — {free} треков. Подписка расширяет хранилище до "
                    "{subscribed}.")
                .format(free=music.FREE_TRACKS, subscribed=music.SUBSCRIBED_TRACKS))
        return

    name = (audio.file_name or _tr(user, "mus.untitled", "Без названия")).rsplit(".", 1)[0]
    tags = music.read_tags(payload)
    track_id = secrets_module.token_hex(8)

    where, cloud_note = await music.store(track_id, ext, payload)

    if not music.add_track(user, track_id, name=name, ext=ext,
                           size=len(payload),
                           artist=tags.get("artist", ""),
                           title=tags.get("title", ""),
                           genre=tags.get("genre", "")):
        try:
            await music.forget_remote(track_id, ext)
        except Exception:  # noqa: BLE001
            pass
        try:
            os.remove(music.local_path(track_id, ext))
        except OSError:
            pass
        await message.answer(_tr(user, "mus.not_saved",
                                 "❌ Хранилище заполнено — трек не сохранён."))
        return
    await storage.save(message.from_user.id)

    shown = tags.get("title") or name
    artist = tags.get("artist", "")
    label = f"{artist} — {shown}" if artist else shown
    # Кнопка «Похожие» появляется, только когда находить есть из чего:
    # пустая кнопка обещала бы впустую.
    similar_now = any(
        _same_tag(tags.get("artist"), t.get("artist"))
        or _same_tag(tags.get("genre"), t.get("genre"))
        for t in music.tracks_of(user) if t.get("id") != track_id
    )
    lines = [_tr(user, "mus.added", "✅ Трек добавлен: <b>{label}</b>")
             .format(label=label[:80])]
    if where == "cloud":
        lines.append(_tr(user, "mus.in_cloud", "<i>Хранится в облаке.</i>"))
    elif cloud_note:
        # Облако включено, но не приняло. Трек не потерян — он лежит
        # на устройстве, и человек должен знать, что место тратится своё.
        lines.append(_tr(user, "mus.cloud_fallback",
                         "<i>⚠️ В облако не ушёл ({note}) — "
                         "хранится на устройстве.</i>")
                     .format(note=esc(cloud_note)))
    lines.append(music.describe(user, role))
    await message.answer(
        "\n".join(lines),
        reply_markup=_track_kb(track_id, music.playlists_of(user),
                              has_similar=similar_now,
                              lang=i18n.language_of(user)),
    )
    log.info("Добавлен трек: %s", label[:60])
    _enrich_later(message.from_user.id, track_id)


def _same_tag(a: str | None, b: str | None) -> bool:
    """Совпадают ли теги по нормализованному виду."""
    from ..music import _norm_word

    left, right = _norm_word(a or ""), _norm_word(b or "")
    return bool(left) and left == right


@router.callback_query(F.data.startswith("mus:play:"))
async def play(call) -> None:
    track_id = call.data.split(":")[2]
    await call.answer()
    user = _user_of(call)
    track = next((t for t in music.tracks_of(user)
                  if t.get("id") == track_id), None)
    if track is None:
        await call.message.answer(_tr(user, "mus.track_not_found", "Трек не найден."))
        return
    path, reason = await music.ensure_local(track)
    if not path:
        await call.message.answer(
            reason or _tr(user, "mus.file_lost",
                          "Файл трека потерян — загрузите заново."))
        return
    caption = track.get("name") or _tr(user, "mus.track", "Трек")
    artist = track.get("artist") or ""
    title = track.get("title") or ""
    if artist or title:
        caption = f"{artist} — {title}" if artist else title
    await call.message.answer_audio(
        FSInputFile(path),
        caption=f"🎵 {caption[:80]}",
        request_timeout=600,
    )


@router.callback_query(F.data.startswith("mus:del:"))
async def remove(call) -> None:
    track_id = call.data.split(":")[2]
    await call.answer()
    user = _user_of(call)
    doomed = music.find_track(user, track_id)
    if music.remove_track(user, track_id):
        if doomed is not None:
            await music.forget_remote(track_id, str(doomed.get("ext") or ""))
        await storage.save(call.from_user.id)
        await safe_edit(call, _tr(user, "mus.deleted", "🗑 Трек удалён."),
                        _menu(user, _role_of(call)))
    else:
        await safe_edit(call, _tr(user, "mus.track_not_found", "Трек не найден."),
                        _menu(user, _role_of(call)))


@router.callback_query(F.data.startswith("mus:list"))
async def track_list(call, user: dict, role: str) -> None:
    await call.answer()
    tracks = music.tracks_of(user)
    if not tracks:
        await safe_edit(call, _section(user, role), _menu(user, role))
        return
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    rows = []
    for t in tracks:
        artist = t.get("artist") or ""
        title = t.get("title") or t.get("name") or tr("mus.track", "Трек")
        label = f"{artist} — {title}" if artist else title
        rows.append([InlineKeyboardButton(
            text=f"🎵 {label[:50]}",
            callback_data=f"mus:track:{t['id']}")])
    rows.append([InlineKeyboardButton(text=tr("mus.to_music", "◀️ К музыке"),
                                      callback_data="mus:menu")])
    await safe_edit(call, tr("mus.my_tracks_title", "🎵 <b>Мои треки</b>"),
                    InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("mus:track:"))
async def track_card(call, user: dict) -> None:
    track_id = call.data.split(":")[2]
    await call.answer()
    track = next((t for t in music.tracks_of(user)
                  if t.get("id") == track_id), None)
    if track is None:
        await safe_edit(call, _tr(user, "mus.track_not_found", "Трек не найден."),
                        _menu(user, _role_of(call)))
        return
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    artist = track.get("artist") or ""
    title = track.get("title") or track.get("name") or tr("mus.track", "Трек")
    label = f"{artist} — {title}" if artist else title
    has_similar = bool(music.similar(user, track_id))
    size = int(track.get("size") or 0)
    heavy = music.worth_compress(size)
    size_line = (tr("mus.size_line", "\nВес: {size}")
                 .format(size=music.format_size(size))) if size else ""
    await safe_edit(
        call,
        f"🎵 <b>{label[:80]}</b>\n"
        + tr("mus.file_line", "Файл: {name}{ext}")
          .format(name=track.get("name", "")[:60], ext=track.get("ext", ""))
        + size_line,
        _track_kb(track_id, music.playlists_of(user),
                  has_similar=has_similar, heavy=heavy, lang=lang),
    )


@router.callback_query(F.data.startswith("mus:similar:"))
async def similar_tracks(call, user: dict) -> None:
    """Похожие из своих треков — по тегам, без сети."""
    track_id = call.data.split(":")[2]
    await call.answer()
    found = music.similar(user, track_id)
    if not found:
        await call.answer(_tr(user, "mus.no_similar",
                              "Похожих не нашлось: мало тегов или треков."),
                          show_alert=True)
        return

    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    base = next((t for t in music.tracks_of(user)
                 if t.get("id") == track_id), None)
    head = tr("mus.similar_head", "по треку")
    if base:
        artist = base.get("artist") or ""
        title = base.get("title") or base.get("name") or ""
        head = f"{artist} — {title}" if artist else title

    rows = []
    for t in found:
        artist = t.get("artist") or ""
        title = t.get("title") or t.get("name") or tr("mus.track", "Трек")
        label = f"{artist} — {title}" if artist else title
        rows.append([InlineKeyboardButton(
            text=f"✨ {label[:50]}",
            callback_data=f"mus:play:{t['id']}")])
    # Похожие можно добавить в существующий плейлист — продолжение
    # одним нажатием.
    for index, pl in enumerate(music.playlists_of(user)):
        rows.append([InlineKeyboardButton(
            text=tr("mus.add_all_similar", "➕ Все в «{name}»")
                .format(name=pl['name'][:30]),
            callback_data=f"mus:addsim:{track_id}:{index}")])
    rows.append([InlineKeyboardButton(
        text=tr("mus.to_track", "◀️ К треку"),
        callback_data=f"mus:track:{track_id}")])
    await safe_edit(
        call,
        tr("mus.similar_title",
           "✨ <b>Похожие на «{head}»</b>\n"
           "<i>Подбор по тегам ваших треков — без внешних сервисов.</i>")
        .format(head=head[:60]),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("mus:addsim:"))
async def add_similar(call, user: dict) -> None:
    """Все похожие трека — в плейлист одним нажатием."""
    # mus:addsim:<трек>:<плейлист>
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    parts = call.data.split(":", 3)
    if len(parts) < 4:
        await call.answer(tr("mus.stale", "Запрос устарел."), show_alert=True)
        return
    track_id, playlist = parts[2], _playlist_name(user, parts[3])
    if not playlist:
        await call.answer(tr("mus.playlist_not_found", "Плейлист не найден."),
                          show_alert=True)
        return

    found = music.similar(user, track_id)
    if not found:
        await call.answer(tr("mus.no_similar_short", "Похожих не нашлось."),
                          show_alert=True)
        return

    added = 0
    for t in found:
        result = music.toggle_in_playlist(user, playlist, t["id"])
        if result:
            added += 1
    await storage.save(call.from_user.id)
    await call.answer(tr("mus.added_count", "Добавлено: {n}").format(n=added))
    await playlist_view(call, user)


@router.callback_query(F.data.startswith("mus:zip:"))
async def compress(call, user: dict) -> None:
    """Пережать трек: opus при битрейте исходника, файл заменяется.

    Тегов и места в плейлистах это не касается — трек тот же,
    просто полегче. Процессор одноплатника слабее музыки: запускаем
    с низким приоритетом, оповещения не ждут.
    """
    track_id = call.data.split(":")[2]
    track = next((t for t in music.tracks_of(user)
                  if t.get("id") == track_id), None)
    if track is None:
        await call.answer(_tr(user, "mus.track_not_found", "Трек не найден."),
                          show_alert=True)
        return

    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    await call.answer()
    notice = await call.message.answer(
        tr("mus.compressing",
           "🗜 <b>Сжимаю трек…</b>\n"
           "<i>Занимает до пары минут, оповещения идут как обычно.</i>")
    )
    old_size = int(track.get("size") or 0)
    ok, complaint, new_size = await music.compress_track(track)
    if not ok:
        try:
            await notice.delete()
        except Exception:  # noqa: BLE001
            pass
        await call.message.answer(tr("mus.complaint", "ℹ️ {text}.").format(text=complaint))
        return

    track["size"] = new_size
    await storage.save(call.from_user.id)
    try:
        await notice.delete()
    except Exception:  # noqa: BLE001
        pass
    saved = (tr("mus.compressed_was", ", было {size}")
             .format(size=music.format_size(old_size))) if old_size else ""
    await call.message.answer(
        tr("mus.compressed",
           "✅ Трек сжат: теперь {size}{saved}.\n"
           "Качество — opus при битрейте исходника: на слух разницы нет.")
        .format(size=music.format_size(new_size), saved=saved),
    )


@router.callback_query(F.data.startswith("mus:shuf:"))
async def shuffle(call, user: dict) -> None:
    """Перемешать плейлист — порядок сохраняется."""
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    name = _playlist_name(user, call.data.split(":", 2)[2])
    if not name:
        await call.answer(tr("mus.playlist_not_found", "Плейлист не найден."),
                          show_alert=True)
        return
    await call.answer(tr("mus.shuffled_alert", "Перемешано"))
    tracks = music.shuffle_playlist(user, name)
    await storage.save(call.from_user.id)

    rows = []
    for t in tracks:
        artist = t.get("artist") or ""
        title = t.get("title") or t.get("name") or tr("mus.track", "Трек")
        label = f"{artist} — {title}" if artist else title
        rows.append([InlineKeyboardButton(
            text=f"🎲 {label[:50]}",
            callback_data=f"mus:play:{t['id']}")])
    names = [pl.get("name") for pl in music.playlists_of(user)]
    shuffle_idx = names.index(name) if name in names else name
    rows.append([InlineKeyboardButton(
        text=tr("mus.shuffle_again", "🎲 Ещё раз"),
        callback_data=f"mus:shuf:{shuffle_idx}")])
    rows.append([InlineKeyboardButton(text=tr("mus.to_music", "◀️ К музыке"),
                                      callback_data="mus:menu")])
    await safe_edit(call, tr("mus.shuffled_title", "🎲 <b>«{name}» перемешан</b>")
                    .format(name=name[:40]),
                    InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("mus:toggle:"))
async def toggle(call, user: dict) -> None:
    # mus:toggle:<индекс плейлиста>:<трек>
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    parts = call.data.split(":", 3)
    if len(parts) < 4:
        await call.answer(tr("mus.stale", "Запрос устарел."), show_alert=True)
        return
    playlist, track_id = _playlist_name(user, parts[2]), parts[3]
    if not playlist:
        await call.answer(tr("mus.playlist_not_found", "Плейлист не найден."),
                          show_alert=True)
        return
    result = music.toggle_in_playlist(user, playlist, track_id)
    if result is None:
        await call.answer(tr("mus.playlist_not_found", "Плейлист не найден."),
                          show_alert=True)
        return
    await storage.save(call.from_user.id)
    await call.answer(tr("mus.added_to_playlist", "Добавлен в плейлист.")
                      if result else tr("mus.removed_from_playlist",
                                        "Убран из плейлиста."))
    await track_card(call, user)


@router.callback_query(F.data.startswith("mus:pl:"))
async def playlist_view(call, user: dict) -> None:
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    name = _playlist_name(user, call.data.split(":", 2)[2])
    await call.answer()
    if not name:
        await safe_edit(call, tr("mus.playlist_not_found", "Плейлист не найден."),
                        _menu(user, _role_of(call)))
        return
    tracks = music.playlist_tracks(user, name)
    if not tracks:
        await safe_edit(call, tr("mus.playlist_empty", "🎵 Плейлист «{name}» пуст.")
                        .format(name=name),
                        _menu(user, _role_of(call)))
        return
    rows = []
    for t in tracks:
        artist = t.get("artist") or ""
        title = t.get("title") or t.get("name") or tr("mus.track", "Трек")
        label = f"{artist} — {title}" if artist else title
        rows.append([InlineKeyboardButton(
            text=f"🎵 {label[:50]}",
            callback_data=f"mus:play:{t['id']}")])
    names = [pl.get("name") for pl in music.playlists_of(user)]
    shuffle_idx = names.index(name) if name in names else name
    rows.append([InlineKeyboardButton(
        text=tr("mus.shuffle", "🎲 Перемешать"),
        callback_data=f"mus:shuf:{shuffle_idx}")])
    rows.append([InlineKeyboardButton(text=tr("mus.to_music", "◀️ К музыке"),
                                      callback_data="mus:menu")])
    await safe_edit(call, tr("mus.playlist_title", "🎵 <b>Плейлист «{name}»</b>")
                    .format(name=name[:40]),
                    InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "mus:newpl")
async def new_playlist(call, state) -> None:
    lang = i18n.language_of(_user_of(call))
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    await call.answer()
    await state.set_state(Form.playlist_name)
    await safe_edit(
        call,
        tr("mus.new_playlist_prompt",
           "➕ <b>Новый плейлист</b>\n\nПришлите название одним сообщением.\n"
           "<i>/cancel — отмена.</i>"),
        InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=tr("mus.cancel", "◀️ Отмена"),
                                 callback_data="mus:menu")]]),
    )


@router.message(Form.playlist_name)
async def take_playlist_name(message: Message, state, user: dict) -> None:
    await state.clear()
    text = (message.text or "").strip()
    if text.startswith("/"):
        return
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    if not music.create_playlist(user, text):
        await message.answer(
            tr("mus.create_failed",
               "❌ Не вышло: лимит плейлистов или имя уже занято."),
            reply_markup=back_kb("mus:menu", tr("mus.to_music", "◀️ К музыке")))
        return
    await storage.save(message.from_user.id)
    await message.answer(
        tr("mus.created", "✅ Плейлист «{name}» создан.")
        .format(name=music.safe_title(text)),
        reply_markup=back_kb("mus:menu", tr("mus.to_music", "◀️ К музыке")))


def _user_of(call) -> dict:
    return storage.get_user(call.from_user.id) or {}


def _role_of(call) -> str:
    return (_user_of(call).get("role") or "user")


# --------------------------------------------------------------------------
#  Данные из открытых баз (с 4.9.9.3)
# --------------------------------------------------------------------------
#
# Фоном, после ответа человеку: MusicBrainz разрешает запрос в секунду,
# и ждать его у кнопки «загружено» незачем. Ссылки на задачи держим,
# иначе asyncio вправе собрать задачу посреди ожидания.

_enrichment: set = set()


def _enrich_later(user_id: int, track_id: str) -> None:
    import asyncio

    from .. import musicmeta

    if not musicmeta.enabled():
        return
    task = asyncio.create_task(_enrich(user_id, track_id))
    _enrichment.add(task)
    task.add_done_callback(_enrichment.discard)


async def _enrich(user_id: int, track_id: str) -> None:
    from .. import musicmeta

    user = storage.get_user(user_id)
    track = music.find_track(user or {}, track_id)
    if track is None:
        return
    meta = await musicmeta.lookup(track.get("artist") or "",
                                  track.get("title") or "")
    # Перечитываем: за время запроса трек могли удалить.
    user = storage.get_user(user_id)
    track = music.find_track(user or {}, track_id)
    if track is None or not meta:
        return
    if musicmeta.apply(track, meta):
        try:
            await storage.save(user_id)
        except Exception:  # noqa: BLE001
            log.debug("Метаданные трека не сохранены", exc_info=True)


# --------------------------------------------------------------------------
#  Подборки по жанру и артисту (с 4.9.9.3)
# --------------------------------------------------------------------------


@router.callback_query(F.data == "mus:smart")
async def smart_menu(call) -> None:
    await call.answer()
    user = _user_of(call)
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    rows: list[list[InlineKeyboardButton]] = []
    for kind, icon in (("genre", "🎼"), ("artist", "🎤")):
        for index, (value, count) in enumerate(music.smart_choices(user, kind)):
            rows.append([InlineKeyboardButton(
                text=f"{icon} {value} ({count})",
                callback_data=f"mus:sm:{kind[0]}:{index}")])
    rows.append([InlineKeyboardButton(text=tr("mus.to_music", "◀️ К музыке"),
                                      callback_data="mus:menu")])
    await safe_edit(
        call,
        tr("mus.smart_title",
           "🎛 <b>Собрать подборку</b>\n\n"
           "Плейлист соберётся из ваших треков с этим жанром или артистом. "
           "Повторное нажатие пересоберёт его — новые треки добавятся."),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("mus:sm:"))
async def smart_build(call) -> None:
    # Индекс, а не само значение: жанр или имя артиста в callback_data
    # не влезут в 64 байта, а русские буквы занимают по два.
    parts = call.data.split(":", 3)
    if len(parts) < 4:
        await call.answer(i18n.t("mus.stale", i18n.DEFAULT, "Запрос устарел."),
                          show_alert=True)
        return
    _prefix, _sm, letter, raw_index = parts
    kind = "genre" if letter == "g" else "artist"
    user = _user_of(call)
    lang = i18n.language_of(user)
    tr = lambda key, ru: _tr_lang(lang, key, ru)
    choices = music.smart_choices(user, kind)
    try:
        value = choices[int(raw_index)][0]
    except (ValueError, IndexError):
        await call.answer(tr("mus.list_changed",
                             "Список изменился — откройте заново."),
                          show_alert=True)
        return

    ok, result = music.build_smart_playlist(user, kind, value)
    if not ok:
        await call.answer(result, show_alert=True)
        return
    await storage.save(call.from_user.id)
    await call.answer(tr("mus.smart_alert", "Подборка «{name}» собрана.")
                      .format(name=result))
    await safe_edit(call,
                    tr("mus.smart_done", "✅ Подборка «{name}» собрана.\n\n{describe}")
                    .format(name=esc(result),
                            describe=music.describe(user, _role_of(call))),
                    _menu(user, _role_of(call)))
