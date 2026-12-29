"""Run: python -m tests.test_stop  (add test names to run only those)

Runs the real main() with a fake bot, a temporary SQLite file and real shutdown signals.
/stop must stop Franklin and leave the website running. Never touches Discord or the real database.
"""
import asyncio
import logging
import os
import signal
import socket
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from tests.test_web_auth import GUILD, LOGS, MIRA, SETTINGS, FakeBot, auth, make_session  # sets a temporary DATABASE_URL first

import aiohttp
import discord
from discord.ext import tasks
from sqlalchemy import delete, text

import config
import main as program
import radio.manager
from cogs import admin, music
from database import db, failover
from database.models import BotLeaderLock, HostTelemetry
from web.backend import data

ROOT = Path(__file__).resolve().parent.parent


class Bot(FakeBot):
    """Stays connected until close(), like ArchitectBot."""

    def __init__(self):
        super().__init__()
        self.web_running = self.stop_requested = False
        self.boot_timestamp, self.voice_clients, self.cogs, self.presence = 1, [], {}, []
        self.guild.channels = self.guild.threads = self.guild.scheduled_events = []
        self.done, self.fail = asyncio.Event(), None
        self.http = NS(close=self._nothing)
        self.user = NS(id=1)

    async def _nothing(self):
        pass

    def check(self, function):
        return function

    async def wait_until_ready(self):
        pass

    async def change_presence(self, **how):
        self.presence.append(how)

    async def start(self, token):
        if self.fail:
            raise self.fail
        await self.done.wait()

    async def close(self):
        self.closed = True
        self.done.set()
        await asyncio.sleep(0.3)  # the connection takes a moment to close
        self.ready, self.ws.open = False, False


class Host:
    """One run of main(). Give run() what should happen while it is up."""

    def __init__(self, port=True):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.with_port, self.ticks = port, 0
        self.url = f"http://127.0.0.1:{self.port}"

    def run(self, scenario, fail=None, make_bot=Bot):
        async def threads(function, *args):
            return None if function.__name__ == "_probe_udp" else function(*args)  # no real network

        def bot():
            self.bot = make_bot()
            self.bot.fail = fail
            return self.bot

        async def whole():
            following = asyncio.create_task(self._follow(scenario))
            try:
                await program.main()
            finally:
                self.ended = True
                if fail or not self.with_port:
                    following.cancel()
                self.result = (await asyncio.gather(following, return_exceptions=True))[0]

        self.ended = False
        self.radio, self.db_closed = Bot(), 0
        self.radio.token = "x"
        close = db.close

        async def closing():
            self.db_closed += 1
            await close()
        environment = {**SETTINGS, "PORT": str(self.port) if self.with_port else "", "INSTANCE_NAME": "local", "FAILOVER_ENABLED": "true",
                       "GEMINI_API_KEY": "", "KEEPALIVE_URL": "", "RENDER_EXTERNAL_URL": ""}
        with (patch.dict(os.environ, environment), patch.object(config, "TOKEN", "fake"), patch.object(config, "GUILD_ID", GUILD),
              patch.object(program, "ArchitectBot", bot), patch.object(program, "setup_logging"),
              patch.object(program, "COGS", []), patch.object(radio.manager, "create_radio_bots", lambda: [self.radio]),
              patch.object(music, "create_franklin_records_bot", lambda: None), patch.object(asyncio, "to_thread", threads),
              patch.object(program, "PORT_WAIT_SECONDS", 0), patch.object(db, "close", closing)):
            asyncio.run(self._empty_database())
            asyncio.run(whole())
        if isinstance(self.result, BaseException) and not isinstance(self.result, asyncio.CancelledError):
            raise self.result

    @staticmethod
    async def _empty_database():
        await db.setup()
        async with await db.get_session() as session:
            for model in (BotLeaderLock, HostTelemetry):
                await session.execute(delete(model))
            await session.commit()
        await db.engine.dispose()
        db.engine = db.SessionLocal = None

    async def _follow(self, scenario):
        async with aiohttp.ClientSession() as self.session:
            try:
                for _ in range(200):
                    if getattr(self, "bot", None) and self.bot.web_running and await lock():
                        break
                    await asyncio.sleep(0.05)
                for _ in range(60):  # the lock is taken a moment before the bots start
                    if "Started heartbeat loop" in LOGS.getvalue()[self.mark:]:
                        break
                    await asyncio.sleep(0.05)
                await asyncio.wait_for(scenario(self), 40)
            except Exception:
                signal.raise_signal(signal.SIGINT)  # a failed check must not leave main() waiting
                raise

    async def get(self, path, staff=False):
        cookies = {auth.SESSION_COOKIE: make_session(MIRA)} if staff else {}
        async with self.session.get(self.url + path, cookies=cookies, allow_redirects=False) as answer:
            return NS(status=answer.status, headers=answer.headers,
                      json=await answer.json() if answer.content_type == "application/json" else None)

    async def stop(self):
        """What /stop does, through the real command."""
        await use_menu(admin.AdminCog.stop, self.bot, "local")
        for _ in range(200):
            if "stays online until" in LOGS.getvalue()[self.mark:]:
                return
            await asyncio.sleep(0.05)
        raise AssertionError("main() did not finish stopping")

    @property
    def mark(self):
        return getattr(self, "_mark", 0)

    async def closed(self):
        for _ in range(200):
            if self.ended:
                break
            await asyncio.sleep(0.05)
        assert self.ended and self.db_closed == 1 and self.bot.closed and self.radio.closed
        try:
            await self.get("/ping")
        except aiohttp.ClientConnectionError:
            return
        raise AssertionError("the website still answers")


