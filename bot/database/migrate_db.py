# ============================================================
#  THE ARCHITECT BOT — database/migrate_db.py
#  Two-way SQLAlchemy data migrator:
#    Supabase/PostgreSQL -> SQLite   (for HomeDroid now)
#    SQLite -> PostgreSQL            (for a full VPS later)
#
#  Usage:
#    PYTHONPATH=bot python -m database.migrate_db \
#      --from "postgresql+asyncpg://..." \
#      --to   "sqlite+aiosqlite:///architect_bot.db"
# ============================================================

import argparse
import asyncio
import uuid

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine

from database.models import Base
from utils import errors


def _make_engine(url: str):
    if url.lower().startswith("sqlite"):
        return create_async_engine(url, echo=False, connect_args={"timeout": 30})
    if "prepared_statement_cache_size" not in url:
        sep = "&" if "?" in url else "?"
        url += f"{sep}prepared_statement_cache_size=0"
    return create_async_engine(
        url,
        echo=False,
        pool_pre_ping=True,
        connect_args={
            "statement_cache_size": 0,
            "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4().hex}__",
        },
    )


async def migrate(src_url: str, dst_url: str, replace: bool = False) -> None:
    """Copy every table. A destination that already holds rows is only emptied with replace=True."""
    src_engine = _make_engine(src_url)
    dst_engine = _make_engine(dst_url)
    dst_is_sqlite = dst_url.lower().startswith("sqlite")

    try:
        # Ensure all target tables exist
        async with dst_engine.begin() as dst_conn:
            if dst_is_sqlite:
                await dst_conn.execute(text("PRAGMA foreign_keys=OFF;"))
            await dst_conn.run_sync(Base.metadata.create_all)
            used = [t.name for t in Base.metadata.sorted_tables if (await dst_conn.execute(select(t).limit(1))).first()]
        if used and not replace:
            raise SystemExit(f"Nothing was copied: the destination already holds data ({', '.join(used)}). Add --replace to empty those tables first.")

        total_rows, unread = 0, []
        for table in Base.metadata.sorted_tables:
            async with src_engine.connect() as src_conn:
                try:
                    res = await src_conn.execute(select(table))
                    rows = [dict(r._mapping) for r in res.fetchall()]
                except Exception as e:
                    print(f"  [SKIP] {errors.classify(e).id} {table.name}: {e}")
                    unread.append(table.name)
                    continue

            async with dst_engine.begin() as dst_conn:
                if dst_is_sqlite:
                    await dst_conn.execute(text("PRAGMA foreign_keys=OFF;"))
                await dst_conn.execute(table.delete())
                if rows:
                    await dst_conn.execute(table.insert(), rows)
                if not dst_is_sqlite:
                    # Sync Postgres serial/identity sequences after explicit ID inserts
                    for col in table.primary_key.columns:
                        if str(col.type) in ("INTEGER", "BIGINT") and col.autoincrement:
                            seq_sql = text(
                                f"SELECT setval(pg_get_serial_sequence('{table.name}', '{col.name}'), "
                                f"COALESCE((SELECT MAX({col.name}) FROM {table.name}), 1), true)"
                            )
                            try:
                                await dst_conn.execute(seq_sql)
                            except Exception:
                                pass

            total_rows += len(rows)
            print(f"  [OK]   {table.name}: {len(rows)} row(s)")

        if unread:
            raise SystemExit(f"\nNOT complete: copied {total_rows} rows, but these tables could not be read and were left as they were: {', '.join(unread)}")
        print(f"\nMigration complete! Copied {total_rows} total rows across {len(Base.metadata.sorted_tables)} tables.")
    finally:
        await src_engine.dispose()
        await dst_engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Migrate all Architect Bot tables between PostgreSQL and SQLite.")
    parser.add_argument("--from", dest="src", required=True, help="Source DATABASE_URL")
    parser.add_argument("--to", dest="dst", required=True, help="Destination DATABASE_URL")
    parser.add_argument("--replace", action="store_true", help="Empty the destination's tables first, if they hold data")
    args = parser.parse_args()
    asyncio.run(migrate(args.src, args.dst, args.replace))


if __name__ == "__main__":
    main()
