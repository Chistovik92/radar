#!/usr/bin/env python3
"""Импортирует весь проект с заглушками aiogram/aiohttp/google-genai/aiofiles.

Ловит опечатки в именах, неверные импорты и ошибки времени импорта без
установки зависимостей и без сети.

    python3 tools/stubcheck.py
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("BOT_TOKEN", "123456:stub")
os.environ.setdefault("SUPERADMIN_ID", "1")
os.environ.setdefault("GEMINI_API_KEY", "")
os.environ.setdefault("DB_PASSWORD", "stub")

class Any:
    """Универсальная заглушка: любой атрибут, вызов, оператор и контекст."""

    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, item):
        return Any()

    def __call__(self, *args, **kwargs):
        return Any()

    def __or__(self, other):
        return Any()

    def __and__(self, other):
        return Any()

    def __eq__(self, other):
        return Any()

    def __hash__(self):
        return 0

    async def __aenter__(self):
        return Any()

    async def __aexit__(self, *args):
        return False

    def __enter__(self):
        return Any()

    def __exit__(self, *args):
        return False


def module(name: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    mod.__getattr__ = lambda item: Any()  # type: ignore[attr-defined]
    sys.modules[name] = mod
    return mod


class Router:
    def __init__(self, *args, **kwargs):
        self.name = kwargs.get("name", "")

    def __getattr__(self, item):
        return Any()

    def message(self, *args, **kwargs):
        return lambda func: func

    def callback_query(self, *args, **kwargs):
        return lambda func: func


class Dispatcher(Router):
    def include_router(self, router):
        return router


class _Button:
    """Подобие InlineKeyboardButton: хранит текст и данные обратного вызова."""

    def __init__(self, text: str = "", callback_data: str | None = None,
                 url: str | None = None, **extra: Any) -> None:
        self.text = text
        self.callback_data = callback_data
        self.url = url
        for key, value in extra.items():
            setattr(self, key, value)


class _Markup:
    """Подобие InlineKeyboardMarkup."""

    def __init__(self, inline_keyboard=None, keyboard=None, **extra: Any) -> None:
        self.inline_keyboard = inline_keyboard or []
        self.keyboard = keyboard or []
        for key, value in extra.items():
            setattr(self, key, value)


_INSTALLED = False


def install() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    module("dotenv", load_dotenv=lambda *a, **k: None)

    # SQLAlchemy: заглушки достаточно, чтобы модели импортировались.
    module(
        "sqlalchemy", BigInteger=Any, Boolean=Any, DateTime=Any, Float=Any,
        ForeignKey=Any, Index=Any, Integer=Any, String=Any, Text=Any,
        UniqueConstraint=Any, delete=Any(), func=Any(), select=Any(), text=Any(),
        pool=Any(),
    )
    module("sqlalchemy.dialects", postgresql=Any())
    module("sqlalchemy.dialects.postgresql", JSONB=Any, insert=Any())
    module(
        "sqlalchemy.orm",
        DeclarativeBase=object, Mapped=Any, mapped_column=Any(), relationship=Any(),
    )
    module(
        "sqlalchemy.ext.asyncio",
        AsyncEngine=Any, AsyncSession=Any, async_sessionmaker=Any,
        create_async_engine=Any(), async_engine_from_config=Any(),
    )
    module("aiofiles", open=Any())

    # BeautifulSoup нужен для чтения веб-превью Telegram и RSS. Заглушка
    # добавлена в 4.6.3: без неё тесты, импортирующие radar.sources,
    # проходили только там, где bs4 стоял в системе, — на машине разработчика
    # зелено, в CI восемнадцать ошибок.
    module("bs4", BeautifulSoup=Any)

    module("aiohttp", ClientSession=Any, ClientTimeout=Any)

    genai = module("google.genai", Client=Any, types=Any())
    module("google", genai=genai)
    module("google.genai.types")

    class _WidgetMethod:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    aiogram = module(
        "aiogram", Bot=Any, Dispatcher=Dispatcher, Router=Router, F=Any(),
        BaseMiddleware=object, methods=None,
    )
    module("aiogram.client.default", DefaultBotProperties=Any)
    module("aiogram.client.session.aiohttp", AiohttpSession=Any)
    module("aiogram.client.telegram", TelegramAPIServer=Any())
    module("aiogram.enums", ParseMode=Any())
    module(
        "aiogram.exceptions",
        TelegramBadRequest=type("TelegramBadRequest", (Exception,), {}),
        TelegramForbiddenError=type("TelegramForbiddenError", (Exception,), {}),
        TelegramNetworkError=type("TelegramNetworkError", (Exception,), {}),
        TelegramRetryAfter=type("TelegramRetryAfter", (Exception,), {}),
        TelegramServerError=type("TelegramServerError", (Exception,), {}),
    )
    sys.modules["aiogram.exceptions"].TelegramAPIError = type(
        "TelegramAPIError", (Exception,), {}
    )
    methods = module(
        "aiogram.methods",
        SendWidget=_WidgetMethod,
        EditMessageWidgetData=type("EditMessageWidgetData", (_WidgetMethod,), {}),
    )
    aiogram.methods = methods
    module("aiogram.filters", Command=Any, CommandStart=Any, StateFilter=Any)
    module("aiogram.fsm.context", FSMContext=Any)
    module("aiogram.fsm.state", State=Any, StatesGroup=object)
    module("aiogram.fsm.storage.memory", MemoryStorage=Any)
    module(
        "aiogram.types",
        # Клавиатуры — настоящие структуры данных: тесты проверяют состав
        # кнопок, а на заглушке этого не сделать.
        CallbackQuery=Any,
        InlineKeyboardButton=_Button, InlineKeyboardMarkup=_Markup,
        FSInputFile=Any,
        KeyboardButton=Any, ReplyKeyboardMarkup=Any, BufferedInputFile=Any,
        KeyboardButtonRequestUsers=Any, ReplyKeyboardRemove=Any,
        LinkPreviewOptions=Any, LabeledPrice=Any, PreCheckoutQuery=Any,
        Message=Any, TelegramObject=Any, ErrorEvent=Any,
    )
    aiogram.types = sys.modules["aiogram.types"]


def smoke_checks() -> list[str]:
    """Проверки, которые ловят ошибки уровня рантайма, а не импорта.

    Импорт модуля не выполняет тела функций, поэтому опечатки в обращениях
    вида `module.attribute` всплывают только в продакшене. Здесь перечислены
    точки, где такая ошибка уже случалась.
    """
    import importlib
    import types

    problems: list[str] = []

    # 1. `from pkg import submodule` обязан давать модуль, а не функцию.
    for package, submodule in (
        ("radar.db", "engine"),
        ("radar.db", "repo"),
        ("radar.db", "importer"),
        ("radar.db", "transfer"),
        ("radar.db", "models"),
        ("radar.platforms", "base"),
    ):
        parent = importlib.import_module(package)
        value = getattr(parent, submodule, None)
        if not isinstance(value, types.ModuleType):
            problems.append(
                f"{package}.{submodule} — это {type(value).__name__}, а не модуль: "
                f"имя затенено в {package}/__init__.py"
            )

    # 2. Имена, к которым обращается main.py при запуске.
    main_module = importlib.import_module("main")
    for holder, attribute in (
        ("db_engine", "wait_ready"),
        ("db_engine", "AuthenticationError"),
        ("db_engine", "ensure_schema"),
        ("db_engine", "missing_columns"),
        ("db_engine", "add_missing_columns"),
        ("db_engine", "repair_schema"),
        ("db_engine", "check_schema_compatible"),
        ("db_engine", "dispose"),
        ("importer", "is_empty"),
        ("importer", "run"),
        ("repo", "load_features"),
        ("repo", "purge_old_events"),
        ("features", "apply"),
        ("features", "FLAGS"),
        ("storage", "load"),
        ("storage", "meta_get"),
        ("storage", "meta_set"),
        ("monitor", "run"),
    ):
        target = getattr(main_module, holder, None)
        if target is None:
            problems.append(f"main.py: имя «{holder}» не импортировано")
        elif not hasattr(target, attribute):
            problems.append(f"main.py: у «{holder}» нет атрибута «{attribute}»")

    return problems


def discover() -> list[str]:
    """Все модули проекта, найденные на диске.

    Раньше список был записан руками, и это тихо не работало: в нём
    не оказалось ни `radar.updater`, ни `radar.wipe`, ни `radar.cli` —
    то есть проверка импорта их не касалась вовсе. Проверка, которая
    заведена против «локально зелено, на сервере не поднимается»,
    не должна зависеть от того, вспомнил ли автор дописать строку.
    """
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent
    found: list[str] = []
    for package in ("radar", "multitool"):
        base = root / package
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            relative = path.relative_to(root).with_suffix("")
            parts = list(relative.parts)
            if parts[-1] == "__init__":
                parts.pop()
            if not parts:
                continue
            found.append(".".join(parts))
    return found


def main() -> int:
    install()
    modules = [
        "radar", "radar.config", "radar.textutils", "radar.roles", "radar.matching",
        "radar.identity", "radar.netcache", "radar.features", "radar.logs", "radar.presets", "radar.sourcecheck", "radar.sos", "radar.media", "radar.transcode", "radar.images", "radar.secrets", "radar.aibench", "radar.proxy", "radar.provider", "radar.digest", "radar.quiet", "radar.backup", "radar.dbcare", "radar.profiling", "radar.astro", "radar.restartnotice", "radar.shortener", "radar.partners", "radar.promo", "radar.i18n", "radar.mediaquota", "radar.subscription",
        "radar.weather_image", "radar.web.auth", "radar.web.audit", "radar.storage", "radar.exporting", "radar.ratelimit", "radar.ai", "radar.geocode", "radar.weather", "radar.sources",
        "radar.tg", "radar.keyboards", "radar.states", "radar.middlewares",
        "radar.monitor", "radar.handlers", "radar.handlers.common",
        "radar.handlers.locations", "radar.handlers.settings",
        "radar.handlers.sources", "radar.handlers.users", "radar.handlers.features", "radar.handlers.logs", "radar.handlers.sos", "radar.handlers.media", "radar.handlers.settings_admin", "radar.handlers.network", "radar.handlers.digest", "radar.handlers.perf", "radar.handlers.shortlink", "radar.handlers.partners", "radar.handlers.history", "radar.handlers.language", "radar.handlers.assistant",         "radar.handlers.linkcheck", "radar.handlers.subscription", "radar.filedrop", "radar.redeem", "radar.sourceedit", "radar.agents", "radar.timezones", "radar.cookies", "radar.music", "radar.handlers.music",
        "radar.platforms", "radar.platforms.base", "radar.platforms.max",
        "radar.platforms.discord", "radar.platforms.discordbot",
        "radar.platforms.vk", "radar.platforms.vkbot", "radar.platforms.textbot", "radar.links", "radar.mirror",
        "radar.handlers.linking",
        "radar.dockerapi", "radar.rustdesk", "radar.handlers.rustdesk",
        "radar.vpnpanels", "radar.vpn", "radar.payments", "radar.vpnsales",
        "radar.handlers.vpn", "radar.uploads", "radar.handlers.documents",
        "radar.appapi", "radar.web.appapi", "radar.web.adminpages",
        "radar.vpnslots", "radar.sourceprune", "radar.settingsets",
        "radar.web.settingspages",
        "multitool", "multitool.linkcheck", "multitool.linkcheck.analyze",
        "multitool.linkcheck.netcheck", "multitool.linkcheck.report",
        "main",
    ]
    # Список выше оставлен ради порядка: в нём модули идут снизу вверх
    # по зависимостям, и при поломке первым падает виновник, а не то,
    # что его импортирует. Найденное на диске дописывается следом.
    for name in discover():
        if name not in modules:
            modules.append(name)

    failures = 0
    for name in modules:
        try:
            __import__(name)
            print(f"  ok   {name}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\nИмпортировано модулей: {len(modules) - failures}/{len(modules)}")

    if failures:
        return 1

    # Совместимость с целевой версией Python: py_compile её не проверяет
    import subprocess

    checker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lint_pyversion.py")
    if os.path.exists(checker):
        result = subprocess.run(
            [sys.executable, checker], capture_output=True, text=True
        )
        if result.returncode != 0:
            print(result.stdout.strip())
            return 1

    issues = smoke_checks()
    for issue in issues:
        print(f"  ✗ {issue}")
    if issues:
        print(f"Проблем на уровне рантайма: {len(issues)}")
        return 1
    print("Рантайм-проверки пройдены.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
