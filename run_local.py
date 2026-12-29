"""Runs the website on this PC for testing, with sign-in switched off. Start it with run_local.bat.

Never use this on the host: the host runs `python main.py`.
"""
import asyncio
import logging
import os
import runpy
import sys
import webbrowser
from functools import partial
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "bot"))

import discord  # noqa: E402
from aiohttp import web  # noqa: E402

from utils import console, error_codes  # noqa: E402

PORT = 8000
ADDRESS = f"http://localhost:{PORT}"
NOTES = (f"{ADDRESS}/staff", "SIGN-IN IS OFF (local testing)", "Ctrl+C to stop")


class WebsiteClient(discord.Client):
    """Connects to Discord only so that the website can read the server and its members."""

    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(intents=intents, proxy=os.getenv("DISCORD_PROXY", "").strip() or None)
        self._page_opened = self._connection_lost = False

    async def on_ready(self) -> None:
        import config

        self._connection_lost = False
        console.finish("Discord", f"connected as {self.user}")
        if guild := self.get_guild(config.GUILD_ID):
            config.resolve_guild_ids(guild)  # the bot does this too; it only fills in IDs in memory
        if not self._page_opened:  # on_ready runs again after a reconnect
            self._page_opened = True
            open_page()

    async def on_disconnect(self) -> None:
        if self._page_opened and not (self._connection_lost or self.is_closed()):  # it fires for every lost try
            self._connection_lost = True
            logging.getLogger("architect").warning("⚠️ Discord : Connection lost, reconnecting…")

    async def on_resumed(self) -> None:
        self._connection_lost = False
        logging.getLogger("architect").info("✅ Discord : Back online")

    def get_cog(self, name: str):
        """No cogs are loaded. The website only asks for the giveaway one, to count entries, and that method only reads."""
        from cogs.giveaway import GiveawayCog

        return SimpleNamespace(get_entrants=partial(GiveawayCog.get_entrants, SimpleNamespace(bot=self, _active={})))


async def website_only() -> None:
    import config
    from database import db
    from web.backend.app import announce, register
    from web.backend.auth import bind_host
    import cogs.giveaway, cogs.music, cogs.xp_events  # noqa: E401,F401  the website reads these; slow to import, so not during a request

    if not config.TOKEN or not config.GUILD_ID:
        code = error_codes.NO_SERVER if config.TOKEN else error_codes.NO_TOKEN
        sys.exit(f"{code.id} DISCORD_TOKEN or GUILD_ID is not set in .env")

    async def home(request: web.Request) -> web.Response:
        return web.Response(status=302, headers={"Location": "/about"})

    async def no_logs(request: web.Request) -> web.Response:
        return web.Response(text="The full log is only here in full bot mode.", status=404)

    client = WebsiteClient()
    console.header("THE RICHMEN'S ESTATE")
    app = web.Application()
    app.router.add_get("/", home)
    register(app, client, lambda: None, no_logs)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        db.setup_read_only()
        await web.TCPSite(runner, bind_host(), PORT).start()
        announce(PORT, await db.problem())
        console.start("Discord")
        await client.start(config.TOKEN)
    finally:
        console.forget()
        for part in ("Back", "Front"):
            console.status(part, "down")
        await client.close()
        await runner.cleanup()
        await db.close()


def open_page() -> None:
    webbrowser.open(f"{ADDRESS}/staff")


def full_bot() -> None:
    # Without failover this PC would run a second Franklin next to the live one.
    os.environ.update(FAILOVER_ENABLED="true", PORT=str(PORT))
    print(
        "\n*** WARNING: this is the REAL bot with the LIVE database. ***\n"
        "While Franklin runs on the tablet, this copy waits on standby and the dashboard says it is unavailable.\n"
        "If the tablet goes offline, this copy takes over and acts in the real server.\n"
    )
    console.open_box("starting", *NOTES)
    # WEBSITE_LAST: first the bot, then the backend, then the frontend, then this page.
    runpy.run_path(str(ROOT / "bot" / "main.py"), init_globals={"WEBSITE_LAST": open_page}, run_name="__main__")


def main() -> None:
    os.chdir(ROOT)
    print("1. Website only (default, safe while the live bot runs)\n2. Full bot (the real bot and the live database)")
    full = input("Choose 1 or 2 [1]: ").strip() == "2"

    # For this process only, so that the website never sends this browser to the public address.
    os.environ.update(DASHBOARD_BASE_URL=ADDRESS, INSTANCE_NAME="local")
    from web.backend import auth
    auth.LOCAL_TESTING = True
    print("\nSIGN-IN IS OFF (local testing)")

    if full:
        full_bot()
    else:
        console.open_box("not running (website only)", *NOTES)
        screen = console.screen()
        screen.setFormatter(console.EstateFormatter(color=screen.live, has_file=False))
        logging.basicConfig(level=logging.INFO, handlers=[screen])
        logging.getLogger("discord").setLevel(logging.WARNING)
        asyncio.run(website_only())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
