"""Социальная механика внешнего музыкального каталога (6.0.0).

Здесь нет Telegram и сети: только записи пользователя и JSON в ``meta``.
Плейлисты содержат идентификаторы, а не аудио. Счётчики лайков вычисляются по
множествам пользователей, поэтому повторный toggle не накручивает статистику.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import text

from . import config, music, storage

log = logging.getLogger("radar.music_social")

PLAYLISTS_KEY = "music_playlists"
LIKES_KEY = "music_likes"
DISLIKES_KEY = "music_dislikes"
VIEWS_KEY = "music_views"
HISTORY_TTL = 30 * 86400
MAX_HISTORY = 100
MAX_RECENT = 5
MAX_PUBLIC_PLAYLISTS = 20
MAX_PLAYLIST_TRACKS = 100

_lock = asyncio.Lock()
_lock_owner: int | None = None
_lock_depth = 0
# Идентификатор процесса и локальная серия: ключ блокировки не должен
# совпасть у двух процессов, запущенных один за другим.
_OWNER = f"{secrets.token_hex(8)}:{id(_lock)}"
_ADVISORY_KEY = "music_meta_lock"
_advisory_ttl = 30.0


def _real_db() -> bool:
    """Есть ли реальный AsyncEngine, а не подставка `stubcheck.Any`.

    Офлайн-тесты ставят `stubcheck.install()`, который подменяет
    `sqlalchemy` и `create_async_engine` заглушкой, и патчат только
    `storage.meta_get`/`meta_set`. В этом режиме обращение к
    `engine.session()` выбрасывает `TypeError: 'Any' object can't be
    awaited`, поэтому критические секции работают через слой `storage`
    и локальный `asyncio.Lock`. В продакшене (PostgreSQL/SQLite) :
    настоящий движок, кросс-процессная блокировка и атомарный upsert.
    """
    import sqlalchemy

    if not hasattr(sqlalchemy, "create_async_engine"):
        return False
    from .db import engine

    active = getattr(engine, "_engine", None)
    # `stubcheck.Any` отдаёт новый Any на ЛЮБОЙ __getattr__, поэтому
    # hasattr(active, "sync_engine") у заглушки тоже True. Проверяем сам
    # класс: у настоящего AsyncEngine это sqlalchemy.ext.asyncio.AsyncEngine,
    # а в офлайн-тестах — stubcheck.Any.
    if active is None or type(active).__module__ == "stubcheck":
        return False
    return hasattr(active, "sync_engine")


@asynccontextmanager
async def _advisory_session():
    """Отдельная сессия для блокировок: не задевает настройки мета в repo.

    Одна и та же сессия держит advisory до закрытия, а `repo.set_meta`
    открывает свою — поэтому на PostgreSQL блокировка живёт только на
    время критической секции и не утекает в пул соединений.
    """
    from .db import engine

    async with engine.session() as active:
        yield active


@asynccontextmanager
async def _db_session():
    """Прямая сессия с реальным движком (без repo-обёрток)."""
    from .db import engine

    async with engine.session_factory()() as active:
        try:
            yield active
            await active.commit()
        except Exception:
            await active.rollback()
            raise


def _advisory_digest(key: str) -> int:
    """Хэш строкового ключа в int64 для pg_try_advisory_lock."""
    return int.from_bytes(
        hashlib.sha256(key.encode("utf-8")).digest()[:8], "big", signed=True
    )


async def _advisory_acquire(key: str, owner: str, ttl: float) -> bool:
    """Занять кросс-процессную блокировку в таблице meta.

    PostgreSQL: pg_try_advisory_lock живёт до закрытия соединения и
    снимается самой БД при падении процесса. SQLite: строка-мьютекс
    с TTL, чтобы зависший процесс не держал её вечно. Возвращает False,
    если блокировку держит другой живой процесс.
    """
    if not _real_db():
        return True
    if config.is_sqlite():
        now = time.monotonic()
        async with _db_session() as active:
            await active.execute(text(
                "CREATE TABLE IF NOT EXISTS meta "
                "(key VARCHAR(64) PRIMARY KEY, value JSON, updated_at DATETIME)"
            ))
            row = await active.execute(text("SELECT value FROM meta WHERE key = :key"),
                                       {"key": key})
            current = row.scalar_one_or_none()
            if isinstance(current, dict):
                holder = str(current.get("owner") or "")
                held_at = float(current.get("at") or 0)
                if holder and holder != owner and now - held_at < ttl:
                    return False
            payload = {"owner": owner, "at": now}
            await active.execute(
                text("INSERT INTO meta (key, value, updated_at) VALUES (:key, :value, CURRENT_TIMESTAMP) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
                     "updated_at = CURRENT_TIMESTAMP"),
                {"key": key, "value": json.dumps(payload)},
            )
            return True

    digest = _advisory_digest(key)
    async with _advisory_session() as active:
        row = await active.execute(text("SELECT pg_try_advisory_lock(:digest)"),
                                   {"digest": digest})
        return bool(row.scalar_one())


async def _advisory_release(key: str, owner: str) -> None:
    """Освободить блокировку, удерживаемую этим же процессом."""
    if not _real_db():
        return
    if config.is_sqlite():
        async with _db_session() as active:
            row = await active.execute(text("SELECT value FROM meta WHERE key = :key"),
                                       {"key": key})
            current = row.scalar_one_or_none()
            if isinstance(current, dict) and str(current.get("owner") or "") == owner:
                await active.execute(text("DELETE FROM meta WHERE key = :key"), {"key": key})
        return
    digest = _advisory_digest(key)
    async with _advisory_session() as active:
        await active.execute(text("SELECT pg_advisory_unlock(:digest)"), {"digest": digest})


class _meta_lock_ctx:
    """Сериализует read-modify-write JSON в meta между процессами.

    Локальный asyncio.Lock не защищает от второго процесса бота (и от
    фоновых задач в другом event loop): два чтения и две записи одного
    ключа теряли чужие изменения. Дополнительно берём блокировку на
    уровне БД. Advisory на PostgreSQL снимается закрытием соединения
    при выходе из `_advisory_session()`, поэтому отдельного монитора
    отмены не нужно.
    """

    async def __aenter__(self) -> "_meta_lock_ctx":
        global _lock_owner, _lock_depth
        tid = id(asyncio.current_task())
        if _lock_owner == tid:
            _lock_depth += 1
            return self
        await _lock.acquire()
        _lock_owner = tid
        _lock_depth = 1
        try:
            if not await _advisory_acquire(_ADVISORY_KEY, _OWNER, _advisory_ttl):
                raise RuntimeError("блокировка метаданных музыки занята другим процессом")
        except Exception:
            _lock_owner = None
            _lock_depth = 0
            _lock.release()
            raise
        return self

    async def __aexit__(self, *exc: object) -> None:
        global _lock_owner, _lock_depth
        tid = id(asyncio.current_task())
        if _lock_owner == tid and _lock_depth > 1:
            _lock_depth -= 1
            return
        try:
            await _advisory_release(_ADVISORY_KEY, _OWNER)
        except Exception:
            log.debug("Блокировка метаданных музыки не снята", exc_info=True)
        finally:
            _lock_owner = None
            _lock_depth = 0
            _lock.release()


async def _write_meta(key: str, value: dict[str, Any], active=None) -> None:
    if active is None:
        await storage.meta_set(key, value)
        return
    await active.execute(
        text("INSERT INTO meta (key, value, updated_at) VALUES (:key, :value, CURRENT_TIMESTAMP) "
             "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
             "updated_at = CURRENT_TIMESTAMP"),
        {"key": key, "value": json.dumps(value, ensure_ascii=False)
         if config.is_sqlite() else value},
    )


async def _meta_update(key: str, update) -> Any:
    """Атомарное обновление одного ключа JSON в ``meta``.

    ``update`` получает текущее значение (dict или ``{}``) и возвращает
    пару ``(новое хранилище, результат вызывающему)``. С реальной БД чтение
    и запись идут в одной транзакции: два процесса не могут перезаписать
    чужие поля. В офлайн-режиме (stubcheck) работаем через
    `storage.meta_get`/`meta_set` под локальным `_meta_lock_ctx()`.
    """
    async def _run_update(current, active=None):
        stored, result = update(current)
        if isinstance(stored, dict):
            await _write_meta(key, stored, active)
        return result

    if not _real_db():
        async with _meta_lock_ctx():
            current = await storage.meta_get(key, {}) or {}
            return await _run_update(current if isinstance(current, dict) else {})

    from .db import engine

    async with _db_session() as active:
        row = await active.execute(text("SELECT value FROM meta WHERE key = :key"),
                                   {"key": key})
        raw = row.scalar_one_or_none()
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = {}
        current = raw if isinstance(raw, dict) else {}
        return await _run_update(current, active)


def history_of(user: dict, now: int | None = None) -> list[dict[str, Any]]:
    """История за 30 дней, новая запись первая; старые удаляются при чтении."""
    now = int(time.time() if now is None else now)
    data = dict(music._slot(user))
    result = []
    for item in data.get("history") or []:
        if not isinstance(item, dict) or not item.get("track_id"):
            continue
        try:
            at = int(item.get("at") or 0)
        except (TypeError, ValueError):
            continue
        if now - at <= HISTORY_TTL:
            result.append({"track_id": str(item["track_id"]), "at": at})
    data["history"] = result
    user[music.SLOT] = data
    return list(result)


def record_history(user: dict, track_id: str, now: int | None = None) -> None:
    now = int(time.time() if now is None else now)
    track_id = str(track_id or "")[:80]
    if not track_id:
        return
    items = [item for item in history_of(user, now) if item["track_id"] != track_id]
    items.insert(0, {"track_id": track_id, "at": now})
    data = dict(music._slot(user))
    data["history"] = items[:MAX_HISTORY]
    data["played"] = max(0, int(data.get("played") or 0)) + 1
    user[music.SLOT] = data


def remove_history(user: dict, track_id: str) -> bool:
    items = history_of(user)
    kept = [item for item in items if item["track_id"] != track_id]
    if len(kept) == len(items):
        return False
    data = dict(music._slot(user))
    data["history"] = kept
    user[music.SLOT] = data
    return True


def clear_history(user: dict) -> None:
    data = dict(music._slot(user))
    data["history"] = []
    user[music.SLOT] = data


def remember_query(user: dict, query: str) -> None:
    query = " ".join(str(query or "").split())[:200]
    if not query:
        return
    items = [item for item in recent_queries(user) if item.casefold() != query.casefold()]
    items.insert(0, query)
    data = dict(music._slot(user))
    data["recent"] = items[:MAX_RECENT]
    user[music.SLOT] = data


def recent_queries(user: dict) -> list[str]:
    return [str(item) for item in (music._slot(user).get("recent") or []) if item]


def set_profile(user: dict, *, about: str | None = None, hidden: bool | None = None) -> None:
    data = dict(music._slot(user))
    profile = dict(data.get("profile") or {})
    if about is not None:
        profile["about"] = " ".join(str(about).split())[:500]
    if hidden is not None:
        profile["hidden"] = bool(hidden)
    data["profile"] = profile
    user[music.SLOT] = data


def profile(user: dict) -> dict[str, Any]:
    data = music._slot(user)
    value = data.get("profile") or {}
    return {
        "about": str(value.get("about") or "")[:500],
        "hidden": bool(value.get("hidden")),
        "played": max(0, int(data.get("played") or 0)),
    }


def _uids(value: Any) -> list[str]:
    if isinstance(value, dict):
        value = value.get("users") or value.get("liked_by") or []
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(str(item) for item in value if str(item)))


def _counts(reactions: dict[str, Any], track_id: str) -> tuple[int, int]:
    likes = len(_uids((reactions.get(LIKES_KEY) or {}).get(track_id)))
    dislikes = len(_uids((reactions.get(DISLIKES_KEY) or {}).get(track_id)))
    return likes, dislikes


async def reaction_counts(track_id: str) -> tuple[int, int]:
    likes = await storage.meta_get(LIKES_KEY, {})
    dislikes = await storage.meta_get(DISLIKES_KEY, {})
    return len(_uids((likes or {}).get(track_id))), len(_uids((dislikes or {}).get(track_id)))


async def _toggle_reaction(track_id: str, uid: str | int, like: bool) -> tuple[bool, int, int]:
    track_id = str(track_id or "")[:80]
    uid = str(uid)
    if not track_id:
        return False, 0, 0
    primary_key = LIKES_KEY if like else DISLIKES_KEY
    other_key = DISLIKES_KEY if like else LIKES_KEY
    async with _meta_lock_ctx():
        primary = dict(await storage.meta_get(primary_key, {}) or {})
        other = dict(await storage.meta_get(other_key, {}) or {})
        users = _uids(primary.get(track_id))
        active = uid not in users
        if active:
            users.append(uid)
        else:
            users.remove(uid)
        primary[track_id] = users
        other_users = [item for item in _uids(other.get(track_id)) if item != uid]
        other[track_id] = other_users
        if _real_db():
            async with _db_session() as conn:
                await _write_meta(primary_key, primary, conn)
                await _write_meta(other_key, other, conn)
        else:
            await storage.meta_set(primary_key, primary)
            await storage.meta_set(other_key, other)
    return active, (len(users) if like else len(other_users)), (len(other_users) if like else len(users))


async def toggle_like(track_id: str, uid: str | int) -> tuple[bool, int, int]:
    return await _toggle_reaction(track_id, uid, True)


async def toggle_dislike(track_id: str, uid: str | int) -> tuple[bool, int, int]:
    return await _toggle_reaction(track_id, uid, False)


async def register_view(track_id: str) -> int:
    track_id = str(track_id or "")[:80]
    if not track_id:
        return 0
    def _inc(views):
        count = max(0, int(views.get(track_id) or 0)) + 1
        return {**views, track_id: count}, count
    return await _meta_update(VIEWS_KEY, _inc)


async def top_tracks(limit: int = 20) -> list[dict[str, Any]]:
    catalog = await storage.meta_get("music_catalog", {})
    views = await storage.meta_get(VIEWS_KEY, {})
    likes = await storage.meta_get(LIKES_KEY, {})
    result = []
    for track_id, raw in (catalog or {}).items():
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        item["id"] = str(track_id)
        item["views"] = max(0, int((views or {}).get(track_id) or 0))
        item["likes"] = len(_uids((likes or {}).get(track_id)))
        if item["views"] > 0 or item["likes"] > 0:
            result.append(item)
    result.sort(key=lambda item: (item["likes"], item["views"],
                                  int(item.get("duration") or 0)), reverse=True)
    return result[:max(1, min(int(limit), 100))]


async def random_track() -> dict[str, Any] | None:
    catalog = await storage.meta_get("music_catalog", {})
    choices = [(str(key), value) for key, value in (catalog or {}).items()
               if isinstance(value, dict)]
    if not choices:
        return None
    track_id, raw = secrets.SystemRandom().choice(choices)
    return {**raw, "id": track_id}


def _clean_track_id(value: Any) -> str:
    """Единая нормализация ID трека: обрезаем до 80 символов, как в каталоге."""
    return str(value or "").strip()[:80]


def _clean_playlist(raw: dict[str, Any], playlist_id: str = "") -> dict[str, Any]:
    return {
        "id": str(raw.get("id") or playlist_id)[:16],
        "name": music.safe_title(str(raw.get("name") or "Плейлист")),
        "founder_id": str(raw.get("founder_id") or ""),
        "tracks": list(dict.fromkeys(
            tid for tid in (_clean_track_id(item) for item in (raw.get("tracks") or [])) if tid
        ))[:MAX_PLAYLIST_TRACKS],
        "liked_by": _uids(raw.get("liked_by")),
        "views": max(0, int(raw.get("views") or 0)),
        "likes": len(_uids(raw.get("liked_by"))),
        "is_public": bool(raw.get("is_public", True)),
        "created": max(0, int(raw.get("created") or 0)),
    }


async def create_public_playlist(uid: str | int, name: str, *, is_public: bool = True) -> dict[str, Any] | None:
    uid = str(uid)
    return await _apply_playlists(lambda playlists: _create_playlist(
        playlists, uid, name, is_public=is_public
    ))


def _create_playlist(playlists: dict[str, Any], uid: str, name: str,
                     *, is_public: bool = True) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Новый плейлист. Возвращает (всё хранилище, созданный плейлист или None)."""
    owned = [item for item in playlists.values()
             if isinstance(item, dict) and str(item.get("founder_id")) == uid]
    if len(owned) >= MAX_PUBLIC_PLAYLISTS:
        return playlists, None
    playlist_id = secrets.token_hex(8)
    item = _clean_playlist({
        "id": playlist_id, "name": name, "founder_id": uid,
        "is_public": is_public, "created": int(time.time()),
    }, playlist_id)
    return {**playlists, playlist_id: item}, dict(item)


