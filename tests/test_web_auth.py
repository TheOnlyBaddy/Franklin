"""Run: python -m tests.test_web_auth"""
import ast
import asyncio
import io
import json
import logging
import os
import re
import tempfile
import textwrap
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

_folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + os.path.join(_folder.name, "test.db").replace("\\", "/")

import discord  # noqa: E402
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import config  # noqa: E402
from database import db  # noqa: E402
from utils import error_codes  # noqa: E402
from web.backend import app as website, auth  # noqa: E402

GUILD, BOSS_ROLE, MEMBER_ROLE = 900, 11, 12
MIRA, PLAIN, STRANGER, OWNER, ADMIN = 1001, 1002, 1003, 1004, 1005
BASE = "http://localhost:8080"
SECRETS = {
    "DASHBOARD_CLIENT_SECRET": "fake-client-secret-value",
    "DASHBOARD_SESSION_SECRET": "fake-session-secret-0123456789-abcdef",
}
SETTINGS = {"DASHBOARD_BASE_URL": BASE, "DASHBOARD_CLIENT_ID": "42", **SECRETS}
TOKEN, CODE = "fake-access-token-value", "fake-code-value"
ROOT = Path(__file__).resolve().parent.parent


def role(role_id, name, position):
    return SimpleNamespace(id=role_id, name=name, position=position)


EVERYONE = role(GUILD, "@everyone", 0)
ENFORCER = role(BOSS_ROLE, "The Enforcer", 9)
GENTLEMEN = role(MEMBER_ROLE, "Gentlemen", 20)  # above the staff role, but not a staff role


def not_found(code=10007):
    return discord.NotFound(MagicMock(status=404, reason="Not Found"), {"code": code, "message": "x"})


class FakeGuild:
    unavailable = False
    owner_id = OWNER

    def __init__(self):
        self.people, self.remote = {}, {}
        self.channels, self.threads, self.scheduled_events = [], [], []
        self.fetches, self.fetch_error, self.fetch_delay = 0, None, 0
        self.add(MIRA, "mira", EVERYONE, role(5, "The Soldier", 5), ENFORCER, GENTLEMEN)
        self.add(PLAIN, "plain", EVERYONE, GENTLEMEN)
        self.add(OWNER, "boss", EVERYONE)
        self.add(ADMIN, "helper", EVERYONE).guild_permissions.administrator = True

    def add(self, user_id, name, *roles):
        member = MagicMock(spec=discord.Member)
        member.id, member.display_name, member.roles, member.guild = user_id, name, list(roles), self
        member.guild_permissions = SimpleNamespace(administrator=False)
        member.name, member.bot, member.joined_at = name, False, datetime(2026, 11, 4, 10, tzinfo=timezone.utc)
        self.people[user_id] = member
        return member

    @property
    def members(self):
        return list(self.people.values())

    def by_category(self):
        return []

    def get_role(self, role_id):
        return GENTLEMEN if role_id == MEMBER_ROLE else None

    def get_member(self, user_id):
        return self.people.get(user_id)

    async def fetch_member(self, user_id):
        self.fetches += 1
        await asyncio.sleep(self.fetch_delay)
        if self.fetch_error:
            raise self.fetch_error
        if user_id not in self.remote:
            raise not_found()
        return self.remote[user_id]


class FakeBot:
    def __init__(self):
        self.guild, self.ready, self.closed = FakeGuild(), True, False
        self.ws = SimpleNamespace(open=True)

    def is_ready(self):
        return self.ready

    def is_closed(self):
        return self.closed

    def get_guild(self, guild_id):
        return self.guild if guild_id == GUILD else None


