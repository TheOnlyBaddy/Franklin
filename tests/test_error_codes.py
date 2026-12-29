"""Run: python -m tests.test_error_codes [test ...]   The code list, and forced failures in the bot, the backend and the log."""
import asyncio
import inspect
import io
import json
import logging
import re
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests.audit import estate as E  # sets DATABASE_URL to a temporary SQLite file first
from tests.audit.estate import MEMBER, Estate

import aiohttp
import config
import discord
from database import db
from sqlalchemy.exc import OperationalError
from utils import console, error_codes as c, errors

ROOT = Path(__file__).resolve().parents[1]
CODE, REF = re.compile(r"\b(?:BOT|API|WEB)-\d{3}\b"), re.compile(r"Reference `?([0-9A-F]{6})\b")
SECRET = "hunter2-very-private"


@contextmanager
def written_log():
    """What architect.log and the console would get."""
    out, handlers = SimpleNamespace(file=io.StringIO(), console=io.StringIO()), []
    root = logging.getLogger()
    before, level = logging.root.manager.disable, root.level
    root.setLevel(logging.INFO)
    logging.disable(logging.NOTSET)
    for stream, for_file in ((out.file, True), (out.console, False)):
        handler = logging.StreamHandler(stream)
        handler.setFormatter(console.EstateFormatter(for_file=for_file))
        root.addHandler(handler), handlers.append(handler)
    try:
        yield out
    finally:
        for handler in handlers:
            root.removeHandler(handler)
        logging.disable(before), root.setLevel(level)


def http_error(status, code=0):
    kind = {403: discord.Forbidden, 404: discord.NotFound, 500: discord.DiscordServerError}.get(status, discord.HTTPException)
    return kind(SimpleNamespace(status=status, reason="x", headers={}), {"code": code, "message": SECRET})


def shown(estate):
    """Everything Franklin sent to people."""
    return "\n".join(json.dumps(p, ensure_ascii=False) for _, _, p, _ in estate.discord.log if p)


def one_problem(text, log):
    """The code and the reference in a reply. The same pair must be in the log."""
    code, ref = CODE.search(text), REF.search(text)
    assert code and ref, text
    line = next((l for l in log.splitlines() if ref[1] in l), "")
    assert re.search(rf"❌\s+{code[0]}\b", line), (code[0], ref[1], log[-1500:])
    return code[0]


# ── The list ──────────────────────────────────────────────────

def test_codes_are_unique_and_complete():
    source = (ROOT / "bot/utils/error_codes.py").read_text(encoding="utf-8")
    defined = re.findall(r'_code\("([^"]+)"', source)
    assert len(defined) == len(set(defined)) == len(c.ALL) > 40
    for code in c.ALL.values():
        assert re.fullmatch(r"BOT-1\d\d|API-2\d\d|WEB-3\d\d", code.id), code
        assert code.message and code.cause and code.action and code.area and code.severity in c.SEVERITIES, code
        assert len(code.message) <= 120, code
    for unknown in (x for x in c.ALL.values() if x.unknown):
        assert unknown.id.endswith("0"), unknown
    assert {x.area for x in c.ALL.values() if x.id.startswith("BOT")} == {x.area for x in c.ALL.values() if x.unknown and x.id.startswith("BOT")}, "every area has an unknown code"


def test_a_code_can_not_be_used_twice():
    try:
        c._code("BOT-100", "Other", "m", "c", "a", "low")
    except ValueError:
        return
    raise AssertionError("the same number was accepted twice")


def test_every_code_is_documented():
    assert (ROOT / "ERROR_CODES.md").read_text(encoding="utf-8") == c.as_markdown(), "run: python bot/utils/error_codes.py"
    assert (ROOT / "web/frontend/js/error_codes.js").read_text(encoding="utf-8") == c.as_javascript(), "run: python bot/utils/error_codes.py"
    for code in c.ALL.values():
        assert code.id in c.as_markdown()


