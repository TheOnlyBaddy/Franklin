# ============================================================
#  THE ARCHITECT BOT — database/db.py
#  Async SQLite / PostgreSQL connection via SQLAlchemy
# ============================================================

import logging
import os
import uuid

from dotenv import load_dotenv
from sqlalchemy import text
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


async def setup() -> None:
    """
    Create the async engine, run table creation, and initialise
    the session factory. Called once at bot startup.
    Supports both SQLite (sqlite+aiosqlite:///) and PostgreSQL (postgresql+asyncpg://).
    """
    global engine, SessionLocal

    db_url = os.getenv("DATABASE_URL", "") or DATABASE_URL
    if not db_url:
        raise RuntimeError("DATABASE_URL is not set in .env")

    if engine:
        try:
            await engine.dispose()
        except Exception:
            pass
        engine = None

    sqlite = is_sqlite_url(db_url)

    if sqlite:
        engine = create_async_engine(
            db_url,
            echo=False,
            connect_args={"timeout": 30},
        )
    else:
        url = db_url
        if "prepared_statement_cache_size" not in url:
            separator = "&" if "?" in url else "?"
            url += f"{separator}prepared_statement_cache_size=0"

        engine = create_async_engine(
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


class _SessionWrapper:
    """Universal async session context manager & awaitable wrapper.
    Supports all call patterns:
      1. async with get_session() as session:
      2. async with await get_session() as session:
      3. session = await get_session()
    """
    def __init__(self) -> None:
        if SessionLocal is None:
            raise RuntimeError("Database not initialised. Call db.setup() first.")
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