class FakeDiscord:
    """Stands in for Discord's token and user addresses."""

    def __init__(self):
        self.user, self.delay, self.forms = MIRA, 0, []
        self.token_answer = self.user_answer = None  # (status, body) to answer instead
        app = web.Application()
        app.router.add_post("/token", self.token)
        app.router.add_get("/me", self.me)
        self.server = TestServer(app)

    async def token(self, request):
        form = dict(await request.post())
        self.forms.append(form)
        await asyncio.sleep(self.delay)
        if self.token_answer:
            return web.Response(status=self.token_answer[0], text=self.token_answer[1])
        return web.json_response({"access_token": TOKEN, "token_type": "Bearer", "refresh_token": "fake-refresh-token"})

    async def me(self, request):
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        if self.user_answer:
            return web.Response(status=self.user_answer[0], text=self.user_answer[1])
        return web.json_response({"id": str(self.user), "username": "x"})


class Site:
    """The real server block from bot/main.py, a fake bot and a fake Discord."""

    def __init__(self, env=SETTINGS, **bot_state):
        self.env, self.bot, self.discord = env, FakeBot(), FakeDiscord()
        vars(self.bot).update(bot_state)

    async def __aenter__(self):
        await self.discord.server.start_server()
        clean = {k: v for k, v in os.environ.items() if not k.startswith("DASHBOARD_")}
        self.patches = [
            patch.dict(os.environ, {**clean, **self.env}, clear=True),
            patch.multiple(auth, TOKEN_URL=str(self.discord.server.make_url("/token")),
                           USER_URL=str(self.discord.server.make_url("/me"))),
        ]
        for p in self.patches:
            p.start()
        self.client = TestClient(TestServer(await main_py_app(self.bot)))
        await self.client.start_server()
        return self

    async def __aexit__(self, *_):
        await self.client.close()
        await self.discord.server.close()
        for p in reversed(self.patches):
            p.stop()

    async def get(self, path, **kw):
        return await self.client.get(path, allow_redirects=False, **kw)

    async def start(self, **kw):
        """Press "Sign in with Discord" and return the state sent to Discord."""
        response = await self.get("/staff/login", **kw)
        assert response.status == 302, response.status
        return parse_qs(urlsplit(response.headers["Location"]).query)["state"][0]

    async def sign_in(self, user=MIRA):
        self.discord.user = user
        response = await self.get("/staff/callback", params={"code": CODE, "state": await self.start()})
        assert response.status == 302, response.status
        return response

    def cookie(self, name):
        found = [c.value for c in self.client.session.cookie_jar if c.key == name]
        return found[0] if found else None

    def set_cookie(self, name, value):
        self.client.session.cookie_jar.clear()
        self.client.session.cookie_jar.update_cookies({name: value}, self.client.make_url("/"))


async def main_py_app(bot, broken=False):
    """Run the lines of bot/main.py that build the web server, without starting the bot."""
    source = (ROOT / "bot" / "main.py").read_text(encoding="utf-8")
    block = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.If) and ast.unparse(n.test) == "port_env")
    lines = []
    for statement in block.body[0].body:
        if ast.unparse(statement).startswith("web_runner ="):
            break
        lines.append(ast.unparse(statement))
    scope = {
        "bot": bot, "os": os, "asyncio": asyncio, "datetime": datetime, "timezone": timezone, "_DISCORD_PROXY": None, "codes": error_codes,
        "log": logging.getLogger("architect"), "TelemetryState": SimpleNamespace(stage="Testing", last_error="Boom: private detail"),
    }
    exec("async def build():\n" + textwrap.indent("\n".join(lines), "    ") + "\n    return app", scope)
    with patch.object(website, "FRONTEND", ROOT / "no-such-folder" if broken else website.FRONTEND):
        return await scope["build"]()


def goes_to(response, path):
    # The code and reference after ?error= are checked in tests/test_error_codes.py.
    place = re.sub(r"&problem=API-2\d\d&ref=[0-9A-F]{6}$", "", response.headers.get("Location", ""))
    assert response.status == 302 and place == BASE + path, (response.status, response.headers)


async def says(response, status, name):
    assert response.status == status and (await response.json())["error"] == name, (response.status, await response.text())


PROTECTED = ("/api/me", "/logs", "/api/moderation", "/api/members/1/case")


async def all_say(site, status, name):
    for path in PROTECTED:
        await says(await site.get(path), status, name)