def test_codes_are_only_defined_in_the_registry():
    allowed = {"error_codes.py", "error_codes.js"}
    for folder in ("bot", "web"):
        for file in (ROOT / folder).rglob("*"):
            if file.suffix in (".py", ".js", ".html") and file.name not in allowed:
                assert not CODE.search(file.read_text(encoding="utf-8")), file


# ── Which error gets which code ───────────────────────────────

def test_errors_get_the_right_code():
    refused = OperationalError("SELECT 1", {}, Exception("x"))
    wrapped = discord.ApplicationCommandInvokeError(refused)
    for error, code in ((refused, c.DB_DOWN), (wrapped, c.DB_DOWN), (db.NotReady("x"), c.DB_NOT_READY),
                        (http_error(403), c.DISCORD_FORBIDDEN), (http_error(404), c.DISCORD_GONE), (http_error(500), c.DISCORD_DOWN),
                        (http_error(429), c.DISCORD_BUSY), (http_error(400), c.DISCORD_INVALID), (http_error(404, 10062), c.DISCORD_LATE),
                        (discord.LoginFailure("x"), c.BAD_TOKEN), (aiohttp.ClientConnectionError("x"), c.NETWORK_DOWN),
                        (asyncio.TimeoutError(), c.NETWORK_SLOW), (FileNotFoundError(2, "x"), c.FILE_MISSING), (PermissionError(13, "x"), c.FILE_DENIED),
                        (ValueError("x"), c.UNKNOWN)):
        assert errors.classify(error) is code, (error, errors.classify(error))
    assert errors.classify(refused, "architect.api") is c.API_DB_DOWN
    assert errors.classify(ValueError("x"), "architect.api") is c.API_UNKNOWN
    assert errors.classify(ValueError("x"), "architect.tts") is c.MUSIC_UNKNOWN


# ── The log ───────────────────────────────────────────────────

def test_every_error_line_has_a_code():
    with written_log() as out:
        log = logging.getLogger("architect")
        try:
            raise http_error(403)
        except discord.Forbidden as e:
            log.error(f"  ❌  News Feed : Could not post — {e}")
            log.warning("  ⚠️  Welcome : No role")
        log.error("  ❌  Something : odd")
        log.info("  🌐  Website : fine")
        log.warning("  ⚠️  Plain : only a note")
    file, screen = out.file.getvalue().splitlines(), out.console.getvalue()
    assert re.search(r"ERROR\s+❌  BOT-121 News Feed ", file[0]) and "⚠️  BOT-121 Welcome" in file[1], file
    unknown = re.search(r"❌  BOT-100 Something .* · ref ([0-9A-F]{6})\b", file[2])
    assert unknown and unknown[1] in screen, (file, screen)  # the same reference on both
    assert not CODE.search(file[3]) and not CODE.search(file[4])


def test_the_dashboard_log_panel_reads_coded_lines():
    from web.backend import data
    with written_log() as out:
        logging.getLogger("architect").error("  ❌  Web Server : Port is busy", extra={"code": c.PORT_BUSY})
    file = Path(E._folder.name) / "panel.log"
    file.write_text(out.file.getvalue(), encoding="utf-8")
    with patch.object(data, "LOG_FILE", str(file)):
        assert data.read_log()[0]["text"].startswith(f"{c.PORT_BUSY.id} Web Server: Port is busy"), data.read_log()


# ── The bot ───────────────────────────────────────────────────

async def test_a_command_shows_the_code(estate):
    for answer, code in (((403, 50013), c.DISCORD_FORBIDDEN), ((500, 0), c.DISCORD_DOWN)):
        estate.discord.log.clear()
        with written_log() as out:
            estate.discord.fail = lambda method, path: answer if method == "POST" and path.startswith("/channels/") and path.endswith("/messages") else None
            try:
                await estate.command("suggest", MEMBER, {"suggestion": "More tea"})
            finally:
                estate.discord.fail = None
        assert one_problem(shown(estate), out.file.getvalue()) == code.id
        assert code.message in shown(estate)