async def _apply_playlists(update) -> Any:
    """Атомарное обновление плейлистов под кросс-процессной блокировкой."""
    async with _meta_lock_ctx():
        return await _meta_update(PLAYLISTS_KEY, update)


async def toggle_public_track(playlist_id: str, uid: str | int, track_id: str) -> bool | None:
    uid = str(uid)
    track_id = _clean_track_id(track_id)
    if not track_id:
        return None
    return await _apply_playlists(lambda playlists: _toggle_playlist_track(
        playlists, playlist_id, uid, track_id
    ))


def _toggle_playlist_track(playlists: dict[str, Any], playlist_id: str,
                           uid: str, track_id: str) -> tuple[dict[str, Any], bool | None]:
    """Одно обновление JSON: вернуть (хранилище, добавлено/убрано/отказ)."""
    raw = playlists.get(playlist_id)
    if not isinstance(raw, dict) or str(raw.get("founder_id")) != uid:
        return playlists, None
    item = _clean_playlist(raw, playlist_id)
    tracks = list(item["tracks"])
    if track_id in tracks:
        tracks.remove(track_id)
        added = False
    elif len(tracks) >= MAX_PLAYLIST_TRACKS:
        return playlists, None
    else:
        tracks.append(track_id)
        added = True
    item["tracks"] = tracks
    return {**playlists, playlist_id: item}, added