# ── Tests ─────────────────────────────────────────────────────

async def test_signed_out():
    async with Site() as site:
        goes_to(await site.get("/staff"), "/signin")
        await all_say(site, 401, "signed-out")
        for name in ("public", "moderation", "members_search"):  # the sample data is not part of the website
            assert (await site.get(f"/data/{name}.json")).status == 404
        for path in ("/about", "/signin", "/css/style.css", "/js/api.js", "/assets/franklin.webp", "/commands.json", "/api/public"):
            assert (await site.get(path)).status == 200, path


async def test_staff_sign_in():
    async with Site() as site:
        login = await site.get("/staff/login")
        address = urlsplit(login.headers["Location"])
        assert f"{address.scheme}://{address.netloc}{address.path}" == "https://discord.com/oauth2/authorize"
        query = parse_qs(address.query)
        assert query["scope"] == ["identify"] and query["response_type"] == ["code"] and query["client_id"] == ["42"]
        assert query["redirect_uri"] == [f"{BASE}/staff/callback"] and len(query["state"][0]) >= 43
        cookie = login.cookies[auth.STATE_COOKIE]
        assert cookie["httponly"] and cookie["samesite"] == "Lax" and cookie["max-age"] == "600"

        done = await site.get("/staff/callback", params={"code": CODE, "state": query["state"][0]})
        goes_to(done, "/staff")
        cookie = done.cookies[auth.SESSION_COOKIE]
        assert cookie["httponly"] and cookie["samesite"] == "Lax" and cookie["path"] == "/" and cookie["max-age"] == "28800"
        assert not cookie["secure"] and site.cookie(auth.STATE_COOKIE) is None
        assert site.discord.forms == [{
            "grant_type": "authorization_code", "code": CODE, "redirect_uri": f"{BASE}/staff/callback",
            "client_id": "42", "client_secret": SECRETS["DASHBOARD_CLIENT_SECRET"]}]

        assert await (await site.get("/api/me")).json() == {"name": "mira", "rank": "The Enforcer"}
        assert "Waiting for staff" in await (await site.get("/staff")).text()
        assert (await site.get("/api/moderation")).status == 200
        assert (await site.get("/logs")).status in (200, 404)  # 404 is "no log file yet"
        await says(await site.get("/api/members/5/case"), 404, "not-found")

    for user, rank in ((OWNER, "Owner"), (ADMIN, "Administrator")):
        async with Site() as site:
            goes_to(await site.sign_in(user), "/staff")
            assert (await (await site.get("/api/me")).json())["rank"] == rank


async def test_https_cookies_are_secure():
    async with Site({**SETTINGS, "DASHBOARD_BASE_URL": "https://franklin.example"}) as site:
        response = await site.get("/staff/login")
        assert response.cookies[auth.STATE_COOKIE]["secure"]
        assert "redirect_uri=https%3A%2F%2Ffranklin.example%2Fstaff%2Fcallback" in response.headers["Location"]


async def test_no_staff_role():
    async with Site() as site:
        goes_to(await site.sign_in(PLAIN), "/signin?error=no-role")
        assert site.cookie(auth.SESSION_COOKIE) is None
        assert site.bot.guild.fetches == 0


async def test_not_in_server():
    async with Site() as site:
        for _ in range(3):
            goes_to(await site.sign_in(STRANGER), "/signin?error=no-role")
            assert site.cookie(auth.SESSION_COOKIE) is None
        assert site.bot.guild.fetches == 1  # remembered, not asked again
        site.set_cookie(auth.SESSION_COOKIE, make_session(STRANGER))
        await all_say(site, 403, "no-role")
        assert site.bot.guild.fetches == 1
        # Joining and getting a role works at once, without waiting for the memory to expire.
        site.bot.guild.add(STRANGER, "new", ENFORCER)
        assert (await site.get("/api/me")).status == 200