async def use_menu(command, bot, choice):
    """Run /stop or /start and pick a host. Returns what Franklin answered."""
    shown, said = {}, []

    async def respond(*args, **how):
        shown.update(how)

    async def nothing(*args, **how):
        pass

    async def send(message, **how):
        said.append(message)
    person = NS(name="mira", id=MIRA)
    with patch.object(admin, "has_stop_role", lambda who: True):
        await command.callback(NS(bot=bot), NS(author=person, respond=respond))
        menu = next(item for item in shown["view"].children if isinstance(item, discord.ui.Select))
        with patch.object(type(menu), "values", [choice]):
            await menu.callback(NS(user=person, response=NS(edit_message=nothing), followup=NS(send=send)))
    return said[0]


async def lock():
    if db.SessionLocal is None:
        return None
    async with await db.get_session() as session:
        return await session.get(BotLeaderLock, 1)


async def lock_age():
    return (data.utc_now() - (await lock()).last_heartbeat).total_seconds()


# ── Tests ─────────────────────────────────────────────────────

def stop_then(send_signal):
    async def scenario(host):
        host._mark = len(LOGS.getvalue())
        ticks = []

        @tasks.loop(seconds=0.05)
        async def cog_loop():
            ticks.append(1)
        cog_loop.start()
        scope = {"asyncio": asyncio, "ticks": ticks}
        source = "async def worker():\n while True:\n  ticks.append(1)\n  await asyncio.sleep(0.05)"
        exec(compile(source, str(ROOT / "bot" / "cogs" / "music.py"), "exec"), scope)
        worker = asyncio.create_task(scope["worker"]())

        assert (await host.get("/api/public")).json["franklin"]["online"] is True  # this answer is now kept
        assert (await host.get("/api/overview", staff=True)).status == 200
        await asyncio.sleep(0.2)
        assert ticks and await lock_age() < 20
        await host.stop()

        # Franklin and everything that acts for him is gone.
        count = len(ticks)
        assert worker.cancelled() and not cog_loop.is_running() and host.radio.closed and host.bot.closed
        assert not [t for t in asyncio.all_tasks() if program._is_bot_task(t) or t.get_coro().__name__ == "start_heartbeat_loop"]

        # The website answers, and does not repeat the "online" it still had.
        public = (await host.get("/api/public")).json
        assert public["franklin"] == {"online": False, "uptime_seconds": None, "records": None}
        assert public["estate"]["members"] is None and public["giveaways"] == []
        assert (await host.get("/about")).status == 200
        for path in ("/api/me", "/api/overview", "/api/franklin", "/api/members/search", "/logs"):
            answer = await host.get(path, staff=True)
            assert answer.status == 503 and answer.json["error"] == "standby", path
        for path in ("/staff", "/staff/login"):
            assert (await host.get(path, staff=True)).headers["Location"].partition("&")[0].endswith("/signin?error=standby")
        for path in ("/", "/health"):
            health = await host.get(path)
            assert health.status == 200 and health.json["bot_ready"] is False and health.json["status"] == "stopped"
        assert (await host.get("/ping")).status == 200

        # The database works, the lock is free and nothing renews it (the heartbeat runs every 5 seconds).
        assert host.db_closed == 0 and await lock_age() >= 60
        await asyncio.sleep(6)
        assert await lock_age() >= 66 and len(ticks) == count
        async with await db.get_session() as session:
            assert (await session.get(HostTelemetry, "local")).status == "OFFLINE"
            assert await session.scalar(text("SELECT 1")) == 1

        # The other host takes over: Franklin is online again, but not here.
        async with await db.get_session() as session:
            taken = await session.get(BotLeaderLock, 1)
            taken.leader_name, taken.last_heartbeat = "homedroid", data.utc_now()
            await session.commit()
        with patch.object(data, "PUBLIC_SECONDS", 0):
            public = (await host.get("/api/public")).json
        assert public["franklin"]["online"] is True and public["estate"]["members"] is None
        assert (await host.get("/api/overview", staff=True)).status == 503

        assert not host.ended
        signal.raise_signal(send_signal)
        await host.closed()
    return scenario