async def public_playlist_view(playlist_id: str, viewer_id: str | int, *, count_view: bool = True) -> dict[str, Any] | None:
    viewer_id = str(viewer_id)
    return await _apply_playlists(lambda playlists: _view_playlist(
        playlists, playlist_id, viewer_id, count_view=count_view
    ))


def _view_playlist(playlists: dict[str, Any], playlist_id: str, viewer_id: str,
                   *, count_view: bool) -> tuple[dict[str, Any], dict[str, Any] | None]:
    raw = playlists.get(playlist_id)
    if not isinstance(raw, dict):
        return playlists, None
    item = _clean_playlist(raw, playlist_id)
    if not item["is_public"] and item["founder_id"] != viewer_id:
        return playlists, None
    if count_view and item["founder_id"] != viewer_id:
        item["views"] += 1
        playlists = {**playlists, playlist_id: item}
    return playlists, dict(item)


async def toggle_playlist_like(playlist_id: str, uid: str | int) -> bool | None:
    uid = str(uid)
    return await _apply_playlists(lambda playlists: _like_playlist(
        playlists, playlist_id, uid
    ))


def _like_playlist(playlists: dict[str, Any], playlist_id: str,
                   uid: str) -> tuple[dict[str, Any], bool | None]:
    raw = playlists.get(playlist_id)
    if not isinstance(raw, dict):
        return playlists, None
    item = _clean_playlist(raw, playlist_id)
    if not item["is_public"] and item["founder_id"] != uid:
        return playlists, None
    users = list(item["liked_by"])
    active = uid not in users
    if active:
        users.append(uid)
    else:
        users.remove(uid)
    item["liked_by"] = users
    item["likes"] = len(users)
    return {**playlists, playlist_id: item}, active


