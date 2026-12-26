# ============================================================
#  THE ARCHITECT BOT — database/db.py
#  Async PostgreSQL connection via SQLAlchemy
# ============================================================

import logging
import uuid
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from database.models import Base
import os
from dotenv import load_dotenv
load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "")

log = logging.getLogger("architect")

# Global engine and session factory — initialised in setup()
engine: AsyncEngine | None = None
SessionLocal: async_sessionmaker[AsyncSession] | None = None


async def setup() -> None:
    """
    Create the async engine, run table creation, and initialise
    the session factory. Called once at bot startup.
    """
    global engine, SessionLocal

    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set in .env")

    if engine:
        try:
            await engine.dispose()
        except Exception:
            pass
        engine = None

    url = DATABASE_URL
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
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("ALTER TABLE birthdays ADD COLUMN IF NOT EXISTS birth_year INTEGER NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS cpu VARCHAR(128) NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS gpu VARCHAR(128) NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS ram VARCHAR(128) NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS storage VARCHAR(128) NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS monitor VARCHAR(128) NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS other_specs TEXT NULL;"))

        # These roles exist only on Supabase; on plain Postgres the REVOKE fails and rolls back the table creation above
        is_supabase = await conn.scalar(
            text("SELECT count(*) = 2 FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        )
        if is_supabase:
            # Auto-enable Row-Level Security (RLS) for all tables to prevent public access
            for table in Base.metadata.tables.keys():
                await conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;"))

            # Explicitly revoke public PostgREST API access (anon/authenticated roles) on all tables
            try:
                # Savepoint: a failed REVOKE must not abort the outer transaction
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
    """
    Dependency-style session getter.
    Usage:
        async with await get_session() as session:
            result = await session.execute(...)
    """
    if SessionLocal is None:
        raise RuntimeError("Database not initialised. Call db.setup() first.")
    return _SessionWrapper()


async def close() -> None:
    """Cleanly dispose the engine on bot shutdown."""
    global engine
    if engine:
        try:
            await engine.dispose()
        except Exception:
            pass
        finally:
            engine = None
        log.info("  🗄️   Database connection closed.")