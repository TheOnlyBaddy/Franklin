# ============================================================
#  THE ARCHITECT BOT — database/db.py
#  Async SQLite / PostgreSQL connection via SQLAlchemy
# ============================================================

import asyncio
import logging
import os
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv
from sqlalchemy import event, func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from database.models import Base

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "")

log = logging.getLogger("architect")

# Global engine and session factory — initialised in setup()
engine: AsyncEngine | None = None
SessionLocal: async_sessionmaker[AsyncSession] | None = None

_SCHEMA_PATCHES = (
    ("birthdays", "birth_year", "INTEGER NULL"),
    ("setup_posts", "cpu", "VARCHAR(128) NULL"),
    ("setup_posts", "gpu", "VARCHAR(128) NULL"),
    ("setup_posts", "ram", "VARCHAR(128) NULL"),
    ("setup_posts", "storage", "VARCHAR(128) NULL"),
    ("setup_posts", "monitor", "VARCHAR(128) NULL"),
    ("setup_posts", "other_specs", "TEXT NULL"),
)


def is_sqlite_url(url: str) -> bool:
    return url.lower().startswith("sqlite")


def _database_url() -> str:
    db_url = os.getenv("DATABASE_URL", "") or DATABASE_URL
    if not db_url:
        raise RuntimeError("DATABASE_URL is not set in .env")
    return db_url


def _create_engine() -> AsyncEngine:
    db_url = _database_url()
    if is_sqlite_url(db_url):
        return create_async_engine(
            db_url,
            echo=False,
            connect_args={"timeout": 30},
        )
    url = db_url
    if "prepared_statement_cache_size" not in url:
        separator = "&" if "?" in url else "?"
        url += f"{separator}prepared_statement_cache_size=0"

    return create_async_engine(
        url,
        echo=False,          # Set True to log all SQL (useful for debugging)
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,  # Verify connections before use
        connect_args={
            "statement_cache_size": 0,
            "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4().hex}__",
        },
    )


def setup_read_only() -> None:
    """For testing the website: no table creation or changes, and the database itself refuses writes."""
    global engine, SessionLocal

    engine = _create_engine()
    if engine.dialect.name == "sqlite":
        event.listen(engine.sync_engine, "connect", lambda connection, _: connection.execute("PRAGMA query_only=ON"))
    else:
        engine = engine.execution_options(postgresql_readonly=True)  # every transaction is READ ONLY
    SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def database_now(session: AsyncSession) -> datetime:
    """The database's own clock, in UTC without a zone. The clocks of two hosts can disagree."""
    now = await session.scalar(select(func.current_timestamp()))
    return now.astimezone(timezone.utc).replace(tzinfo=None) if now.tzinfo else now


async def problem() -> str:
    """"" when the database answers, otherwise a short reason."""
    async def ask() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    if engine is None:
        return "not connected"
    try:
        await asyncio.wait_for(ask(), 10)
    except Exception as err:
        return f"no answer ({type(err).__name__})"
    return ""


async def setup() -> None:
    """
    Create the async engine, run table creation, and initialise
    the session factory. Called once at bot startup.
    Supports both SQLite (sqlite+aiosqlite:///) and PostgreSQL (postgresql+asyncpg://).
    """
    global engine, SessionLocal

    db_url = _database_url()

    if engine:
        try:
            await engine.dispose()
        except Exception:
            pass
        engine = None

    sqlite = is_sqlite_url(db_url)
    engine = _create_engine()

    async with engine.begin() as conn:
        if sqlite:
            await conn.execute(text("PRAGMA journal_mode=WAL;"))
            await conn.execute(text("PRAGMA busy_timeout=5000;"))

        await conn.run_sync(Base.metadata.create_all)

        if sqlite:
            for table, column, col_type in _SCHEMA_PATCHES:
                res = await conn.execute(text(f"PRAGMA table_info({table});"))
                existing = {row[1] for row in res.fetchall()}
                if column not in existing:
                    await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type};"))
        else:
            for table, column, col_type in _SCHEMA_PATCHES:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {col_type};"))

            # These roles exist only on Supabase; on plain Postgres the REVOKE fails and rolls back the table creation above
            is_supabase = await conn.scalar(
                text("SELECT count(*) = 2 FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
            )
            if is_supabase:
                for table in Base.metadata.tables.keys():
                    await conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;"))

                try:
                    async with conn.begin_nested():
                        await conn.execute(text("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;"))
                        await conn.execute(text("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated;"))
                        await conn.execute(text("REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM anon, authenticated;"))
                except Exception as e:
                    log.debug(f"Notice on revoking public PostgREST privileges: {e}")

    SessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    log.debug("Database connected and tables verified.")


class NotReady(RuntimeError):
    """setup() has not connected yet."""


class _SessionWrapper:
    """Universal async session context manager & awaitable wrapper.
    Supports all call patterns:
      1. async with get_session() as session:
      2. async with await get_session() as session:
      3. session = await get_session()
    """
    def __init__(self) -> None:
        if SessionLocal is None:
            raise NotReady("Database not initialised. Call db.setup() first.")
        self._session: AsyncSession = SessionLocal()

    async def __aenter__(self) -> AsyncSession:
        return await self._session.__aenter__()

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return await self._session.__aexit__(exc_type, exc_val, exc_tb)

    def __await__(self):
        async def _resolve():
            return self._session
        return _resolve().__await__()

    def __getattr__(self, name):
        return getattr(self._session, name)


def get_session() -> _SessionWrapper:
    """Return an async session wrapper (works with both `async with get_session()` and `async with await get_session()`)."""
    return _SessionWrapper()


async def close() -> None:
    """Gracefully dispose the connection pool on bot shutdown."""
    global engine
    if engine:
        await engine.dispose()
        engine = None
        log.debug("Database connection pool closed.")
