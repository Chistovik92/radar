"""Конфигурация только из SUPPORT_* переменных окружения."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass
from urllib.parse import quote_plus

from dotenv import load_dotenv


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int, minimum: int | None = 0) -> int:
    try:
        value = int((os.getenv(name) or str(default)).strip())
        return value if minimum is None else max(minimum, value)
    except ValueError:
        return default


# Модель по умолчанию зафиксирована на рабочем поколении 3.x:
# Google закрыл gemini-2.5-flash для новых ключей (см. docs/STATUS.md:400).
DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
PANEL_DELIVERY_KEY = "radar_support_panel_delivery"
GEMINI_CANDIDATES = (
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
)
POSTGRES_PREFIXES = ("postgresql+asyncpg://", "postgresql://", "postgres://")


@dataclass(frozen=True, slots=True)
class Settings:
    token: str
    admin_id: int
    db_file: str = "data/support.db"
    database_url: str = ""
    group_id: int = 0
    ai_enabled: bool = False
    gemini_api_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    sla_minutes: int = 60
    sla_check_seconds: int = 60
    delivery_check_seconds: int = 5
    stt_api_url: str = ""
    stt_api_key: str = ""
    stt_model: str = "gpt-4o-transcribe"
    export_dir: str = "data/exports"
    db_echo: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            token=(os.getenv("SUPPORT_BOT_TOKEN") or "").strip(),
            admin_id=_int("SUPPORT_ADMIN_ID", 0),
            db_file=(os.getenv("SUPPORT_DB_FILE") or "data/support.db").strip(),
            database_url=(os.getenv("SUPPORT_DATABASE_URL") or "").strip(),
            group_id=_int("SUPPORT_GROUP_ID", 0, minimum=None),
            ai_enabled=_bool("SUPPORT_AI") or _bool("support_ai"),
            gemini_api_key=(os.getenv("GEMINI_API_KEY") or "").strip(),
            gemini_model=(os.getenv("SUPPORT_GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip(),
            sla_minutes=_int("SUPPORT_SLA_MINUTES", 60, 1),
            sla_check_seconds=_int("SUPPORT_SLA_CHECK_SECONDS", 60, 5),
            delivery_check_seconds=_int("SUPPORT_DELIVERY_CHECK_SECONDS", 5, 1),
            stt_api_url=(os.getenv("SUPPORT_STT_API_URL") or "").strip(),
            stt_api_key=(os.getenv("SUPPORT_STT_API_KEY") or "").strip(),
            stt_model=(os.getenv("SUPPORT_STT_MODEL") or "gpt-4o-transcribe").strip(),
            export_dir=(os.getenv("SUPPORT_EXPORT_DIR") or "data/exports").strip(),
            db_echo=_bool("SUPPORT_DB_ECHO"),
        )

    def is_postgres(self) -> bool:
        return self.database_url.startswith(POSTGRES_PREFIXES)

    def sqlalchemy_url(self) -> str:
        if self.database_url:
            url = self.database_url
            for prefix in POSTGRES_PREFIXES:
                if url.startswith(prefix):
                    return "postgresql+asyncpg://" + url[len(prefix):]
            return url
        path = os.path.abspath(self.db_file)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        return f"sqlite+aiosqlite:///{path}"

    def effective_model(self) -> str:
        """Возвращает рабочую модель, не закрытую Google для новых ключей."""
        model = self.gemini_model.strip().removeprefix("models/")
        if model and model != "gemini-2.5-flash":
            return model
        return GEMINI_CANDIDATES[0]

    def validate(self) -> None:
        if not self.token:
            raise ValueError("SUPPORT_BOT_TOKEN не задан")
        if self.token == (os.getenv("BOT_TOKEN") or "").strip():
            raise ValueError("SUPPORT_BOT_TOKEN должен отличаться от BOT_TOKEN")
        if self.admin_id <= 0:
            raise ValueError("SUPPORT_ADMIN_ID должен содержать Telegram ID владельца")
        if self.ai_enabled:
            if not self.gemini_api_key:
                raise ValueError("SUPPORT_AI=1 требует GEMINI_API_KEY")
            try:
                found = importlib.util.find_spec("google.genai")
            except (ImportError, ValueError):
                found = None
            if found is None:
                raise ValueError("SUPPORT_AI=1 требует пакет google-genai (support/requirements-ai.txt)")


def postgres_url(user: str, password: str, host: str, port: int, database: str) -> str:
    """Вспомогательный конструктор для установщика и тестов конфигурации."""
    return f"postgresql+asyncpg://{user}:{quote_plus(password)}@{host}:{port}/{database}"