async def test_a_command_with_the_database_down(estate):
    estate.discord.log.clear()
    with written_log() as out, patch.object(db, "SessionLocal", None):
        await estate.command("birthday next", MEMBER)
    assert one_problem(shown(estate), out.file.getvalue()) == c.DB_NOT_READY.id


async def test_an_unexpected_error_keeps_its_details_in_the_log(estate):
    def broken(*a, **k):
        raise RuntimeError(f"password={SECRET} something odd")
    estate.discord.log.clear()
    with written_log() as out, patch.object(db, "SessionLocal", broken):
        await estate.command("birthday next", MEMBER)
    said = shown(estate)
    assert one_problem(said, out.file.getvalue()) == c.UNKNOWN.id
    assert "something odd" not in said and "Traceback" not in said and SECRET not in said
    assert "something odd" in out.file.getvalue() and "Traceback" in out.file.getvalue() and SECRET not in out.file.getvalue()


async def test_refused_commands_show_a_code(estate):
    from utils.checks import StaffRestrictionError
    for error, code in ((StaffRestrictionError("x"), c.NOT_ALLOWED), (discord.ext.commands.CommandOnCooldown(SimpleNamespace(), 5, None), c.COOLDOWN),
                        (discord.ext.commands.BotMissingPermissions(["ban_members"]), c.BOT_MISSING_PERMISSION),
                        (discord.ext.commands.NoPrivateMessage(), c.SERVER_ONLY)):
        sent = []

        async def respond(*a, embed=None, **k):
            sent.append(json.dumps(embed.to_dict(), ensure_ascii=False))
        ctx = SimpleNamespace(command=SimpleNamespace(qualified_name="afk"), channel=None, guild=estate.guild, author=estate.guild.get_member(MEMBER),
                              respond=respond, interaction=SimpleNamespace(response=SimpleNamespace(is_done=lambda: False)))
        with written_log() as out:
            await estate.bot.on_application_command_error(ctx, error)
        assert code.id in sent[0] and REF.search(sent[0]) and REF.search(sent[0])[1] in out.file.getvalue(), (sent, out.file.getvalue())


class Pressed:
    """An interaction that remembers what was answered."""

    def __init__(self, done):
        self.said, self.client = [], None
        self.user, self.channel, self.message, self.custom_id = SimpleNamespace(name="mira"), None, None, "some_button"

        async def send(text=None, **k):
            assert k.get("ephemeral"), "only the person who pressed may see it"
            self.said.append(text)
        self.response = SimpleNamespace(is_done=lambda: done, send_message=send)
        self.followup = SimpleNamespace(send=send)


async def test_buttons_and_forms_show_the_code(estate):
    class View(discord.ui.View):
        pass

    class Form(discord.ui.Modal):
        pass
    for done in (True, False):
        for run in (lambda p: View().on_error(http_error(500), SimpleNamespace(custom_id="some_button"), p), lambda p: Form(title="Edit").on_error(http_error(500), p)):
            press = Pressed(done)
            with written_log() as out:
                await run(press)
            assert one_problem(press.said[0], out.file.getvalue()) == c.DISCORD_DOWN.id and SECRET not in press.said[0]
    late = Pressed(False)
    with written_log() as out:
        await View().on_error(http_error(404, 10062), SimpleNamespace(custom_id="x"), late)
    assert not late.said and "❌" not in out.file.getvalue()  # too late to answer, and the person can simply press again


async def test_events_and_timers_log_a_code(estate):
    from discord.ext import tasks

    @tasks.loop(seconds=60)
    async def timer():
        raise http_error(403)
    with written_log() as out:
        timer.start()
        await E.REAL_SLEEP(0.05)
        assert timer.get_task().exception()
        for client in (estate.bot, discord.Client()):
            try:
                raise ValueError("odd")
            except ValueError:
                await type(client).on_error(client, "on_message")
    text = out.file.getvalue()
    assert re.search(r"❌  BOT-121 Timer\s+timer stopped", text) and len(re.findall(r"❌  BOT-100 Event\s+on_message failed — odd · ref [0-9A-F]{6}", text)) == 2, text


# ── The backend ───────────────────────────────────────────────

