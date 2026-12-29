"""Run: python -m tests.test_full_start  (add test names to run only those)

The order of full bot mode in run_local.py: the bot, then the backend, then the frontend, then the browser.
Runs the real main() with a fake Discord connection and a temporary SQLite file.
"""
import asyncio
import io
import logging
import signal
import socket
import sys
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from tests.test_stop import GUILD, Bot, Host, lock  # sets a temporary DATABASE_URL first

import aiohttp
import discord

import config
import main as program
from database import db
from database.models import BotLeaderLock
from utils import console
from web.backend import auth, data

BLOCKS = ["ESTATE BACKEND", "BACKEND READY", "ESTATE FRONTEND", "FRONTEND READY"]


class Quick(Host):
    """Runs the scenario at once. Here a website without a bot or a database is a normal case."""

    async def _follow(self, scenario):
        async with aiohttp.ClientSession() as self.session:
            try:
                await asyncio.wait_for(scenario(self), 40)
            except Exception:
                signal.raise_signal(signal.SIGINT)  # a failed check must not leave main() waiting
                raise


class RealBot(program.ArchitectBot):
    """The real class, with only the connection to Discord left out."""

    def __init__(self):
        super().__init__()
        self.done, self.port_was_held, self.presence = asyncio.Event(), None, []
        self._loaded_cogs = []

    async def start(self, token):
        with socket.socket() as second:  # no page yet, but no second copy can take the port either
            try:
                second.bind(("127.0.0.1", RealBot.port))
                self.port_was_held = False
            except OSError:
                self.port_was_held = True
        self.web_was_running = self.web_running
        with patch.object(self, "sync_commands", AsyncMock()):
            await self.on_ready()
            await self.done.wait()

    async def wait_until_ready(self):
        await self.done.wait()

    async def change_presence(self, **how):
        pass

    async def close(self):
        self.done.set()
        self._closed = True


class Start:
    """One run of main() as run_local.py starts it. Keeps the log, the box changes and when the browser opened."""

    def __init__(self, host=None, website_last=True):
        self.host, self.text, self.changes = host or Quick(), io.StringIO(), []
        self.website_last = website_last

    def lines(self):
        return [line.strip() for line in self.text.getvalue().splitlines()]

    def at(self, words):
        found = [n for n, line in enumerate(self.lines()) if words in line]
        assert found, f"no {words!r} in:\n{self.text.getvalue()}"
        return found[0]

    def in_order(self, *words):
        places = [self.at(w) for w in words]
        assert places == sorted(places), f"{list(zip(words, places))}\n{self.text.getvalue()}"

    async def until(self, words, seconds=20):
        for _ in range(int(seconds / 0.05)):
            if words in self.text.getvalue():
                return
            await asyncio.sleep(0.05)
        raise AssertionError(f"no {words!r} in:\n{self.text.getvalue()}")

    def run(self, scenario, **how):
        handler = logging.StreamHandler(self.text)
        handler.setFormatter(program.EstateFormatter())
        log = logging.getLogger("architect")
        log.addHandler(handler)
        opened = lambda: log.info("BROWSER OPENED")  # noqa: E731
        RealBot.port = self.host.port
        try:
            with (patch.object(program, "WEBSITE_LAST", opened if self.website_last else None), patch.object(auth, "LOCAL_TESTING", True),
                  patch.object(console, "status", lambda part, state: self.changes.append((part, state)))):
                self.host.run(scenario, **how)
        finally:
            log.removeHandler(handler)
            console.forget()

    def became(self, state):
        return [part for part, now in self.changes if now == state]


def test_ready():
    start = Start()

    async def scenario(host):
        await start.until("BROWSER OPENED")
        start.in_order("waking up", "[✔] Database", "Loading cogs", "[✔] Discord", "BOT READY", *BLOCKS, "BROWSER OPENED")
        assert start.became("ready") == ["Bot", "Back", "Front"], start.changes
        assert host.bot.port_was_held and not host.bot.web_was_running
        assert (await host.get("/about")).status == 200
        host.bot.done.set()
    start.run(scenario, make_bot=RealBot)
    assert not start.host.bot.web_running and "could not start" not in start.text.getvalue()


class OtherHostRuns(Quick):
    @staticmethod
    async def _empty_database():
        await db.setup()
        async with await db.get_session() as session:
            await session.merge(BotLeaderLock(id=1, leader_name="homedroid", priority=1, last_heartbeat=data.utc_now() + timedelta(seconds=60)))
            await session.commit()
        await db.engine.dispose()
        db.engine = db.SessionLocal = None


