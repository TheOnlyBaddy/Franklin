"""Runs the website on this PC for testing, with sign-in switched off. Start it with run_local.bat.

Never use this on the host: the host runs `python main.py`.
"""
import asyncio
import logging
import os
import runpy
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from functools import partial
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "bot"))

import discord  # noqa: E402
from aiohttp import web  # noqa: E402

PORT = 8000
ADDRESS = f"http://localhost:{PORT}"


class WebsiteClient(discord.Client):
    """Connects to Discord only so that the website can read the server and its members."""

    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(intents=intents, proxy=os.getenv("DISCORD_PROXY", "").strip() or None)
        self._page_opened = False

    async def on_ready(self) -> None:
        import config

        if guild := self.get_guild(config.GUILD_ID):
            config.resolve_guild_ids(guild)  # the bot does this too; it only fills in IDs in memory
        if not self._page_opened:  # on_ready runs again after a reconnect
            self._page_opened = True
            print(f"Connected. Opening {ADDRESS}/staff (press Ctrl+C here to stop)")
            webbrowser.open(f"{ADDRESS}/staff")

    def get_cog(self, name: str):
        """No cogs are loaded. The website only asks for the giveaway one, to count entries, and that method only reads."""
        from cogs.giveaway import GiveawayCog

        return SimpleNamespace(get_entrants=partial(GiveawayCog.get_entrants, SimpleNamespace(bot=self, _active={})))


async def website_only() -> None:
    import config
    from database import db
    from web.backend.app import register
    from web.backend.auth import bind_host
    import cogs.giveaway, cogs.music, cogs.xp_events  # noqa: E401,F401  the website reads these; slow to import, so not during a request

    if not config.TOKEN or not config.GUILD_ID:
        sys.exit("DISCORD_TOKEN or GUILD_ID is not set in .env")

    async def home(request: web.Request) -> web.Response:
        return web.Response(status=302, headers={"Location": "/about"})

    async def no_logs(request: web.Request) -> web.Response:
        return web.Response(text="The full log is only here in full bot mode.", status=404)

    client = WebsiteClient()
    app = web.Application()
    app.router.add_get("/", home)
    register(app, client, lambda: None, no_logs)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        db.setup_read_only()
        await web.TCPSite(runner, bind_host(), PORT).start()
        print("Website only: reading from Discord and the database, changing nothing. Connecting to Discord...")
        await client.start(config.TOKEN)
    finally:
        await client.close()
        await runner.cleanup()
        await db.close()


def _open_when_up() -> None:
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/ping", timeout=2).close()
        except (urllib.error.URLError, OSError):
            time.sleep(1)
        else:
            webbrowser.open(f"{ADDRESS}/staff")
            return


def full_bot() -> None:
    # Without failover this PC would run a second Franklin next to the live one.
    os.environ.update(INSTANCE_NAME="local", FAILOVER_ENABLED="true", PORT=str(PORT))
    print(
        "\n*** WARNING: this is the REAL bot with the LIVE database. ***\n"
        "While Franklin runs on the tablet, this copy waits on standby and the dashboard says it is unavailable.\n"
        "If the tablet goes offline, this copy takes over and acts in the real server.\n"
    )
    threading.Thread(target=_open_when_up, daemon=True).start()
    runpy.run_path(str(ROOT / "bot" / "main.py"), run_name="__main__")


def main() -> None:
    os.chdir(ROOT)
    print("1. Website only (default, safe while the live bot runs)\n2. Full bot (the real bot and the live database)")
    full = input("Choose 1 or 2 [1]: ").strip() == "2"

    # For this process only, so that the website never sends this browser to the public address.
    os.environ["DASHBOARD_BASE_URL"] = ADDRESS
    from web.backend import auth
    auth.LOCAL_TESTING = True
    print("\nSIGN-IN IS OFF (local testing)")

    if full:
        full_bot()
    else:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
        asyncio.run(website_only())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