async def test_member_found_by_asking_discord():
    async with Site() as site:
        guild = site.bot.guild
        guild.remote[MIRA] = guild.people.pop(MIRA)
        goes_to(await site.sign_in(), "/staff")
        assert guild.fetches == 1
        for error in (discord.HTTPException(MagicMock(status=500, reason="x"), "x"), not_found(10004), RuntimeError("Session is closed")):
            guild.fetch_error = error
            await all_say(site, 503, "standby")  # Discord failing is not the same as "no role"
        guild.fetch_error, guild.fetch_delay = None, 5
        with patch.object(auth, "MEMBER_TIMEOUT", 0.05):
            await all_say(site, 503, "standby")


async def test_role_removed():
    async with Site() as site:
        await site.sign_in()
        site.bot.guild.people[MIRA].roles = [EVERYONE, GENTLEMEN]
        await all_say(site, 403, "no-role")
        goes_to(await site.get("/staff"), "/signin?error=no-role")
        assert site.cookie(auth.SESSION_COOKIE) is None
        await all_say(site, 401, "signed-out")


async def test_bad_state():
    async with Site() as site:
        async def fails(**params):
            goes_to(await site.get("/staff/callback", params=params), "/signin?error=failed")
            assert site.cookie(auth.STATE_COOKIE) is None and site.cookie(auth.SESSION_COOKIE) is None

        await fails(code=CODE, state="no-cookie")
        await site.start()
        await fails(code=CODE, state="wrong")
        await site.start()
        await fails(code=CODE, state="wröng \U0001f415")
        await site.start()
        await fails(code=CODE)
        await fails(state=await site.start())  # no code
        await fails(state=await site.start(), error="access_denied")  # pressed Cancel

        site.set_cookie(auth.STATE_COOKIE, auth.sign(SECRETS["DASHBOARD_SESSION_SECRET"], "state", "expired", -1))
        await fails(code=CODE, state="expired")
        assert site.discord.forms == []  # none of these reached Discord

        state = await site.start()
        old_cookie = site.cookie(auth.STATE_COOKIE)
        goes_to(await site.get("/staff/callback", params={"code": CODE, "state": state}), "/staff")
        site.set_cookie(auth.STATE_COOKIE, old_cookie)
        await fails(code=CODE, state=state)
        assert len(site.discord.forms) == 1


def make_session(user=MIRA, secret=SECRETS["DASHBOARD_SESSION_SECRET"], purpose="session", seconds=3600):
    return auth.sign(secret, purpose, str(user), seconds)


async def test_bad_session():
    async with Site() as site:
        good = make_session()
        site.set_cookie(auth.SESSION_COOKIE, good)
        assert (await site.get("/api/me")).status == 200
        body, signature = good.split(".")
        other_body = make_session(OWNER).split(".")[0]
        for bad in (
            f"{other_body}.{signature}", f"{body}.{signature[:-1]}", body, f"{body}.", ".", "", "x.y.z", "%%%.%%%", "é.é", "a" * 4000,
            make_session(secret="another-secret-that-is-long-enough!!"),
            make_session(seconds=-1),
            make_session(purpose="state"),
        ):
            site.client.session.cookie_jar.clear()
            for path in PROTECTED:
                await says(await site.get(path, headers={"Cookie": f"{auth.SESSION_COOKIE}={bad}"}), 401, "signed-out")
            goes_to(await site.get("/staff", headers={"Cookie": f"{auth.SESSION_COOKIE}={bad}"}), "/signin")

        # The real state cookie, moved into the session cookie
        await site.start()
        site.set_cookie(auth.SESSION_COOKIE, site.cookie(auth.STATE_COOKIE))
        await all_say(site, 401, "signed-out")
        # Eight hours, and using the site does not extend it
        assert auth.unsign(SECRETS["DASHBOARD_SESSION_SECRET"], "session", good) == str(MIRA)
        with patch.object(auth.time, "time", return_value=time.time() + 3601):
            assert auth.unsign(SECRETS["DASHBOARD_SESSION_SECRET"], "session", good) is None
        site.set_cookie(auth.SESSION_COOKIE, good)
        assert auth.SESSION_COOKIE not in (await site.get("/api/me")).cookies


