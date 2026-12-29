"""Run: python -m tests.audit.scripts   The channel cleaner, the command index and the database copier (SQLite to the throwaway PostgreSQL and back)."""
import asyncio
import os
import sys
import tempfile
import types
from datetime import datetime, timedelta, timezone

from tests.audit import estate as E

import discord
from sqlalchemy import func, select, text

from database import db, migrate_db
from database.models import Base, BotCommandRegistry
from utils import command_indexer, reboot_cleaner


class Error:
    status, reason = 403, "fake"


async def cleaner():
    for name, status, age in (("all fine", None, 0), ("deleting refused, new messages", 403, 0), ("deleting refused, old messages", 403, 30),
                              ("a message Discord never deletes, old", 400, 30)):
        looks, left = [0], [1, 2]

        class Message:
            id, created_at = 1, datetime.now(timezone.utc) - timedelta(days=age)

            async def delete(self):
                if status:
                    response = types.SimpleNamespace(status=status, reason="fake")
                    raise (discord.Forbidden if status == 403 else discord.HTTPException)(response, {"code": 50021, "message": "refused"})
                left.pop()

        class Channel:
            name = "lounge"

            def history(self, limit):
                looks[0] += 1

                async def flatten():
                    if looks[0] > 200:
                        raise asyncio.CancelledError
                    return [Message() for _ in left]
                return types.SimpleNamespace(flatten=flatten)
        try:
            print("cleaner,", name, "->", await reboot_cleaner.safe_purge_channel(Channel()), "deleted,", looks[0], "looks")
        except asyncio.CancelledError:
            print("cleaner,", name, "-> NEVER ENDS (stopped by the test after 200 rounds)")


async def index(world):
    print("command index:", await command_indexer.sync_commands_to_db(world.bot), "stored; again:", await command_indexer.sync_commands_to_db(world.bot))
    async with await db.get_session() as session:
        rows = (await session.execute(select(BotCommandRegistry))).scalars().all()
    everyone = sorted(r.name for r in rows if r.permission_level.startswith("Everyone"))
    print(len(rows), "rows;", len(everyone), "marked Everyone:", ", ".join(everyone))


async def copier():
    source = os.environ["DATABASE_URL"]
    from tests import test_web_data as T  # this import points DATABASE_URL at a file of its own
    rows = T.everything()
    async with await db.get_session() as session:
        session.add_all([r for r in rows if type(r).__name__ != "BotCommandRegistry"])
        await session.commit()
    await E.throwaway_postgres()
    postgres = os.environ["DATABASE_URL"]
    back = "sqlite+aiosqlite:///" + os.path.join(tempfile.mkdtemp(), "back.db").replace("\\", "/")

    async def counts(url):
        engine = migrate_db._make_engine(url)
        async with engine.connect() as connection:
            out = {t.name: ((await connection.execute(select(func.count()).select_from(t))).scalar(), sorted(map(str, (await connection.execute(select(t))).fetchall()))) for t in Base.metadata.sorted_tables}
        await engine.dispose()
        return out
    try:
        await migrate_db.migrate(source, postgres)
        await migrate_db.migrate(postgres, back)
    except Exception as e:
        print("COPIER FAILED", type(e).__name__, str(e)[:400])
        return
    a, b, c = await counts(source), await counts(postgres), await counts(back)
    print("rows", sum(v[0] for v in a.values()), sum(v[0] for v in b.values()), sum(v[0] for v in c.values()))
    print("different after the round trip:", [t for t in a if a[t] != c[t]])
    engine = migrate_db._make_engine(postgres)
    async with engine.begin() as connection:  # can a new row still be added?
        for table in Base.metadata.sorted_tables:
            keys = [k for k in table.primary_key.columns if str(k.type) in ("INTEGER", "BIGINT")]
            if len(keys) == 1 and a[table.name][0]:
                sequence = (await connection.execute(text(f"SELECT pg_get_serial_sequence('{table.name}', '{keys[0].name}')"))).scalar()
                if sequence:
                    top = (await connection.execute(select(func.max(keys[0])))).scalar()
                    following = (await connection.execute(text(f"SELECT nextval('{sequence}')"))).scalar()
                    if following <= top:
                        print("next number already used in", table.name, following, "<=", top)
    await engine.dispose()


async def main():
    world = E.Estate()
    await world.open()
    try:
        for part in (cleaner(), index(world), copier()):
            await asyncio.wait_for(part, 40)
    except Exception as e:
        print("ENDED", type(e).__name__, str(e)[:500])
    sys.stdout.flush()
    os._exit(0)

asyncio.run(main())
