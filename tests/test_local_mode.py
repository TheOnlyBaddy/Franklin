"""Run: python -m tests.test_local_mode

Checks run_local.py and the switched-off sign-in. Discord is always a fake and the database a temporary SQLite file.
"""
import asyncio
import importlib.util
import logging
import os
import socket
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

from tests.test_web_auth import GUILD, LOGS, PROTECTED, SETTINGS, FakeGuild, Site, all_say, auth, goes_to  # sets a temporary DATABASE_URL first

import aiohttp
import discord
from aiohttp import web
from sqlalchemy.exc import OperationalError

import config
import run_local
from database import db, failover
from database.models import BotLeaderLock, HostTelemetry
from tests.test_stop import Host

ROOT = Path(__file__).resolve().parent.parent
TRICKS = {name: "true" for name in ("LOCAL_TESTING", "DASHBOARD_LOCAL_TESTING", "LOCAL_MODE", "SKIP_SIGN_IN", "DASHBOARD_SKIP_SIGN_IN", "DEBUG")}
FOREIGN = ("evil.example", "evil.example:8000", "localhost.evil.example", "127.0.0.1.evil.example", "evil.example@localhost",
           "abc.trycloudflare.com", "192.168.1.5:8000", "0.0.0.0:8000", "localhost:8000:1", "localhost, evil.example", "")
switched_on = patch.object(auth, "LOCAL_TESTING", True)


async def test_off_by_default():
    async with Site({**SETTINGS, **TRICKS, "INSTANCE_NAME": "local"}) as site:
        goes_to(await site.get("/staff"), "/signin")
        assert (await site.get("/signin")).status == 200
        await all_say(site, 401, "signed-out")
        assert (await site.get("/about", headers={"Host": "evil.example"})).status == 200  # the public website, as before

        spec = importlib.util.spec_from_file_location("fresh_auth", auth.__file__)
        fresh = importlib.util.module_from_spec(spec)
        with patch.dict("sys.modules", fresh_auth=fresh):
            spec.loader.exec_module(fresh)
        assert fresh.LOCAL_TESTING is False and fresh.bind_host() == "0.0.0.0"
    changed_in = {path.name for folder in ("bot", "web", ".") for path in (ROOT / folder).glob("**/*.py" if folder != "." else "*.py")
                  if "LOCAL_TESTING = True" in path.read_text(encoding="utf-8")}
    assert changed_in == {"run_local.py"}, changed_in


async def test_on():
    with switched_on:
        async with Site() as site:
            page = await site.get("/staff")
            assert page.status == 200 and "text/html" in page.headers["Content-Type"]
            assert await (await site.get("/api/me")).json() == {"name": "boss", "rank": "Owner"}
            for path in ("/staff/login", "/signin"):
                goes_to(await site.get(path), "/staff")

            site.bot.ready = False  # not connected: still nothing to see
            goes_to(await site.get("/staff"), "/signin?error=standby")
            for path in ("/signin?error=standby", "/signin?error=", "/signin?error"):
                assert (await site.get(path)).status == 200, path  # stays here, so there is no loop
            await all_say(site, 503, "standby")


async def test_on_without_settings():
    with switched_on:
        async with Site({}) as site:
            for path in ("/staff/login", "/signin"):
                answer = await site.client.get(path)  # follows the redirect
                assert answer.status == 200 and answer.url.path == "/staff", (path, answer.url)
            assert site.discord.forms == []


async def test_other_hosts():
    with switched_on:
        async with Site() as site:
            for path in ("/", "/health", "/ping", "/about", "/js/api.js", "/api/public", "/nothing", "/staff", "/staff/login", *PROTECTED):
                for host in FOREIGN:
                    answer = await site.get(path, headers={"Host": host})
                    assert answer.status == 403 and (await answer.json())["error"] == "local-only", (path, host, answer.status)
            for host in ("localhost", "LOCALHOST:8000", "127.0.0.1:8000"):
                assert (await site.get("/staff", headers={"Host": host})).status == 200, host


def refuse(name):
    return MagicMock(side_effect=AssertionError(f"website-only mode called {name}"))


def bound_to():
    """Collects the addresses that a web server is started on."""
    hosts, real = [], web.TCPSite

    def site(runner, host, port, **how):
        hosts.append(host)
        return real(runner, host, port, **how)
    return hosts, patch.object(web, "TCPSite", site)