async def test_disconnected():
    async with Site() as site:
        await site.sign_in()
        bot, guild = site.bot, site.bot.guild
        for broken in ({"ws": SimpleNamespace(open=False)}, {"ws": None}, {"ws": object()}, {"ready": False}, {"closed": True}, {"guild": None}):
            before = {key: getattr(bot, key) for key in broken}
            vars(bot).update(broken)
            assert broken.keys() == {"guild"} or bot.get_guild(GUILD) is guild  # the old server is still in memory
            await all_say(site, 503, "standby")
            goes_to(await site.get("/staff"), "/signin?error=standby")
            goes_to(await site.get("/staff/login"), "/signin?error=standby")
            vars(bot).update(before)
        guild.unavailable = True
        await all_say(site, 503, "standby")
        guild.unavailable = False
        assert (await site.get("/api/me")).status == 200

        state = await site.start()
        bot.ws = None
        goes_to(await site.get("/staff/callback", params={"code": CODE, "state": state}), "/signin?error=standby")
        assert len(site.discord.forms) == 1  # only the first sign-in reached Discord


async def test_discord_trouble():
    async with Site() as site:
        async def fails():
            goes_to(await site.sign_in(), "/signin?error=failed")
            assert site.cookie(auth.SESSION_COOKIE) is None

        for answer in ((500, "oops"), (429, "{}"), (400, '{"error": "invalid_grant"}'), (302, ""), (200, "<html>"), (200, "[]"),
                       (200, "null"), (200, "{}"), (200, '{"access_token": 5}'), (200, '{"access_token": "a\\nb"}')):
            site.discord.token_answer = answer
            await fails()
        site.discord.token_answer = None
        for answer in ((401, "{}"), (200, "[]"), (200, '{"id": 1001}'), (200, '{"id": "1001; drop"}'), (200, '{"id": "\\u0661"}'), (200, '{"id": null}')):
            site.discord.user_answer = answer
            clear_limit(site)
            await fails()
        site.discord.user_answer = None
        clear_limit(site)
        site.discord.delay = 5
        with patch.object(auth, "DISCORD_TIMEOUT", 0.05):
            await fails()
        with patch.object(auth, "TOKEN_URL", "http://127.0.0.1:1/token"):
            await fails()


def find_auth(site):
    """The Auth object behind this site's sign-in routes."""
    for route in site.client.app.router.routes():
        if route.resource.canonical == "/staff/login":
            return route.handler.__self__


def clear_limit(site):
    find_auth(site)._recent.clear()


async def test_limits():
    async with Site() as site:
        for i in range(30):
            assert (await site.get("/staff/login" if i % 2 else "/staff/callback")).status == 302
        for path in ("/staff/login", "/staff/callback"):
            await says(await site.get(path), 429, "too-many-requests")
        assert (await site.get("/about")).status == 200
        find_auth(site)._recent = auth.deque(t - 61 for t in find_auth(site)._recent)
        state = await site.start()
        find_auth(site)._exchanges = auth.MAX_EXCHANGES
        await says(await site.get("/staff/callback", params={"code": CODE, "state": state}), 429, "too-many-requests")
        assert site.cookie(auth.STATE_COOKIE) is None

    # Six at the same moment: five go through, and the count goes back to zero.
    async with Site() as site:
        site.discord.delay = 0.3
        jobs = []
        for _ in range(6):
            state = await site.start()
            cookie = {"Cookie": f"{auth.STATE_COOKIE}={site.cookie(auth.STATE_COOKIE)}"}
            site.client.session.cookie_jar.clear()
            jobs.append(site.get("/staff/callback", params={"code": CODE, "state": state}, headers=cookie))
        assert sorted(r.status for r in await asyncio.gather(*jobs)) == [302] * 5 + [429]
        assert find_auth(site)._exchanges == 0


