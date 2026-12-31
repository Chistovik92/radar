# -*- coding: utf-8 -*-
"""Динамические версии релизов HydraVPN и HydraVPN for Routers (6.1.11).

Кнопка «Скачать 0.8.3» на лендинге раньше брала версию из статического
контента CMS и устаревала при каждом релизе GitHub. Модуль читает последний
релиз через GitHub REST API (с кэшем в ``meta`` основной базы и резервным
значением из схемы контента), отдаёт актуальный номер и ссылку на страницу
релиза, а также список изданий Android (PRO и Lite) из ассетов релиза.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import json
import logging
import re
from aiohttp import ClientSession, ClientTimeout
from datetime import datetime, timedelta, timezone
from typing import Any

from . import secrets as secrets_module

log = logging.getLogger("radar.github_releases")

META_KEY = "hydra_releases_cache"
CACHE_TTL = timedelta(hours=1)
REQUEST_TIMEOUT = 6.0
FALLBACK = {
    "client_version": "0.8.3",
    "router_version": "1.3.3",
    "client_url": "https://github.com/Chistovik92/HydraVPN/releases",
    "router_url": "https://github.com/Chistovik92/HydraVPNforRouters/releases",
    "editions": [],
    "updated_at": "",
}
REPOS = {
    "client": "Chistovik92/HydraVPN",
    "router": "Chistovik92/HydraVPNforRouters",
}
# Ищем последний стабильный релиз; если его нет — самый свежий пре-релиз
# (например, v0.8.7-a с двумя изданиями Android: Pro и Lite).
TAG_RE = re.compile(r"^v?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)$")


def _version(tag: str) -> str:
    match = TAG_RE.match(str(tag or "").strip())
    return match.group(1) if match else ""


def _sort_key(item: dict[str, Any]) -> tuple[int, int, int, str]:
    """Ключ сортировки семантической версии, включая альфа/бета-суффиксы."""
    version = _version(item.get("tag_name") or "")
    core = version.split("-", 1)[0]
    parts = [int(x) for x in core.split(".")] + [0] * (3 - len(core.split(".")))
    suffix = version.split("-", 1)[1] if "-" in version else ""
    # Стабильный релиз > pre-release с тем же номером.
    return (parts[0], parts[1], parts[2], "" if not suffix else suffix)


def pick_release(releases: list[dict[str, Any]], allow_prerelease: bool = True,
) -> dict[str, Any] | None:
    """Выбрать самый свежий подходящий релиз по списку GitHub API."""
    candidates = [
        item for item in releases
        if _version(item.get("tag_name") or "")
        and not item.get("draft")
        and (allow_prerelease or not item.get("prerelease"))
    ]
    if not candidates:
        return None
    return max(candidates, key=_sort_key)


def editions_from_assets(assets: list[dict[str, Any]], version: str) -> list[dict[str, str]]:
    """Определить издания Android (PRO и Lite) по именам ассетов релиза."""
    names = [str(item.get("name") or "") for item in assets]
    editions: list[dict[str, str]] = []
    # Файлы Hydra-full-* относятся к PRO, HydraLite-full-* — к Lite.
    for prefix, label, package in (
        ("HydraLite-full-", "Lite", "ru.gidravpn.hydralite"),
        ("Hydra-full-", "PRO", "ru.gidravpn.hydra"),
    ):
        apks = [
            name for name in names
            if name.startswith(prefix) and version in name and name.endswith(".apk")
        ]
        if not apks:
            continue
        editions.append({
            "label": label,
            "package": package,
            "arm64": next((n for n in apks if "arm64-v8a" in n), ""),
            "armv7": next((n for n in apks if "armeabi-v7a" in n), ""),
            "x86_64": next((n for n in apks if "x86_64" in n), ""),
            "x86": next((n for n in apks if "-x86.apk" in n), ""),
        })
    return editions


async def _fetch(url: str) -> Any:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "radar-landing"}
    token = str(secrets_module.get("GITHUB_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    timeout = ClientTimeout(total=REQUEST_TIMEOUT)
    async with ClientSession(timeout=timeout) as session:
        async with session.get(url, headers=headers) as response:
            response.raise_for_status()
            return await response.json()


async def fetch_versions() -> dict[str, Any]:
    """Опросить GitHub API и собрать версии, ссылки и издания Android."""
    async def one(kind: str, repo: str) -> dict[str, Any]:
        releases = await _fetch(f"https://api.github.com/repos/{repo}/releases?per_page=15")
        if not isinstance(releases, list):
            return {}
        chosen = pick_release(releases, allow_prerelease=True)
        editions = editions_from_assets(chosen.get("assets") or [], _version(chosen["tag_name"])) if chosen else []
        if len(editions) < 2:
            stable = pick_release(releases, allow_prerelease=False)
            if stable:
                chosen = stable
                editions = editions_from_assets(chosen.get("assets") or [], _version(chosen["tag_name"]))
        if not chosen:
            return {}
        version = _version(chosen["tag_name"])
        return {
            f"{kind}_version": version,
            f"{kind}_url": chosen.get("html_url") or FALLBACK[f"{kind}_url"],
            "prerelease": bool(chosen.get("prerelease")),
            "editions": editions if kind == "client" else [],
        }

    results = await asyncio.gather(
        one("client", REPOS["client"]),
        one("router", REPOS["router"]),
        return_exceptions=True,
    )
    data = dict(FALLBACK)
    data["prerelease"] = False
    for item in results:
        if isinstance(item, dict):
            data.update({key: value for key, value in item.items() if value or key == "prerelease"})
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    return data


async def _cached(repo) -> dict[str, Any]:
    from .db import repo as db_repo

    try:
        stored = await db_repo.get_meta(META_KEY)
    except Exception:  # noqa: BLE001 — база может быть недоступна при старте
        stored = {}
    if isinstance(stored, dict) and stored.get("updated_at"):
        try:
            stamp = datetime.fromisoformat(stored["updated_at"])
            if datetime.now(timezone.utc) - stamp < CACHE_TTL and stored.get("client_version"):
                return {**FALLBACK, **stored}
        except ValueError:
            pass
    return {}


async def _save_cache(repo, value: dict[str, Any]) -> None:
    from .db import repo as db_repo

    try:
        await db_repo.set_meta(META_KEY, value)
    except Exception:  # noqa: BLE001
        log.debug("Не удалось закэшировать версии релизов", exc_info=True)


async def load_versions(force: bool = False) -> dict[str, Any]:
    """Актуальные версии: кэш meta → GitHub API → значения по умолчанию."""
    cached = {} if force else await _cached(None)
    if cached:
        return cached
    try:
        fresh = await fetch_versions()
    except Exception:  # noqa: BLE001 — сеть/лимит GitHub не ломают лендинг
        log.warning("GitHub API недоступен, используются версии по умолчанию", exc_info=True)
        return dict(FALLBACK)
    if fresh.get("client_version"):
        await _save_cache(None, fresh)
    return fresh


def merge_content(content: dict[str, Any], versions: dict[str, Any]) -> dict[str, Any]:
    """Подставить динамические версии в контент лендинга (без правки CMS)."""
    merged = json.loads(json.dumps(content, ensure_ascii=False))
    downloads = merged.setdefault("downloads", {})
    if versions.get("client_version"):
        downloads["client_version"] = versions["client_version"]
    if versions.get("router_version"):
        downloads["router_version"] = versions["router_version"]
    if versions.get("client_url"):
        downloads["client_release_url"] = versions["client_url"]
    if versions.get("router_url"):
        downloads["router_release_url"] = versions["router_url"]
    downloads["client_editions"] = versions.get("editions") or []
    downloads["editions"] = versions.get("editions") or []
    return merged