def test_standby():
    start = Start(OtherHostRuns())

    async def scenario(host):
        await start.until("BROWSER OPENED")
        start.in_order("Loading cogs", "Bot on standby", *BLOCKS, "BROWSER OPENED")
        assert "BOT READY" not in start.text.getvalue() and host.bot.port_was_held is None  # it never connected
        assert start.changes[0] == ("Bot", "standby") and start.became("ready") == ["Back", "Front"], start.changes
        assert (await host.get("/staff")).headers["Location"].partition("&")[0].endswith("/signin?error=standby")

        # The tablet goes away: the bot takes over, and the website is not started again.
        async with await db.get_session() as session:
            (await session.get(BotLeaderLock, 1)).last_heartbeat = data.utc_now() - timedelta(seconds=60)
            await session.commit()
        await start.until("BOT READY")
        await asyncio.sleep(0.2)
        assert (await lock()).leader_name == "local" and start.became("ready") == ["Back", "Front", "Bot"]
        assert start.text.getvalue().count("BACKEND READY") == start.text.getvalue().count("BROWSER OPENED") == 1
        host.bot.done.set()
    start.run(scenario, make_bot=RealBot)


def serves_until_ctrl_c(start, reason, blocks=BLOCKS):
    async def scenario(host):
        await start.until("BROWSER OPENED", 30)
        start.in_order("Bot could not start", reason, *blocks, "BROWSER OPENED")
        assert start.became("ready")[-2:] == ["Back", "Front"] or blocks is not BLOCKS, start.changes
        assert start.changes.index(("Bot", "down")) < start.changes.index(("Front", "ready"))
        assert "BOT READY" not in start.text.getvalue()
        assert (await host.get("/about")).status == 200
        await asyncio.sleep(0.3)
        assert (await host.get("/ping")).status == 200 and not host.ended  # it stays
        signal.raise_signal(signal.SIGINT)
    return scenario


def ends_with_ctrl_c(run):
    try:
        run()
    except KeyboardInterrupt:
        return
    raise AssertionError("Ctrl+C must end it")


def test_failed_login():
    start = Start()
    ends_with_ctrl_c(lambda: start.run(serves_until_ctrl_c(start, "LoginFailure: no such token"), fail=discord.LoginFailure("no such token")))


def test_failed_connection():
    """He keeps trying, so the website does not wait for that."""
    start = Start()

    async def scenario(host):
        await start.until("BROWSER OPENED")
        start.in_order("Bot could not start", "OSError: no network", *BLOCKS, "BROWSER OPENED")
        assert not host.bot.closed and (await host.get("/about")).status == 200
        signal.raise_signal(signal.SIGINT)
    start.run(scenario, fail=OSError("no network"))


def test_failed_database():
    start, broken = Start(), patch.object(db, "setup", AsyncMock(side_effect=OSError("no database")))

    def make_bot():
        broken.start()
        return Bot()
    try:
        ends_with_ctrl_c(lambda: start.run(serves_until_ctrl_c(start, "OSError: no database"), make_bot=make_bot))
    finally:
        broken.stop()


def test_failed_settings():
    start = Start()

    def make_bot():
        config.TOKEN = ""  # Host puts it back
        return Bot()
    ends_with_ctrl_c(lambda: start.run(serves_until_ctrl_c(start, "is not set in .env"), make_bot=make_bot))


def test_never_ready():
    start = Start()

    async def scenario(host):
        await start.until("BROWSER OPENED")
        start.in_order("Bot could not start", "not ready after 0.3 seconds", *BLOCKS)
        host.bot.done.set()
    with patch.object(program, "BOT_READY_LIMIT", 0.3):
        start.run(scenario)


def test_port_in_use():
    """A second copy on this PC still ends before it does anything."""
    start = Start()
    with socket.socket() as other, patch.object(program, "run_bot", AsyncMock()) as run_bot:
        other.bind(("127.0.0.1", start.host.port))
        try:
            start.run(lambda host: asyncio.sleep(0), fail=True)
        except SystemExit as ended:
            assert ended.code == 1 and run_bot.await_count == 0 and "already in use" in start.text.getvalue()
        else:
            raise AssertionError("a second copy must not start")


def test_host_is_unchanged():
    """python main.py: the web server is up before the database is even tried."""
    assert program.WEBSITE_LAST is None
    start, seen, setup = Start(website_last=False), [], db.setup

    async def watched():
        if getattr(start.host, "bot", None):
            seen.append((start.host.bot.web_running, (await start.host_get("/ping")).status))
        await setup()

    async def get(path):
        async with aiohttp.ClientSession() as start.host.session:
            return await start.host.get(path)
    start.host_get = get

    async def scenario(host):
        await start.until("Loading cogs")
        start.in_order("[✔] Database", "[✔] Web server", *BLOCKS, "Loading cogs")
        host.bot.done.set()
    with patch.object(db, "setup", watched):
        start.run(scenario)
    assert seen == [(True, 200)] and "BROWSER OPENED" not in start.text.getvalue()


if __name__ == "__main__":
    logging.getLogger("architect").setLevel(logging.INFO)
    for name, test in list(globals().items()):
        if name.startswith("test_") and (len(sys.argv) == 1 or name in sys.argv[1:]):
            test()
            print("ok ", name, flush=True)
