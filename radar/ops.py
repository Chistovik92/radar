"""Действия администрации, общие для панели и консоли (с 5.9.8).

Раньше правка партнёрских проектов и перезапуск бота жили внутри
обработчиков веб-панели, и консоли пришлось бы повторять их логику. А две
копии правил расходятся: лимит проектов, разбор формы и порядок действий
в одном месте обновили бы, в другом — забыли. Здесь они лежат один раз;
панель и консоль зовут эти функции и каждая добавляет своё — редирект или
вывод, запись в журнал действий.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import logging
import socket
from dataclasses import dataclass
from typing import Any

log = logging.getLogger("radar.ops")


@dataclass
class Result:
    ok: bool
    message: str
    extra: str = ""      # что вызывающему нужно для журнала: «changed», «added»…


# --------------------------------------------------------------------------
#  Партнёрские проекты
# --------------------------------------------------------------------------

async def partner_save(data: Any) -> Result:
    """Заводит или правит проект по полям формы (словарь или форма панели)."""
    from . import partners

    projects = await partners.load()
    slug = str(data.get("slug", "")).strip().lower()
    existing = next((item for item in projects if item.slug == slug), None)
    if existing is None and len(projects) >= partners.MAX_PROJECTS:
        return Result(False, f"Больше {partners.MAX_PROJECTS} проектов не бывает")

    # Разбор формы живёт в самом модуле партнёров: второй набор правил
    # разошёлся бы с ботом.
    project = partners.from_form(data, existing)
    if project is None:
        return Result(False, "Проверьте короткое имя, название и ссылку")

    rest = [item for item in projects if item.slug != project.slug]
    await partners.save(rest + [project])
    return Result(True, f"Сохранено: {project.title}",
                  ("changed" if existing else "added") + ":" + project.slug)


async def partner_remove(slug: str) -> Result:
    from . import partners

    slug = (slug or "").strip().lower()
    projects = await partners.load()
    rest = [item for item in projects if item.slug != slug]
    if len(rest) == len(projects):
        return Result(False, "Такого проекта нет")
    await partners.save(rest)
    return Result(True, "Проект удалён", slug)


# --------------------------------------------------------------------------
#  Перезапуск бота
# --------------------------------------------------------------------------

# Ссылки на задачи: asyncio держит на них только слабую, и перезапуск,
# о котором никто не помнит, мог бы не состояться.
_tasks: set[asyncio.Task] = set()


async def restart_bot(delay: float = 2.0) -> Result:
    """Перезапускает контейнер бота через docker.sock.

    Ответ вызывающему должен успеть уйти: перезапускается тот самый процесс,
    что отвечает, поэтому само действие откладывается.
    """
    from . import dockerapi

    if not dockerapi.available():
        return Result(False, "Нет доступа к docker — перезапустите на сервере")

    async def later() -> None:
        await asyncio.sleep(delay)
        docker = await dockerapi.session()
        try:
            name = "radar_container"
            if not await dockerapi.container_exists(docker, name):
                name = socket.gethostname()
            await dockerapi.container_action(docker, name, "restart")
        except Exception:  # noqa: BLE001
            log.warning("Перезапуск бота не удался", exc_info=True)
        finally:
            await docker.close()

    task = asyncio.get_running_loop().create_task(later())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return Result(True, "Перезапуск начат — через полминуты бот вернётся")


# --------------------------------------------------------------------------
#  ИИ: свои агенты, модели (с 5.9.9)
# --------------------------------------------------------------------------

async def agent_save(data: Any) -> Result:
    """Свой ИИ-агент в слоте. Пустой ключ — «оставить прежний»: значение
    показано маской, и заставлять вводить его заново при правке названия —
    верный способ потерять рабочий ключ."""
    from . import agents

    slot = str(data.get("slot", ""))
    if not agents.valid_slot(slot):
        return Result(False, "Свободных слотов нет")
    url = str(data.get("url", ""))
    if not agents.valid_url(url):
        return Result(False, "Адрес должен начинаться с http:// или https://")
    key = str(data.get("key", "")).strip()
    if not key:
        existing = next((item for item in agents.load() if item.slot == int(slot)), None)
        key = existing.key if existing else ""
    if not agents.save(int(slot), str(data.get("title", "")), url, key,
                       str(data.get("model", ""))):
        return Result(False, "Записать не удалось — проверьте права на .env")
    return Result(True, f"Агент в слоте {slot} сохранён", slot)


async def agent_remove(slot: str) -> Result:
    from . import agents

    if not agents.valid_slot(slot) or not agents.forget(int(slot)):
        return Result(False, "Такого слота нет")
    return Result(True, "Агент удалён", str(slot))


async def agent_model(name: str, model: str) -> Result:
    from . import provider

    if name not in provider.all_infos():
        return Result(False, "Неизвестный провайдер")
    if not provider.set_model(name, model):
        return Result(False, "Записать не удалось")
    return Result(True, f"Модель {name} сохранена", name)


# --------------------------------------------------------------------------
#  AI Star: подписка и выбор агента (с 6.1.0)
# --------------------------------------------------------------------------

async def _sync_support_stt() -> None:
    """Пробрасывает ключ AI Star в .env для транскрибации голосовых в поддержке."""
    from . import secrets

    key = secrets.get("AI_STAR_API_KEY")
    base = secrets.get("AI_STAR_BASE_URL") or "https://ai.starimg.ru/v1"
    if not key:
        return
    values = {}
    if secrets.get("SUPPORT_STT_API_KEY") != key:
        values["SUPPORT_STT_API_KEY"] = key
    if secrets.get("SUPPORT_STT_API_URL") != base:
        values["SUPPORT_STT_API_URL"] = base
    if values:
        secrets.write_many(values)


async def aistar_activate(code: str) -> Result:
    """Активирует код доступа AI Star и делает его основным провайдером."""
    from . import aistar, provider

    try:
        activated = await aistar.activate(code)
    except aistar.AIStarError as exc:
        return Result(False, str(exc))
    if not aistar.save_activation(activated):
        return Result(False, "Не удалось записать подписку — проверьте права на .env")
    provider.select(provider.AI_STAR)
    await _sync_support_stt()
    return Result(
        True,
        f"Подписка AI Star активирована. Ключ сохранён, агент выбран в списке ниже."
        + (f" Лимит: {activated.limit}, использовано: {activated.used}."
           if activated.limit or activated.used else ""),
        "activate",
    )


async def aistar_key(token: str) -> Result:
    """Сохраняет уже выданный ключ `sk-star-...` без активации кодом."""
    from . import aistar, provider

    token = (token or "").strip()
    if not token:
        return Result(False, "Введите ключ API AI Star (начинается с sk-star-)")
    if not aistar.is_api_key(token):
        return Result(False, "Ключ AI Star должен начинаться с sk-star-")
    if not aistar.save_api_key(token):
        return Result(False, "Не удалось записать ключ — проверьте права на .env")
    provider.select(provider.AI_STAR)
    await _sync_support_stt()
    return Result(True, "Ключ AI Star сохранён. Загрузите список агентов ниже.", "key")


async def aistar_check() -> Result:
    """Проверяет соединение и подписку, не подменяя отказ успехом."""
    from . import aistar

    health = await aistar.check()
    if not health.ok:
        return Result(False, f"AI Star недоступен: {health.detail or 'нет ответа'}")
    return Result(True, f"Соединение с AI Star проверено: {health.balance}", "check")


async def aistar_models(refresh: bool = True) -> Result:
    """Загружает каталог агентов AI Star и сообщает о результате."""
    from . import aistar

    try:
        found = await aistar.catalog(refresh=refresh)
    except aistar.AIStarError as exc:
        return Result(False, f"Не удалось загрузить агентов AI Star: {exc}")
    if found.detail:
        return Result(False, found.detail)
    return Result(True, f"Загружено агентов AI Star: {len(found.agents)} ({found.source})",
                  str(len(found.agents)))


async def aistar_select(model: str) -> Result:
    """Выбирает конкретного агента AI Star для разбора и ассистента."""
    from . import aistar, provider

    model = (model or "").strip()
    if not model:
        return Result(False, "Выберите агента из списка")
    if not aistar.api_key():
        return Result(False, "Сначала активируйте подписку или задайте ключ AI Star")
    if not provider.select(provider.AI_STAR):
        return Result(False, "Не удалось выбрать провайдера AI Star")
    if not aistar.choose_model(model):
        return Result(False, "Не удалось сохранить выбранного агента — проверьте права на .env")
    return Result(True, f"Агент AI Star выбран: {model} (разбор новостей и ассистент)", model)


async def agent_config(values: dict) -> Result:
    """Правка уже введённых ИИ-настроек (провайдер, роутеры, Gemini, AI Star)."""
    from . import aistar, provider, secrets

    allowed = {
        "AI_PROVIDER", "AI_STAR_BASE_URL", "AI_STAR_ACCESS_CODE",
        "AI_STAR_API_KEY", "GEMINI_API_KEY",
        "GEMINI_MODEL", "GEMINI_MODEL_ANALYSIS", "AI_MODEL_GEMINI",
        "AI_MODEL_AISTAR", "OPENROUTER_BASE_URL", "DEEPSEEK_BASE_URL",
        "CUSTOM_AI_URL", "CUSTOM_AI_KEY",
    }
    for key in provider.PROVIDERS:
        allowed.add(provider.model_env(key))
        if key != provider.AI_STAR:
            allowed.add(f"{key.upper()}_BASE_URL")
    for slot in range(1, agents.MAX_SLOT + 1):
        allowed.add(f"CUSTOM_AI_{slot}_TITLE")
        allowed.add(f"CUSTOM_AI_{slot}_URL")
        allowed.add(f"CUSTOM_AI_{slot}_KEY")
        allowed.add(provider.model_env(f"custom{slot}"))
        allowed.add(provider.model_env(f"custom_{slot}"))

    clean: dict[str, str] = {}
    for key, value in values.items():
        if key not in allowed:
            return Result(False, f"Настройка не доступна для правки: {key}")
        clean[key] = str(value or "").strip()
    if "AI_STAR_BASE_URL" in clean:
        url = clean["AI_STAR_BASE_URL"]
        if url and not (url.startswith("https://") or url.startswith("http://")):
            return Result(False, "Адрес AI Star должен начинаться с https:// или http://")
        if url:
            clean["AI_STAR_BASE_URL"] = url.rstrip("/")
            if not clean["AI_STAR_BASE_URL"].endswith("/v1"):
                clean["AI_STAR_BASE_URL"] += "/v1"
    for key, value in clean.items():
        if key.endswith("_BASE_URL") and value and not (
            value.startswith("https://") or value.startswith("http://")
        ):
            return Result(False, f"Адрес {key} должен начинаться с https:// или http://")
        if key == "AI_PROVIDER" and value and value not in provider.PROVIDERS:
            return Result(False, f"Неизвестный провайдер: {value}")
    token = clean.get("AI_STAR_API_KEY", "")
    if token and not aistar.is_api_key(token):
        return Result(False, "Ключ AI Star должен начинаться с sk-star-")
    code = clean.get("AI_STAR_ACCESS_CODE", "")
    if code and not aistar.valid_code(code):
        return Result(False, "Код доступа AI Star: 16–20 заглавных латинских букв и цифр.")
    if not secrets.write_many(clean):
        return Result(False, "Не удалось записать настройки — проверьте права на .env")
    aistar.invalidate_cache()
    if "AI_PROVIDER" in clean and clean["AI_PROVIDER"]:
        provider.select(clean["AI_PROVIDER"])
    elif token:
        provider.select(provider.AI_STAR)
    return Result(True, "Настройки агентов обновлены", ", ".join(sorted(clean)))


async def pin_model(name: str, target: str = "assistant") -> Result:
    """Закрепить модель Gemini из доступных ключу (как /setmodel)."""
    from . import ai

    name = (name or "").strip()
    role = ai.ANALYSIS if target.startswith("anal") else ai.ASSISTANT
    available = ai.models_report()["available"]
    if available and name not in available:
        return Result(False, f"Модель {name} недоступна вашему ключу")
    if not ai.pin_model(role, name):
        return Result(False, "Не удалось закрепить модель")
    return Result(True, f"Модель {'разбора новостей' if role == ai.ANALYSIS else 'ассистента'}: "
                        f"{name}", role)