async def test_fake_host():
    async with Site() as site:
        headers = {"Host": "evil.example", "X-Forwarded-Host": "evil.example", "X-Forwarded-Proto": "https"}
        for path in ("/staff", "/staff/login", "/staff/callback"):
            response = await site.get(path, headers=headers)
            assert "evil" not in response.headers["Location"], response.headers["Location"]
        assert (await site.get("/staff", headers=headers)).headers["Location"] == f"{BASE}/signin"


async def test_logout():
    async with Site() as site:
        await site.sign_in()
        for origin in ("https://evil.example", "null", "http://localhost:9999", ""):
            await says(await site.client.post("/staff/logout", headers={"Origin": origin}), 403, "wrong-origin")
        assert (await site.get("/staff/logout")).status == 405
        assert (await site.get("/api/me")).status == 200
        for headers in ({"Origin": BASE}, {}):
            await site.sign_in()
            response = await site.client.post("/staff/logout", headers=headers)
            assert response.status == 204 and site.cookie(auth.SESSION_COOKIE) is None
            await all_say(site, 401, "signed-out")


async def test_missing_settings():
    changes = [{name: ""} for name in SETTINGS] + [
        {"DASHBOARD_SESSION_SECRET": "too-short"}, {"DASHBOARD_BASE_URL": "http://franklin.example"},
        {"DASHBOARD_BASE_URL": "http://localhost.evil.example"}, {"DASHBOARD_BASE_URL": "https://a.example/path"},
        {"DASHBOARD_BASE_URL": "https://a@b.example"}, {"DASHBOARD_BASE_URL": "ftp://localhost"},
        {"DASHBOARD_BASE_URL": "https://a.example:port"}, {"DASHBOARD_BASE_URL": "https://a.example?x"},
    ]
    for change in changes:
        start = LOGS.tell()
        async with Site({**SETTINGS, **change}) as site:
            name, value = next(iter(change.items()))
            lines = [line for line in LOGS.getvalue()[start:].splitlines() if "sign-in is off" in line]
            assert len(lines) == 1 and name in lines[0] and (not value or value not in lines[0]), lines
            assert (await site.get("/about")).status == 200
            for path in ("/staff/login", "/staff/callback"):
                response = await site.get(path)
                assert response.status == 302 and response.headers["Location"].partition("&")[0].endswith("/signin?error=failed")
            site.set_cookie(auth.SESSION_COOKIE, make_session())
            await all_say(site, 401, "signed-out")
            assert (await site.get("/staff")).headers["Location"].endswith("/signin")
    assert auth._clean_base_url("http://127.0.0.1:8080/") == "http://127.0.0.1:8080"


async def test_monitor_routes():
    def unchanged(response):
        assert not set(website.SECURITY_HEADERS) & set(response.headers) and "Cache-Control" not in response.headers

    async with Site() as site:
        for path in ("/", "/health"):
            response = await site.get(path)
            body = await response.json()
            assert response.status == 200 and body["status"] == "online" and body["bot_ready"] and body["last_error"] == "Boom"
            assert set(body) == {"status", "bot_ready", "stage", "last_error", "service", "uptime_seconds"}
            unchanged(response)
        response = await site.get("/ping")
        assert response.status == 200 and (await response.json())["status"] == "alive"
        unchanged(response)

    # If the website cannot start, the monitor routes still work and /logs is closed.
    async with TestClient(TestServer(await main_py_app(FakeBot(), broken=True))) as client:
        assert [(await client.get(p)).status for p in ("/", "/health", "/ping", "/logs")] == [200, 200, 200, 404]


async def raw_get(site, path):
    """Send the address exactly as written. Normal clients tidy up ".." first."""
    reader, writer = await asyncio.open_connection("127.0.0.1", site.client.port)
    writer.write(f"GET {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n".encode())
    answer = await reader.read()
    writer.close()
    return answer