@contextmanager
def website_settings():
    from tests import test_web_auth as W
    with patch.object(config, "GUILD_ID", W.GUILD), patch.object(config, "ALL_STAFF", {W.BOSS_ROLE}):
        yield W


def logged(out, code, ref):
    line = next((l for l in out.file.getvalue().splitlines() if f"ref {ref}" in l), "")
    assert f" {code.id} " in line, (code.id, ref, out.file.getvalue()[-800:])
    assert ref in out.console.getvalue()


async def test_backend_answers_show_the_code(estate):
    def database_down():
        raise OperationalError(f"SELECT '{SECRET}'", {}, Exception(SECRET))

    def crash(*a):
        raise RuntimeError(f"boom {SECRET}")
    with website_settings() as W:
        async with W.Site() as site:
            async def fails(path, status, name, code, user=W.MIRA, method="get", **kw):
                if user:
                    site.set_cookie(W.auth.SESSION_COOKIE, W.make_session(user))
                else:
                    site.client.session.cookie_jar.clear()
                with written_log() as out:
                    answer = await site.client.request(method, path, allow_redirects=False, **kw)
                    said = await answer.json()
                assert answer.status == status and re.fullmatch("[0-9A-F]{6}", said["ref"]), (path, answer.status, said)
                assert said == {"error": name, "code": code.id, "message": code.message, "ref": said["ref"]}, (path, said)
                logged(out, code, said["ref"])
                assert SECRET not in out.file.getvalue()

            await fails("/api/me", 401, "signed-out", c.SIGNED_OUT, None)
            await fails("/api/me", 403, "no-role", c.NO_STAFF_ROLE, W.PLAIN)
            await fails("/api/members/abc/case", 400, "bad-request", c.API_BAD_REQUEST)
            await fails("/api/members/424242/case", 404, "not-found", c.API_NOT_FOUND)
            await fails("/api/nothing", 404, "not-found", c.API_NOT_FOUND)
            await fails("/api/me", 405, "bad-request", c.API_BAD_REQUEST, method="post")
            await fails("/staff/logout", 403, "wrong-origin", c.WRONG_ORIGIN, method="post", headers={"Origin": "https://evil.example"})
            with patch.object(db, "SessionLocal", None):
                await fails("/api/overview", 500, "data-unavailable", c.API_DB_NOT_READY)
                await fails("/api/members/5/case", 500, "data-unavailable", c.API_DB_NOT_READY)
            with patch.object(db, "SessionLocal", database_down):
                await fails("/api/overview", 500, "data-unavailable", c.API_DB_DOWN)
            with patch.object(site.bot, "get_guild", crash):
                await fails("/api/me", 500, "server-error", c.API_UNKNOWN)
            site.bot.ws = None
            await fails("/api/me", 503, "standby", c.API_STANDBY)
            for _ in range(W.auth.SIGN_INS_PER_MINUTE):
                await site.get("/staff/login")
            await fails("/staff/login", 429, "too-many-requests", c.API_TOO_MANY)


async def test_a_missing_page_shows_the_code(estate):
    with website_settings() as W:
        async with W.Site() as site:
            for path in ("/nothing", "/js/<b>nothing"):
                with written_log() as out:
                    answer = await site.get(path)
                    text = await answer.text()
                assert answer.status == 404 and answer.content_type == "text/plain", (answer.status, answer.content_type)
                ref = REF.search(text)[1]
                assert text == f"{c.PAGE_NOT_FOUND.message}\nCode {c.PAGE_NOT_FOUND.id} · Reference {ref}\n", text
                logged(out, c.PAGE_NOT_FOUND, ref)


