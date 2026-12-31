"""AI Star: активация подписки по коду доступа и каталог агентов.

Откуда протокол
---------------
Повторён по `winOpenCodeMod` (`src/aistar.ts`, `src/index.ts`):

* `https://ai.starimg.ru` — публичная страница, в HTML которой лежит
  `window.__STARIMG_BOOTSTRAP__=` с полями `csrf` и `models` (категории
  с моделями), а после активации — `state.key` с `api_key` и `base_url`;
* активация — POST `/` form-urlencoded (`csrf_token`, `lang`, `access_code`)
  с cookie `tokens_user_csrf`; ответ — та же HTML-страница с обновлённым
  bootstrap. Отдельного `/api/activate` нет;
* `GET https://ai.starimg.ru/v1/models` с `Authorization: Bearer <api_key>`
  отдаёт `{"data": [{"id": "...", "display_name": "..."}]}` — список
  агентов/моделей, доступных подписке;
* диалог идёт через OpenAI-совместимый `POST {base_url}/chat/completions`.

Никаких встроенных кодов или ключей здесь нет: подписку вводит человек
в разделе «Агенты» веб-панели. Отказ сервиса всегда возвращается как
человекочитаемая ошибка, а не подменяется выдуманным успехом.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import aiohttp

from . import provider, secrets

log = logging.getLogger("radar.aistar")

BASE_URL = "https://ai.starimg.ru"
BOOTSTRAP_MARKER = "window.__STARIMG_BOOTSTRAP__="
BOOTSTRAP_END = ";</script>"
KEY_ENV = "AI_STAR_API_KEY"
ACCESS_CODE_ENV = "AI_STAR_ACCESS_CODE"
BASE_URL_ENV = "AI_STAR_BASE_URL"
MODEL_ENV = provider.model_env(provider.AI_STAR)
TIMEOUT = 25
CACHE_SECONDS = 300

_CODE_RE = re.compile(r"^[A-Z0-9]{16,20}$")
_KEY_RE = re.compile(r"^sk-star-")
_CSRF_COOKIE = re.compile(r"(tokens_user_csrf=[^;]+)")


class AIStarError(RuntimeError):
    """Ошибка обращения к AI Star с текстом для человека."""


@dataclass(frozen=True)
class Activation:
    """Данные активированной подписки, полученные от сайта AI Star."""

    access_code: str
    api_key: str
    base_url: str
    service: str = ""
    limit: int = 0
    used: int = 0
    activated_at: str = ""


@dataclass(frozen=True)
class StarAgent:
    """Один агент (модель) из каталога AI Star."""

    id: str
    name: str
    category: str = ""
    category_label: str = ""
    context_window: str = ""
    multiplier: float = 0.0
    modalities: str = ""


@dataclass
class Catalog:
    """Результат загрузки каталога: агенты, источник и диагностика."""

    agents: list[StarAgent] = field(default_factory=list)
    source: str = ""
    detail: str = ""


# Кэш каталога по ключу подписки: в панели список не должен ходить на
# сервер на каждый просмотр страницы, но новая подписка сразу получает
# свой список (ключ входит в ключ кэша).
_cached: tuple[str, float, Catalog] | None = None


def normalize_code(raw: str) -> str:
    """Код доступа: 16–20 заглавных букв и цифр, как в моде."""
    return (raw or "").strip().upper()


def valid_code(raw: str) -> bool:
    return bool(_CODE_RE.match(normalize_code(raw)))


def is_api_key(raw: str) -> bool:
    """Ключ AI Star начинается с `sk-star-`."""
    return bool(_KEY_RE.match((raw or "").strip()))


def base_url() -> str:
    """Адрес API. По умолчанию `https://ai.starimg.ru/v1`."""
    custom = (secrets.get(BASE_URL_ENV) or "").strip().rstrip("/")
    root = custom or BASE_URL
    info = provider.PROVIDERS[provider.AI_STAR]
    if custom and custom != info.base_url.rstrip("/"):
        # Адрес подписки из bootstrap сохраняется отдельно: он может
        # отличаться от публичного корня (например регистрация через регион).
        return root if root.endswith("/v1") else f"{root}/v1"
    return info.base_url


def api_key() -> str:
    return (secrets.get(KEY_ENV) or "").strip()


def access_code() -> str:
    return (secrets.get(ACCESS_CODE_ENV) or "").strip()


def selected_model() -> str:
    """Выбранный агент (модель) AI Star."""
    return provider.model_of(provider.AI_STAR)


def _read_bootstrap(html: str) -> dict[str, Any]:
    start = html.find(BOOTSTRAP_MARKER)
    if start < 0:
        raise AIStarError("Страница AI Star не вернула данные подписки (bootstrap не найден).")
    start += len(BOOTSTRAP_MARKER)
    end = html.find(BOOTSTRAP_END, start)
    if end < 0:
        raise AIStarError("Страница AI Star вернула неполные данные подписки.")
    try:
        payload = json.loads(html[start:end])
    except ValueError as exc:
        raise AIStarError("Не удалось разобрать данные страницы AI Star.") from exc
    if not isinstance(payload, dict):
        raise AIStarError("Данные страницы AI Star имеют неожиданный формат.")
    return payload


def _csrf_cookie(response: aiohttp.ClientResponse) -> dict[str, str]:
    found = _CSRF_COOKIE.search(response.headers.get("Set-Cookie") or "")
    return {"Cookie": found.group(1)} if found else {}


def invalidate_cache() -> None:
    global _cached
    _cached = None


async def fetch_bootstrap() -> dict[str, Any]:
    """Читает публичную страницу и её bootstrap вместе с cookie."""
    timeout = aiohttp.ClientTimeout(total=TIMEOUT)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(BASE_URL) as response:
                html = await response.text(errors="replace")
                if response.status != 200:
                    raise AIStarError(f"AI Star не ответил: HTTP {response.status}.")
                return {
                    "bootstrap": _read_bootstrap(html),
                    "cookie": _csrf_cookie(response),
                }
    except aiohttp.ClientError as exc:
        raise AIStarError(f"AI Star недоступен: {type(exc).__name__}") from exc


async def activate(raw_code: str) -> Activation:
    """Активирует код доступа и возвращает `api_key`/`base_url` подписки.

    В ответ сервер присылает ту же HTML-страницу с `state.key` и
    `state.err`. Ошибка сервера пробрасывается без подмены: если ключ
    не выдан, подписка не считается активированной.
    """
    code = normalize_code(raw_code)
    if not valid_code(code):
        raise AIStarError("Код доступа AI Star: 16–20 заглавных латинских букв и цифр.")

    timeout = aiohttp.ClientTimeout(total=TIMEOUT)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(BASE_URL) as response:
                html = await response.text(errors="replace")
                if response.status != 200:
                    raise AIStarError(f"AI Star не ответил: HTTP {response.status}.")
                bootstrap = _read_bootstrap(html)
                cookie = _csrf_cookie(response)
            csrf = str(bootstrap.get("csrf") or "").strip()
            if not csrf:
                raise AIStarError("Не удалось получить CSRF-токен страницы AI Star.")
            form = urlencode({"csrf_token": csrf, "lang": "en", "access_code": code})
            async with session.post(
                BASE_URL,
                data=form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                    **cookie,
                },
            ) as response:
                status = response.status
                activated = _read_bootstrap(await response.text(errors="replace"))
    except aiohttp.ClientError as exc:
        raise AIStarError(f"AI Star недоступен: {type(exc).__name__}") from exc

    state = activated.get("state") or {}
    err = str(state.get("err") or "").strip()
    key = state.get("key") or {}
    api = str(key.get("api_key") or "").strip()
    if err or status != 200 or not api:
        raise AIStarError(err or f"Активация не удалась: HTTP {status}, ключ не выдан.")

    root = str(key.get("base_url") or BASE_URL).strip().rstrip("/")
    if not root.endswith("/v1"):
        root = f"{root}/v1"
    try:
        limit = int(key.get("limit") or 0)
        used = int(key.get("used") or 0)
    except (TypeError, ValueError):
        limit, used = 0, 0
    return Activation(
        access_code=str(key.get("access_code") or code),
        api_key=api,
        base_url=root,
        service=str(key.get("service") or ""),
        limit=limit,
        used=used,
        activated_at=str(key.get("activated_at") or ""),
    )


def _agents_from_models(rows: Any, source: str, detail: str = "") -> Catalog:
    """Приводит список моделей API к списку агентов."""
    found: list[StarAgent] = []
    seen: set[str] = set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        model_id = str(row.get("id") or "").strip()
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        try:
            multiplier = float(row.get("multiplier") or 0)
        except (TypeError, ValueError):
            multiplier = 0.0
        found.append(StarAgent(
            id=model_id,
            name=str(row.get("display_name") or model_id).strip(),
            category=str(row.get("category") or ""),
            category_label=str(row.get("category_label") or ""),
            context_window=str(row.get("context_window") or ""),
            multiplier=multiplier,
            modalities=str(row.get("modalities") or ""),
        ))
    return Catalog(agents=found, source=source, detail=detail)


async def fetch_models(token: str) -> Catalog:
    """Загружает список агентов по ключу подписки (`GET /v1/models`)."""
    token = (token or "").strip()
    if not token:
        raise AIStarError("Ключ API AI Star не задан — сначала активируйте подписку.")
    root = base_url()
    timeout = aiohttp.ClientTimeout(total=TIMEOUT)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(
                f"{root}/models",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            ) as response:
                body = await response.text(errors="replace")
                if response.status != 200:
                    payload = {}
                    try:
                        payload = json.loads(body)
                    except ValueError:
                        pass
                    reason = ""
                    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                        reason = str(payload["error"].get("message") or "")
                    raise AIStarError(
                        f"AI Star /v1/models: HTTP {response.status}"
                        + (f" ({reason})" if reason else f": {body[:180]}")
                    )
                payload = json.loads(body)
    except ValueError as exc:
        raise AIStarError("AI Star вернул некорректный JSON со списком агентов.") from exc

    rows = payload.get("data") if isinstance(payload, dict) else payload
    catalog = _agents_from_models(rows, f"API подписки ({root})")
    if not catalog.agents:
        raise AIStarError("AI Star вернул пустой список агентов.")
    return catalog


async def fetch_bootstrap_agents() -> Catalog:
    """Публичный каталог моделей со страницы AI Star (без подписки).

    Используется как диагностика до активации: показывает, какие агенты
    вообще существуют у сервиса, но не заменяет `/v1/models` по ключу.
    """
    payload = (await fetch_bootstrap())["bootstrap"]
    rows: list[dict[str, Any]] = []
    for category in payload.get("models") or []:
        if not isinstance(category, dict):
            continue
        for model in category.get("models") or []:
            if isinstance(model, dict):
                rows.append({
                    **model,
                    "category": category.get("id") or "",
                    "category_label": category.get("label") or "",
                })
    catalog = _agents_from_models(rows, "публичная страница AI Star",
                                  "Подписка не активирована: показан публичный каталог.")
    if not catalog.agents:
        raise AIStarError("Публичный каталог агентов AI Star пуст или изменился.")
    return catalog


async def catalog(refresh: bool = False) -> Catalog:
    """Каталог агентов: по ключу подписки, иначе публичный с подсказкой."""
    global _cached
    token = api_key()
    cache_key = token or "-"
    now = time.monotonic()
    if not refresh and _cached is not None:
        saved_key, saved_at, saved = _cached
        if saved_key == cache_key and now - saved_at < CACHE_SECONDS:
            return saved
    try:
        found = await fetch_models(token) if token else await fetch_bootstrap_agents()
    except AIStarError as exc:
        if token:
            found = Catalog(source="ошибка загрузки", detail=str(exc))
        else:
            raise
    _cached = (cache_key, now, found)
    return found


async def check() -> provider.Health:
    """Проверка подписки для `/provider health` и меню бота."""
    health = provider.Health(provider=provider.AI_STAR)
    token = api_key()
    if not token:
        health.detail = "ключ подписки не задан"
        return health
    try:
        found = await fetch_models(token)
    except AIStarError as exc:
        health.detail = str(exc)
        return health
    health.ok = True
    health.balance = f"агентов доступно: {len(found.agents)}"
    health.detail = "подписка подключена"
    return health


def save_activation(result: Activation) -> bool:
    """Сохраняет ключ/код/адрес подписки в `.env` одним проходом."""
    invalidate_cache()
    return secrets.write_many({
        KEY_ENV: result.api_key,
        ACCESS_CODE_ENV: result.access_code,
        BASE_URL_ENV: result.base_url,
    })


def save_api_key(token: str) -> bool:
    """Сохраняет введённый вручную ключ `sk-star-...` без активации."""
    invalidate_cache()
    return secrets.write(KEY_ENV, token.strip())


def choose_model(model_id: str) -> bool:
    """Запоминает выбранного агента AI Star без перезапуска."""
    return provider.set_model(provider.AI_STAR, model_id)
