"""Run: python -m tests.audit.backend   Every website route in every situation, then the website's data tests again on a throwaway PostgreSQL."""
import asyncio
import inspect
import json
import logging
import os
import re
import sys
import traceback
from collections import Counter
from unittest.mock import patch

from tests import test_web_data as T  # sets DATABASE_URL to a temporary SQLite file first
from tests.test_web_auth import MIRA, PLAIN

import config
from database import db

BAD = ("q=" + "x" * 5000, "q=%00", "q='; DROP TABLE warnings;--", "q=<script>alert(1)</script>", "q=%F0%9F%98%80", "q=%FF%FE", "q=%25_%25", "level=nope", "lines=-1", "lines=99999999999999999999", "error=<b>x</b>")
IDS = ("0", "-1", "abc", "9" * 40, "1.5", "%2e%2e%2f", "%00", "1%20OR%201=1", "<b>")


async def routes(estate):
    app = estate.client.app
    return sorted({(r.method, r.resource.canonical) for r in app.router.routes() if r.method in ("GET", "POST")})


def address(path):
    return path.replace("{id}", str(PLAIN))


async def matrix():
    results = []
    async with T.Estate() as estate:
        async with await db.get_session() as s:
            s.add_all([T.giveaway(1), T.poll(2), T.squad(3), T.news(), T.setup(4), T.suggestion(5)])
            await s.commit()
        everything = await routes(estate)
        leaks = Counter()
        for state in ("signed out", "no staff role", "staff", "Discord disconnected", "database down"):
            estate.client.session.cookie_jar.clear()
            if state != "signed out":
                estate.sign_in_as(PLAIN if state == "no staff role" else MIRA)
            estate.bot.ready = state != "Discord disconnected"
            estate.forget()
            with (patch.object(db, "SessionLocal", None) if state == "database down" else patch.object(db, "SessionLocal", db.SessionLocal)):
                for method, path in everything:
                    if state != "signed out":
                        estate.sign_in_as(PLAIN if state == "no staff role" else MIRA)  # some answers end the session
                    call = estate.client.request(method, address(path), allow_redirects=False)
                    response = await asyncio.wait_for(call, 20)
                    text = (await response.read()).decode("utf-8", "replace")
                    results.append((path if method == "GET" else f"{method} {path}", state, response.status, response.headers.get("Location", "").replace(T.BASE, "")))
                    if re.search(r"Traceback|sqlalchemy|Error\(|\.py\"", text) and not path.startswith("/js"):
                        leaks[(path, state)] += 1
                    if path not in ("/", "/health", "/ping") and "Content-Security-Policy" not in response.headers:
                        leaks[(path, "no security headers", state)] += 1
        estate.bot.ready = True
        estate.sign_in_as(MIRA)
        odd = Counter()
        for method, path in everything:
            for bad in BAD:
                if path == "/staff/logout":
                    continue
                estate.sign_in_as(MIRA)
                response = await estate.client.request(method, address(path) + "?" + bad, allow_redirects=False)
                body = await response.text(errors="replace")
                if response.status >= 500 or "<script>alert" in body or "<b>x" in body:
                    odd[(path, bad[:30], response.status, body[:60])] += 1
        for bad in IDS:
            response = await estate.client.get(f"/api/members/{bad}/case", allow_redirects=False)
            if response.status not in (400, 404):
                odd[("case", bad, response.status)] += 1
        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
            for _, path in everything:
                if (method, path) in everything or method == "HEAD":
                    continue
                response = await estate.client.request(method, address(path), allow_redirects=False)
                if response.status != 405:
                    odd[(method, path, response.status)] += 1
        many = await asyncio.gather(*(estate.client.get("/api/overview") for _ in range(150)))
        print("150 requests at once:", Counter(r.status for r in many))
        table = {}
        for path, state, status, where in results:
            table.setdefault(path, []).append(f"{status}{' ' + where if where else ''}")
        for path, row in table.items():
            if not re.match(r"/(css|js|assets)/", path):
                print(f"{path:32}", " | ".join(row))
        files = [row for path, row in table.items() if re.match(r"/(css|js|assets)/", path)]
        print(len(files), "public files:", Counter(tuple(r) for r in files))
        print("private text in answers:", dict(leaks), "\nodd answers:", dict(odd))


async def on_postgres():
    from tests.audit import estate as E  # noqa: F401  (blocks the internet)
    await E.throwaway_postgres()
    await db.setup()
    assert db.engine.dialect.name == "postgresql"
    for name, test in inspect.getmembers(T, inspect.iscoroutinefunction):
        if name.startswith("test_"):
            try:
                await asyncio.wait_for(test(), 60)
                print("  PostgreSQL:", name, "passed")
            except Exception as e:
                print("  PostgreSQL:", name, "FAILED", type(e).__name__, str(e)[:300], traceback.extract_tb(e.__traceback__)[-1])


async def main():
    logging.disable(logging.CRITICAL)
    await db.setup()
    if "postgres" in sys.argv:
        logging.disable(logging.NOTSET)
        from tests.audit import estate as E  # noqa: F401  (blocks the internet)
    config.GUILD_ID, config.ALL_STAFF, config.Channels.VC_GRAND_LOUNGE = T.GUILD, {T.BOSS_ROLE}, config.Channels.VC_GRAND_LOUNGE
    config.Roles.GENTLEMEN = T.MEMBER_ROLE
    await (on_postgres() if "postgres" in sys.argv else matrix())
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    asyncio.run(main())