async def test_sign_in_failures_carry_the_code(estate):
    with website_settings() as W:
        async def fails(site, answer, name, code):
            with written_log() as out:
                answer = await answer
            found = re.fullmatch(rf"{W.BASE}/signin\?error={name}&problem={code.id}&ref=([0-9A-F]{{6}})", answer.headers["Location"])
            assert found, (code, answer.headers["Location"])
            logged(out, code, found[1])
            assert W.CODE not in out.file.getvalue()
        async with W.Site() as site:
            await fails(site, site.get("/staff/callback", params={"code": W.CODE, "state": "wrong"}), "failed", c.SIGN_IN_EXPIRED)
            state = await site.start()
            await fails(site, site.get("/staff/callback", params={"error": "access_denied", "state": state}), "failed", c.SIGN_IN_CANCELLED)
            for discord_says, code in (((500, "oops"), c.SIGN_IN_DISCORD_DOWN), ((400, "{}"), c.SIGN_IN_REFUSED), ((200, "[]"), c.SIGN_IN_UNKNOWN)):
                site.discord.token_answer = discord_says
                await fails(site, site.sign_in(), "failed", code)
            site.discord.token_answer = None
            with patch.object(W.auth, "TOKEN_URL", "http://127.0.0.1:1/token"):
                await fails(site, site.sign_in(), "failed", c.SIGN_IN_DISCORD_DOWN)
            await fails(site, site.sign_in(W.PLAIN), "no-role", c.NO_STAFF_ROLE)
            site.set_cookie(W.auth.SESSION_COOKIE, W.make_session(W.PLAIN))
            await fails(site, site.get("/staff"), "no-role", c.NO_STAFF_ROLE)
            site.bot.ws = None
            await fails(site, site.get("/staff/login"), "standby", c.API_STANDBY)
        async with W.Site({}) as site:
            with patch.object(W, "BASE", ""):
                await fails(site, site.get("/staff/login"), "failed", c.SIGN_IN_OFF)


async def test_browser_errors_reach_the_log(estate):
    with website_settings() as W:
        async with W.Site() as site:
            good = {"code": c.WEB_UNKNOWN.id, "ref": "A1B2C3", "page": "/about", "where": "public.js:12"}

            async def send(status, body=None, **kw):
                with written_log() as out:
                    answer = await site.client.post("/api/browser-error", **({"json": body} if body is not None else kw))
                assert answer.status == status, (answer.status, body, await answer.text())
                return out
            out = await send(204, good)
            logged(out, c.WEB_UNKNOWN, "A1B2C3")
            assert re.search(r"❌  WEB-300 Browser\s+/about at public.js:12 · ref A1B2C3", out.file.getvalue()), out.file.getvalue()
            await send(204, good | {"where": ""})
            # Anyone can send this, so nothing but known values may reach the log.
            for bad in ({}, [], "x", 5, good | {"code": c.UNKNOWN.id}, good | {"ref": "A1B2C3\n"}, good | {"ref": 5}, good | {"page": "/evil"}, good | {"page": []},
                        good | {"where": "<b>"}, good | {"where": "a.js:1\nFAKE LINE"}, good | {"where": None}):
                assert "FAKE" not in (await send(400, bad)).file.getvalue()
            await send(400, data=b"{" * 10)
            await send(400, data=b'"' + b"x" * 5000 + b'"')
            for _ in range(40):
                last = await site.client.post("/api/browser-error", json=good)
            assert last.status == 429


# ── The pages, in the Chrome or Edge of this computer ─────────

