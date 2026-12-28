"""Изолированный async engine; никакого общего состояния с основным ботом."""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from .models import Base

POSTGRES_PREFIXES = ("postgresql+asyncpg://", "postgresql://", "postgres://")


class Database:
    def __init__(self, url: str, echo: bool = False) -> None:
        self.url = url
        kwargs = {"echo": echo, "pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"timeout": 30}
        self.engine: AsyncEngine = create_async_engine(url, **kwargs)
        if url.startswith("sqlite"):
            @event.listens_for(self.engine.sync_engine, "connect")
            def _tune_sqlite(connection, _record) -> None:  # noqa: ANN001
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.close()
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @property
    def is_postgres(self) -> bool:
        return self.url.startswith(POSTGRES_PREFIXES)

    async def create_schema(self) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        await self._add_missing_columns()

    async def _add_missing_columns(self) -> None:
        """Дописывает новые столбцы в существующие таблицы.

        ``create_all`` создаёт только отсутствующие таблицы, но не столбцы.
        Колонка ``delivered`` появилась в 6.0.2 — на старой базе её нет, а
        delivery_worker без неё не различит доставленные ответы. Для SQLite
        используется ``PRAGMA table_info``, для PostgreSQL — ``information_schema``.
        """
        from sqlalchemy import text

        query = (
            text("SELECT column_name FROM information_schema.columns "
                 "WHERE table_name = 'ticket_messages'")
            if self.is_postgres
            else text("PRAGMA table_info(ticket_messages)")
        )
        try:
            async with self.engine.begin() as connection:
                rows = (await connection.execute(query)).fetchall()
                columns = {row[0] if self.is_postgres else row[1] for row in rows}
        except Exception:  # noqa: BLE001 — таблицы ещё нет или нет прав на инспекцию
            return
        if "delivered" not in columns:
            async with self.engine.begin() as connection:
                default = "FALSE" if self.is_postgres else "0"
                await connection.execute(
                    text(f"ALTER TABLE ticket_messages ADD COLUMN delivered BOOLEAN NOT NULL DEFAULT {default}")
                )

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.sessions() as active:
            try:
                yield active
                await active.commit()
            except Exception:
                await active.rollback()
                raise

    async def close(self) -> None:
        await self.engine.dispose()