async def test_website_only():
    await db.setup()
    async with await db.get_session() as session:
        await session.merge(BotLeaderLock(id=1, leader_name="homedroid", priority=1, last_heartbeat=failover.datetime(2026, 1, 1)))
        await session.commit()
    await db.close()

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    seen, entrants = {}, []

    async def connect(client, token, **how):
        """Stands in for discord.Client.start: online at once, then gone when the checks are done."""
        assert isinstance(client, discord.Client) and not isinstance(client, discord.Bot) and client.intents.members
        async with aiohttp.ClientSession() as browser:
            async def get(path):
                async with browser.get(f"http://127.0.0.1:{port}{path}", allow_redirects=False) as answer:
                    return answer.status, await answer.text()
            assert (await get("/staff"))[0] == 302  # not connected yet
            client.ws = NS(open=True, latency=0.05, close=AsyncMock())
            guild = FakeGuild()
            guild.roles = []
            with patch.multiple(client, is_ready=lambda: True, get_guild=lambda _: guild):
                await client.on_ready()
                await client.on_ready()  # a reconnect
                for path in ("/staff", "/about", "/api/me", "/api/public", "/api/overview", "/api/moderation", "/api/members",
                             "/api/community", "/api/franklin"):
                    seen[path] = await get(path)

                async def users():
                    yield guild.get_member(1001)
                message = NS(id=5, guild=guild, reactions=[NS(emoji="🎉", users=users)])
                entrants.extend(user.id for user in await client.get_cog("GiveawayCog").get_entrants(message))
        async with await db.get_session() as session:
            assert (await session.get(BotLeaderLock, 1)).leader_name == "homedroid"
            session.add(HostTelemetry(instance_name="x", display_name="x", status="x", month_key="x", last_heartbeat=failover.datetime.now()))
            try:
                await session.commit()
            except OperationalError as err:
                seen["write"] = str(err)

    never = [patch.object(failover, name, refuse(name)) for name in
             ("wait_for_leadership", "record_host_telemetry", "start_heartbeat_loop", "release_leadership", "begin_gateway_cooldown")]
    never += [patch.object(discord.Bot, name, refuse(name)) for name in ("sync_commands", "register_commands", "add_cog", "start")]
    never += [patch.object(db, "setup", refuse("db.setup")), patch.object(discord.abc.Messageable, "send", refuse("send"))]
    hosts, watch = bound_to()
    with (switched_on, watch, patch.object(run_local, "PORT", port), patch.object(discord.Client, "start", connect),
          patch.object(config, "TOKEN", "fake"), patch.object(run_local.webbrowser, "open") as opened):
        for p in never:
            p.start()
        try:
            await run_local.website_only()
        finally:
            for p in never:
                p.stop()
    assert "readonly" in seen.pop("write")
    assert len(seen) == 9 and all(status == 200 for status, _ in seen.values()), seen
    assert entrants == [1001]
    assert hosts == ["127.0.0.1"] and opened.call_count == 1
    assert db.engine is None  # closed again


def test_postgres_is_read_only():
    with patch.dict(os.environ, {"DATABASE_URL": "postgresql+asyncpg://u:p@localhost:1/x"}):
        db.setup_read_only()  # makes no connection
    assert db.engine.get_execution_options()["postgresql_readonly"] is True
    assert db.SessionLocal.kw["bind"] is db.engine
    db.engine = db.SessionLocal = None


def test_full_bot():
    """run_local.py only prepares this process. Then the real main() listens on this PC only."""
    before = dict(os.environ)
    with (patch.dict(os.environ, {"INSTANCE_NAME": "homedroid", "FAILOVER_ENABLED": "false"}), patch.object(auth, "LOCAL_TESTING", False),
          patch.object(run_local.runpy, "run_path") as run, patch("builtins.input", lambda _: "2"),
          patch("builtins.print") as said):
        run_local.main()
        assert auth.LOCAL_TESTING is True
        assert [os.environ[k] for k in ("INSTANCE_NAME", "FAILOVER_ENABLED", "PORT", "DASHBOARD_BASE_URL")] == ["local", "true", "8000", "http://localhost:8000"]
        assert Path(run.call_args[0][0]) == ROOT / "bot" / "main.py" and run.call_args[1] == {"init_globals": {"WEBSITE_LAST": run_local.open_page}, "run_name": "__main__"}
        text = " ".join(str(call.args[0]) for call in said.call_args_list)
        assert "SIGN-IN IS OFF (local testing)" in text and "WARNING" in text and "LIVE database" in text
    assert dict(os.environ) == before

    async def scenario(host):
        assert (await host.get("/staff")).status == 200
        async with host.session.get(host.url + "/health", headers={"Host": "evil.example"}) as answer:
            assert answer.status == 403
        host.bot.done.set()
    for flag, address in ((True, "127.0.0.1"), (False, "0.0.0.0")):
        hosts, watch = bound_to()

        async def signed_out(host):
            assert (await host.get("/staff")).headers["Location"].endswith("/signin")
            host.bot.done.set()
        with watch, patch.object(auth, "LOCAL_TESTING", flag):
            Host().run(scenario if flag else signed_out)
        assert hosts == [address], hosts


def test_default_is_website_only():
    for typed in ("", "1", "x", "22"):
        with (patch.dict(os.environ), patch.object(auth, "LOCAL_TESTING", False), patch("builtins.input", lambda _: typed), patch("builtins.print"),
              patch.object(run_local, "full_bot", refuse("full_bot")), patch.object(run_local, "website_only", AsyncMock()) as website,
              patch.object(logging, "basicConfig")):
            run_local.main()
            assert website.await_count == 1


if __name__ == "__main__":
    logging.getLogger("architect").addHandler(logging.StreamHandler(LOGS))
    logging.getLogger("architect").setLevel(logging.INFO)
    logging.getLogger("architect").propagate = False
    asyncio.run(db.setup())
    assert db.engine.dialect.name == "sqlite", "tests must never touch the real database"
    asyncio.run(db.close())
    with patch.object(config, "GUILD_ID", GUILD):
        for name, test in list(globals().items()):
            if name.startswith("test_"):
                try:
                    asyncio.run(test()) if asyncio.iscoroutinefunction(test) else test()
                except BaseException:
                    print(LOGS.getvalue()[-3000:])
                    raise
                print("ok ", name)