def test_stop_then_ctrl_c():
    Host().run(stop_then(signal.SIGINT))


def test_stop_then_sigterm():
    before = signal.getsignal(signal.SIGTERM)
    Host().run(stop_then(signal.SIGTERM))
    assert signal.getsignal(signal.SIGTERM) == before


def test_ctrl_c_while_stopping():
    async def scenario(host):
        stopping = asyncio.create_task(use_menu(admin.AdminCog.stop, host.bot, "local"))
        await host.bot.done.wait()
        await asyncio.sleep(0.1)
        signal.raise_signal(signal.SIGINT)
        for _ in range(200):
            if host.ended:
                break
            await asyncio.sleep(0.05)
        assert host.ended and host.db_closed == 1
        await asyncio.gather(stopping, return_exceptions=True)
    Host().run(scenario)


def test_ctrl_c_while_running():
    async def scenario(host):
        signal.raise_signal(signal.SIGINT)
        await host.closed()
        assert host.bot.presence and host.radio.presence  # shown as offline first, as before
    Host().run(scenario)


def test_close_without_the_flag():
    """A lost lock closes the bot this way. The whole process still ends, and the lock is left alone."""
    async def scenario(host):
        await host.bot.close()
        await host.closed()
    host = Host()
    host.run(scenario)

    async def check():
        await db.setup()
        assert await lock_age() < 30
        await db.close()
    asyncio.run(check())


def test_bad_token():
    host = Host()
    try:
        host.run(lambda host: asyncio.sleep(0), fail=discord.LoginFailure("no"))
    except SystemExit as ended:
        assert ended.code == 1 and host.db_closed == 1 and host.radio.closed
    else:
        raise AssertionError("a bad token must end the process")


def test_stop_without_a_website():
    async def nothing(host):
        pass
    host = Host(port=False)

    real = Bot.start

    async def start(self, token):
        self.stop_requested = True
        asyncio.create_task(self.close())
        await real(self, token)
    with patch.object(Bot, "start", start):
        host.run(nothing)
    assert host.ended and host.db_closed == 1


def test_second_copy():
    """The port is taken, for example by a copy that was stopped with /stop."""
    host = Host()
    mark = len(LOGS.getvalue())
    with socket.socket() as other:
        other.bind(("0.0.0.0", host.port))
        other.listen()
        with patch.object(failover, "wait_for_leadership", side_effect=AssertionError("it must end before it takes the lock")):
            try:
                host.run(lambda host: asyncio.sleep(0), fail=RuntimeError("must not connect"))
            except SystemExit as ended:
                assert ended.code == 1
            else:
                raise AssertionError("a second copy must not start")
    assert f"Port {host.port} is already in use" in LOGS.getvalue()[mark:]


def test_menus():
    async def check():
        bot = Bot()
        with patch.dict(os.environ, {"INSTANCE_NAME": "local"}), patch("subprocess.Popen", side_effect=AssertionError("no second copy")):
            assert "already running on this host" in await use_menu(admin.AdminCog.start, bot, "local")
            assert "Redeploy" in await use_menu(admin.AdminCog.start, bot, "homedroid")
            assert "not **`homedroid`**" in await use_menu(admin.AdminCog.stop, bot, "homedroid") and not bot.closed and not bot.stop_requested
            assert "website" not in await use_menu(admin.AdminCog.stop, bot, "local") and bot.closed and bot.stop_requested
            bot = Bot()
            bot.web_running = True
            assert "The website stays online." in await use_menu(admin.AdminCog.stop, bot, "local")
        with patch.dict(os.environ, {"INSTANCE_NAME": "homedroid"}):
            answer = await use_menu(admin.AdminCog.start, bot, "local")
            assert "Ctrl+C" in answer and "python main.py" in answer
    asyncio.run(check())


if __name__ == "__main__":
    logging.getLogger("architect").addHandler(logging.StreamHandler(LOGS))
    logging.getLogger("architect").setLevel(logging.INFO)
    logging.getLogger("architect").propagate = False
    asyncio.run(db.setup())
    assert db.engine.dialect.name == "sqlite", "tests must never touch the real database"
    asyncio.run(db.close())
    for name, test in list(globals().items()):
        if name.startswith("test_") and name in (sys.argv[1:] or [name]):
            try:
                test()
            except BaseException:
                print(LOGS.getvalue()[-3000:])
                raise
            print("ok ", name)