def find_browser():
    import os
    import shutil
    folders = [os.environ.get(name, "") for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    places = [Path(f) / p for f in folders if f for p in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
    return next((str(p) for p in places if p.is_file()), None) or next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chrome", "msedge"))), None)


async def open_page(site, path):
    """The page as it looks after its scripts ran, and what was logged."""
    import html
    import tempfile
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile, written_log() as out:
        browser = await asyncio.create_subprocess_exec(
            find_browser(), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
            "--virtual-time-budget=4000", "--dump-dom", f"http://localhost:{site.client.port}{path}",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        page = (await asyncio.wait_for(browser.communicate(), 30))[0].decode("utf-8", "replace")
    assert "</html>" in page, page[:300]
    return html.unescape(page), out


def page_problem(page, code):
    """The reference that the page shows next to this code and its message."""
    found = re.search(rf"Code {code.id} · Reference ([0-9A-F]{{6}})", page)
    assert found and code.message in page, (code.id, re.findall(r"Code \S+", page), page[-1500:])
    return found[1]


async def test_pages_show_the_code(estate):
    from web.backend import data
    if not find_browser():
        print("SKIPPED: this computer has no Chrome or Edge")
        return
    with website_settings() as W, patch.object(W.auth, "LOCAL_TESTING", True):
        async with W.Site() as site:
            # The server fails: the page shows its code and the reference from the log.
            with patch.object(db, "SessionLocal", None):
                for path in ("/about", "/staff"):
                    page, out = await open_page(site, path)
                    logged(out, c.API_DB_NOT_READY, page_problem(page, c.API_DB_NOT_READY))

            # The page itself fails: it tells the server, so the log has the same reference.
            async def wrong_shape(self):
                return {"season": "winter"}
            with patch.object(data.SiteData, "_public", wrong_shape):
                page, out = await open_page(site, "/about")
                logged(out, c.WEB_UNKNOWN, page_problem(page, c.WEB_UNKNOWN))
                assert re.search(r"/about at \w+\.js:\d+", out.file.getvalue()), out.file.getvalue()

            # Something else answers, such as the tunnel.
            with patch.object(data.web, "json_response", lambda *a, **k: data.web.Response(text="<html>tunnel", content_type="text/html")):
                page_problem((await open_page(site, "/about"))[0], c.WEB_NETWORK_UNKNOWN)

            # Nobody answers.
            class HangUp(data.web.Response):
                async def prepare(self, request):
                    request.transport.abort()
            with patch.object(data.web, "json_response", lambda *a, **k: HangUp()):
                page_problem((await open_page(site, "/about"))[0], c.NO_CONNECTION)


async def test_the_sign_in_page_shows_the_code(estate):
    if not find_browser():
        return
    with website_settings() as W:
        async with W.Site() as site:
            page, _ = await open_page(site, f"/signin?error=failed&problem={c.SIGN_IN_DISCORD_DOWN.id}&ref=A1B2C3")
            assert page_problem(page, c.SIGN_IN_DISCORD_DOWN) == "A1B2C3"
            for bad in ("problem=<b>evil</b>&ref=A1B2C3", f"problem={c.SIGN_IN_REFUSED.id}&ref=<b>evil</b>", "problem=constructor&ref=A1B2C3", ""):
                page, _ = await open_page(site, f"/signin?error=failed&{bad}")
                assert "evil" not in page and "Reference" not in page and "Sign-in failed" in page, bad


def test_replies_never_hold_the_error_text():
    """An exception may only become text on its way to the log."""
    import ast
    to_log = re.compile(r"(log|_log|logger|logging|console|errors|codes|Problem|SignInFailed)\b.*|print")
    bad = []
    for file in (ROOT / "bot/cogs").rglob("*.py"):
        for handler in (n for n in ast.walk(ast.parse(file.read_text(encoding="utf-8"))) if isinstance(n, ast.ExceptHandler) and n.name):
            logged = {n for r in ast.walk(handler) if isinstance(r, ast.Call) and to_log.fullmatch(ast.unparse(r.func)) for n in ast.walk(r)}
            for text in (n for n in ast.walk(handler) if isinstance(n, ast.JoinedStr) and n not in logged):
                if any(isinstance(n, ast.Name) and n.id == handler.name for n in ast.walk(text)):
                    bad.append(f"{file.name}:{text.lineno}")
    assert not bad, bad


async def main(names):
    tests = {n: f for n, f in globals().items() if n.startswith("test_") and (not names or n in names)}
    failed = 0
    for name, test in tests.items():
        try:
            if inspect.iscoroutinefunction(test):
                logging.disable(logging.CRITICAL)
                estate = await Estate().open()
                await asyncio.wait_for(test(estate), 40)
                logging.disable(logging.NOTSET)
            else:
                test()
            print("ok ", name, flush=True)
        except Exception:
            import traceback
            failed += 1
            print("FAILED", name, "\n" + traceback.format_exc()[-1800:], flush=True)
    sys.stdout.flush()
    import os
    os._exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