async def user_playlists(uid: str | int) -> list[dict[str, Any]]:
    """Все плейлисты владельца, включая скрытые из публичного топа."""
    playlists = await storage.meta_get(PLAYLISTS_KEY, {})
    result = [_clean_playlist(raw, str(key)) for key, raw in (playlists or {}).items()
              if isinstance(raw, dict) and str(raw.get("founder_id")) == str(uid)]
    result.sort(key=lambda item: item["created"], reverse=True)
    return result


async def top_playlists(limit: int = 20) -> list[dict[str, Any]]:
    playlists = await storage.meta_get(PLAYLISTS_KEY, {})
    result = [_clean_playlist(raw, str(key)) for key, raw in (playlists or {}).items()
              if isinstance(raw, dict) and raw.get("is_public", True)]
    result.sort(key=lambda item: (item["likes"], item["views"], item["created"]), reverse=True)
    return result[:max(1, min(int(limit), 100))]


async def delete_public_playlist(playlist_id: str, uid: str | int) -> bool:
    return await _apply_playlists(lambda playlists: _delete_playlist(
        playlists, playlist_id, str(uid)
    ))


def _delete_playlist(playlists: dict[str, Any], playlist_id: str,
                     uid: str) -> tuple[dict[str, Any], bool]:
    raw = playlists.get(playlist_id)
    if not isinstance(raw, dict) or str(raw.get("founder_id")) != uid:
        return playlists, False
    rest = dict(playlists)
    rest.pop(playlist_id, None)
    return rest, True


