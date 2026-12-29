"""Run: python -m tests.test_web_visits

What the website writes in the log. Discord is a fake and the database a temporary SQLite file.
"""
import asyncio
import io
import logging
import re
from unittest.mock import patch

from tests.test_web_auth import GUILD, SETTINGS  # sets a temporary DATABASE_URL first

import config
from database import db
from tests.test_web_data import Estate
from utils.console import EstateFormatter
from web.backend import app, visits


class Lines:
    def __enter__(self):
        self.text = io.StringIO()
        self.handler = logging.StreamHandler(self.text)
        self.handler.setFormatter(EstateFormatter())
        logging.getLogger("architect").addHandler(self.handler)
        return self

    def __exit__(self, *_):
        logging.getLogger("architect").removeHandler(self.handler)

    def take(self) -> list[str]:
        """The new lines without their time, spaces made single."""
        found = [" ".join(re.sub(r" · ref [0-9A-F]{6}$", "", line)[17:].split()) for line in self.text.getvalue().splitlines()]
        self.text.seek(0)
        self.text.truncate()
        return found


async def test_visits():
    with Lines() as log, patch.object(visits, "PAGE_DONE_SECONDS", 0.2):
        async with Estate() as site:
            await site.sign_in()
            assert [line for line in log.take() if "🔑" in line and "signed in" in line]

            for path in ("/about?secret=hunter2", "/css/style.css", "/js/public.js", "/js/api.js", "/", "/health", "/ping"):
                await site.get(path)
            await asyncio.sleep(0.5)
            (line,) = log.take()
            assert line.startswith("🏠 Public page ✅ 4 files · ") and line.endswith(" ms"), line
            await site.get("/staff")
            await site.get("/signin")  # leaves before the first page is finished
            await asyncio.sleep(0.5)
            staff, signin = log.take()
            assert staff.startswith("🗝️ Staff page ✅ 1 file · ") and signin.startswith("🚪 Sign-in page ✅ 1 file · ")

            await site.get("/nope/%0Afake%20line?code=hunter2")
            assert log.take() == ["❌ WEB-301 404 /nope/%0Afake%20line"]

            for path, start in (("overview", "📊 Overview"), ("members", "👥 Members"), ("moderation", "🛡️ Moderation"),
                                ("community", "🎉 Community"), ("franklin", "🐶 Franklin")):
                assert (await site.get(f"/api/{path}")).status == 200
                assert [line for line in log.take() if line.startswith(f"{start} ✅ ")], path
                await site.get(f"/api/{path}")
                assert not [line for line in log.take() if "ms" in line], path  # quiet
            with patch.object(visits, "SLOW_MS", -1):
                await site.get("/api/overview")
                assert log.take()[0].startswith("📊 Overview 🐢 ")  # slow ones are never quiet

            await site.get("/api/members/424242/case")
            (line,) = log.take()
            assert line == "❌ API-201 Case file 404 not-found"
            site.bot.ready = False
            for _ in range(2):
                await site.get("/api/overview")
            assert log.take() == ["⛔ API-221 Overview Refused (standby)"] * 2
            await site.client.post("/staff/logout")
            assert "👋 Sign-out A staff member signed out" in log.take()
            site.client.session.cookie_jar.clear()
            await site.get("/staff")
            assert log.take() == ["⛔ Staff page Refused (signed-out)"]


async def test_announce():
    with Lines() as log, patch.dict("os.environ", SETTINGS):
        app.announce(8000)
        lines = log.take()
        assert lines[:5] == ["⚙️ ESTATE BACKEND", "[✔] Database link", "[✔] API routes", "[✔] Staff sign-in", "🚀 BACKEND READY · port 8000"], lines
        assert lines[5:7] == ["🖼️ ESTATE FRONTEND", "[✔] Pages"] and "Season" in lines[8] and "🚀 FRONTEND READY · " in lines[9], lines
        app.announce(8000, "no answer (TimeoutError)")
        lines = log.take()
        assert lines[1:3] == ["❌ API-211 Database link", "↳ no answer (TimeoutError)"] and not [line for line in lines if "BACKEND READY" in line]


async def main():
    logging.getLogger("architect").setLevel(logging.INFO)
    await db.setup()
    assert db.engine.dialect.name == "sqlite", "tests must never touch the real database"
    with patch.object(config, "GUILD_ID", GUILD):
        for name, test in list(globals().items()):
            if name.startswith("test_"):
                await test()
                print("ok ", name)
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