async def test_paths():
    async with Site() as site:
        paths = [f"/{folder}/{up}{name}" for folder in ("assets", "css", "js", "data")
                 for up in ("../../", "..%2f..%2f", "%2e%2e/%2e%2e/", "..\\..\\", "..%5c..%5c", "....//....//")
                 for name in (".env.example", ".env", "main.py")]
        paths += ["/web/backend/pages/staff.html", "/backend/pages/staff.html", "/pages/staff.html", "/vercel.json", "/staff.html", "/main.py", "/.env", "/assets/", "/assets", "/css/", "/js/", "/data/", "/data",
                  "/data/public.json/../moderation.json", "/data/PUBLIC.JSON", "//staff", "/C:/Windows/win.ini"]
        for path in paths:
            answer = await raw_get(site, path)
            assert answer.split(b" ", 2)[1] in (b"400", b"401", b"404"), (path, answer[:80])
            assert b"DISCORD_TOKEN" not in answer and b"import" not in answer and b"turbo_tara" not in answer, path
        assert b" 200 " in (await raw_get(site, "/about"))[:20]


async def test_vercel():
    """Vercel sends the public files itself, so it needs the same headers and must pass /staff on to the bot."""
    settings = json.loads((website.FRONTEND / "vercel.json").read_text(encoding="utf-8"))
    assert {h["key"]: h["value"] for h in settings["headers"][0]["headers"]} == website.SECURITY_HEADERS
    passed_on = {rule["source"]: urlsplit(rule["destination"]) for rule in settings["rewrites"]}
    assert set(passed_on) == {"/api/:path*", "/staff", "/staff/:path*", "/logs", "/ping", "/health"}
    assert all(source == to.path for source, to in passed_on.items()) and len({to.netloc for to in passed_on.values()}) == 1
    assert not list(website.FRONTEND.rglob("staff.html"))


async def test_headers():
    async with Site() as site:
        def checked(response, private):
            for name, value in website.SECURITY_HEADERS.items():
                assert response.headers.get(name) == value, (response.url, name)
            assert response.headers["Cache-Control"] == ("no-store" if private else "no-cache"), response.url

        for path in ("/about", "/signin", "/js/api.js", "/commands.json", "/api/public", "/nothing"):
            checked(await site.get(path), False)
        for path in ("/staff", "/staff/login", "/staff/callback", "/staff/logout", "/staff/nothing", "/api/nothing", *PROTECTED):
            checked(await site.get(path), True)
        await site.sign_in()
        for path in ("/staff", *PROTECTED):
            checked(await site.get(path), True)
        for path, kind in (("/js/api.js", "text/javascript"), ("/css/style.css", "text/css"), ("/assets/franklin.webp", "image/webp"),
                           ("/assets/albert-sans.woff2", "font/woff2"), ("/assets/scene-winter.svg", "image/svg+xml"), ("/staff", "text/html")):
            assert (await site.get(path)).content_type == kind
        # A crash gives a plain error with the headers, and no details.
        with patch.object(site.bot, "get_guild", side_effect=RuntimeError(f"boom {TOKEN}")):
            response = await site.get("/api/me")
            await says(response, 500, "server-error")
            checked(response, True)


LOGS = io.StringIO()


async def main():
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(logging.StreamHandler(LOGS))
    logging.getLogger("aiohttp.access").setLevel(logging.DEBUG)  # register() has to quieten this itself

    await db.setup()
    assert db.engine.dialect.name == "sqlite", "tests must never touch the real database"

    with patch.object(config, "GUILD_ID", GUILD), patch.object(config, "ALL_STAFF", {BOSS_ROLE}):
        for name, test in list(globals().items()):
            if name.startswith("test_"):
                await test()
                print("ok ", name)

    # Everything above was logged at the most detailed level. None of it may hold anything private.
    text = LOGS.getvalue()
    assert "Failed (state did not match)" in text and "A page failed (RuntimeError" in text
    for private in (*SECRETS.values(), TOKEN, CODE, "fake-refresh-token", "code=", "state=", "eyJ", auth.SESSION_COOKIE, "?error"):
        assert private not in text, f"found {private!r} in the logs"
    print("ok  nothing private in the logs")
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