async def clear_public_playlist(playlist_id: str, uid: str | int) -> bool:
    """Убрать все треки из плейлиста (только владелец)."""
    return await _apply_playlists(lambda playlists: _clear_playlist(
        playlists, playlist_id, str(uid)
    ))


def _clear_playlist(playlists: dict[str, Any], playlist_id: str,
                    uid: str) -> tuple[dict[str, Any], bool]:
    raw = playlists.get(playlist_id)
    if not isinstance(raw, dict) or str(raw.get("founder_id")) != uid:
        return playlists, False
    item = _clean_playlist(raw, playlist_id)
    item["tracks"] = []
    return {**playlists, playlist_id: item}, True


async def reaction_state(track_id: str, uid: str | int) -> dict[str, int]:
    """Состояние реакций пользователя и просмотров для карточки трека."""
    uid = str(uid)
    likes = await storage.meta_get(LIKES_KEY, {})
    dislikes = await storage.meta_get(DISLIKES_KEY, {})
    views = await storage.meta_get(VIEWS_KEY, {})
    liked = uid in _uids((likes or {}).get(track_id))
    disliked = uid in _uids((dislikes or {}).get(track_id))
    return {
        "likes": len(_uids((likes or {}).get(track_id))),
        "dislikes": len(_uids((dislikes or {}).get(track_id))),
        "views": max(0, int((views or {}).get(track_id) or 0)),
        "liked": int(liked),
        "disliked": int(disliked),
    }


async def share_track(track_id: str) -> dict[str, Any] | None:
    from . import musicsearch

    track = await musicsearch.catalog_get(track_id)
    return {**track, "id": track_id} if track else None


async def share_playlist(playlist_id: str, uid: str | int) -> dict[str, Any] | None:
    return await public_playlist_view(playlist_id, uid, count_view=False)


async def stats(user: dict, uid: str | int | None = None) -> dict[str, int]:
    """Прослушано/лайки/избранное/плейлисты для карточки профиля."""
    likes = await storage.meta_get(LIKES_KEY, {})
    uid = str(uid if uid is not None else (user.get("id") or user.get("uid") or ""))
    own_likes = sum(1 for users in (likes or {}).values() if uid and uid in _uids(users))
    playlists = await storage.meta_get(PLAYLISTS_KEY, {})
    own_playlists = sum(1 for item in (playlists or {}).values()
                        if isinstance(item, dict) and str(item.get("founder_id")) == uid)
    return {
        "played": profile(user)["played"],
        "likes": own_likes,
        "saved": len(music.saved_tracks(user)),
        "playlists": own_playlists,
    }
