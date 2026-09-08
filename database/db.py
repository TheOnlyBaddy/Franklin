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
        # Self-healing migrations
        await conn.execute(text("ALTER TABLE birthdays ADD COLUMN IF NOT EXISTS birth_year INTEGER NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS aesthetics_sum INTEGER DEFAULT 0 NOT NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS aesthetics_count INTEGER DEFAULT 0 NOT NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS cable_sum INTEGER DEFAULT 0 NOT NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS cable_count INTEGER DEFAULT 0 NOT NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS potato_sum INTEGER DEFAULT 0 NOT NULL;"))
        await conn.execute(text("ALTER TABLE setup_posts ADD COLUMN IF NOT EXISTS potato_count INTEGER DEFAULT 0 NOT NULL;"))
        await conn.execute(text("ALTER TABLE setup_votes ADD COLUMN IF NOT EXISTS vote_type VARCHAR(32);"))
        await conn.execute(text("ALTER TABLE setup_votes ADD COLUMN IF NOT EXISTS score INTEGER;"))
        await conn.execute(text("ALTER TABLE setup_wishlist_items ADD COLUMN IF NOT EXISTS product_description TEXT NULL;"))

        # Auto-enable Row-Level Security (RLS) for all tables to prevent public access
        for table in Base.metadata.tables.keys():
            await conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;"))

        # Explicitly revoke public PostgREST API access (anon/authenticated roles) on all tables
        try:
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


async def get_session() -> AsyncSession:
    """
    Dependency-style session getter.
    Usage:
        async with await get_session() as session:
            result = await session.execute(...)
    """
    if SessionLocal is None:
        raise RuntimeError("Database not initialised. Call db.setup() first.")
    return SessionLocal()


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