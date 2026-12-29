"""Adds Franklin's website to the bot's web server. View only: nothing here changes Discord or the database."""
import json
import logging
import re
import time
from collections import deque
from pathlib import Path

from aiohttp import web

from utils import console, error_codes as codes, errors
from web.backend.auth import NOT_STAFF, SIGNED_OUT, UNAVAILABLE, Auth, base_url, error, rank_of, read_settings, redirect, to_sign_in
from web.backend.data import SiteData, season
from web.backend.visits import MONITOR_PATHS, Visits

log, site = logging.getLogger(console.API), logging.getLogger(console.WEB)

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
PAGES = Path(__file__).resolve().parent / "pages"  # only sent after a sign-in check
THIS_COMPUTER = re.compile(r"(?:localhost|127\.0\.0\.1)(?::\d+)?", re.I)

# Set here because the Windows registry can give Python the wrong type for .js.
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
}

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

REPORTS_PER_MINUTE, REPORT_BYTES = 20, 300
REPORT_PAGES = ("/about", "/signin", "/staff")
BROWSER_CODES = {code.id: code for code in codes.ALL.values() if code.id.startswith("WEB")}

STATUS = {SIGNED_OUT: 401, NOT_STAFF: 403, UNAVAILABLE: 503}


def _is_private(path: str) -> bool:
    return path in ("/staff", "/logs") or path.startswith(("/staff/", "/api/")) and path != "/api/public"


def _add_headers(request: web.Request, response: web.StreamResponse) -> None:
    response.headers.update(SECURITY_HEADERS)
    response.headers["Cache-Control"] = "no-store" if _is_private(request.path) else "no-cache"


def _not_there(request: web.Request, err: web.HTTPException) -> web.Response:
    missing = err.status == 404
    if request.path.startswith("/api/") or not missing:
        response = error("not-found" if missing else "bad-request", err.status)
    else:
        problem = errors.problem(code=codes.PAGE_NOT_FOUND)
        response = web.Response(status=404, text=problem.plain)
        response["problem"] = problem
    if "Allow" in err.headers:
        response.headers["Allow"] = err.headers["Allow"]
    return response


@web.middleware
async def website_headers(request: web.Request, handler):
    if request.path in MONITOR_PATHS:
        return await handler(request)
    try:
        response = await handler(request)
    except web.HTTPException as err:  # aiohttp's own 404 and 405
        response = _not_there(request, err)
    except Exception as err:
        # Not the message: it could hold a code, a token or a cookie.
        problem = errors.problem(err, logger=console.API)
        log.error(f"  ❌  Website        : A page failed {errors.place(err)}", extra=problem.extra)
        response = error("server-error", 500, problem)
    _add_headers(request, response)
    return response


@web.middleware
async def only_this_computer(request: web.Request, handler):
    """With sign-in off, a tunnel on this PC must not open the dashboard to others."""
    hosts = request.headers.getall("Host", [])
    if len(hosts) != 1 or not THIS_COMPUTER.fullmatch(hosts[0]):
        return error("local-only", 403)
    return await handler(request)


def _send(file: Path):
    async def handler(request: web.Request) -> web.FileResponse:
        return web.FileResponse(file, headers={"Content-Type": CONTENT_TYPES[file.suffix]})
    return handler


def _files(folder: str) -> dict[str, Path]:
    return {file.name: file for file in (FRONTEND / folder).iterdir() if file.is_file() and file.suffix in CONTENT_TYPES}


def register(app: web.Application, bot, get_proxy, logs_handler) -> None:
    """Add the pages, the sign-in routes and the security headers to the bot's web server."""
    auth = Auth(bot, get_proxy)
    reports = deque()  # when the last browser errors came in
    get = app.router.add_get

    # aiohttp's access log writes the whole address, and Discord puts the sign-in code in it.
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    app.middlewares.append(Visits().middleware)  # first, so it sees what the others refuse
    if auth.local_testing:
        app.middlewares.append(only_this_computer)  # before the rest, so it covers every address
    app.middlewares.append(website_headers)

    def staff_only(handler):
        async def guarded(request: web.Request) -> web.StreamResponse:
            problem, member = await auth.check(request)
            return error(problem, STATUS[problem]) if problem else await handler(request, member)
        return guarded

    async def staff_page(request: web.Request) -> web.StreamResponse:
        problem, _ = await auth.check(request)
        if problem is None:
            return await _send(PAGES / "staff.html")(request)
        response = redirect("/signin")
        if problem != SIGNED_OUT:
            response, response_problem = to_sign_in(problem)
            response["problem"] = response_problem
        response["error"] = problem  # for the log
        if problem == NOT_STAFF:
            auth.end_session(response)
        return response

    async def signin_page(request: web.Request) -> web.StreamResponse:
        # With an error the page must show, or it and /staff would send the visitor back and forth.
        if auth.local_testing and "error" not in request.query:
            return redirect("/staff")
        return await _send(FRONTEND / "signin.html")(request)

    async def me(request: web.Request, member) -> web.Response:
        return web.json_response({"name": member.display_name, "rank": rank_of(member)})

    async def logs(request: web.Request, member) -> web.StreamResponse:
        response = await logs_handler(request)
        return error("logs-unavailable", 500) if response.status >= 500 else response

    async def browser_error(request: web.Request) -> web.Response:
        """A page tells that its script failed. Anyone can send this, so only known values reach the log."""
        now = time.monotonic()
        while reports and reports[0] <= now - 60:
            reports.popleft()
        if len(reports) >= REPORTS_PER_MINUTE:
            return error("too-many-requests", 429)
        reports.append(now)
        body = await request.content.read(REPORT_BYTES + 1)
        try:
            sent = json.loads(body) if len(body) <= REPORT_BYTES else {}
            code, ref, page, where = (sent[name] for name in ("code", "ref", "page", "where"))
            known = (code in BROWSER_CODES and page in REPORT_PAGES and re.fullmatch(r"[0-9A-F]{6}", ref, re.A)
                     and re.fullmatch(r"(?:[\w-]{1,40}\.js:\d{1,6})?", where, re.A))
        except (ValueError, KeyError, TypeError):
            known = False
        if not known:
            return error("bad-request", 400)
        site.error(f"❌ Browser : {page}{f' at {where}' if where else ''}", extra={"code": BROWSER_CODES[code], "ref": ref})
        return web.Response(status=204)

    # Every public file gets its own route, so no part of an address is ever used as a file path.
    get("/about", _send(FRONTEND / "about.html"))
    get("/signin", signin_page)
    get("/commands.json", _send(FRONTEND / "commands.json"))
    for folder in ("css", "js", "assets"):
        for name, file in _files(folder).items():
            get(f"/{folder}/{name}", _send(file))

    get("/staff", staff_page)
    get("/staff/login", auth.login)
    get("/staff/callback", auth.callback)
    app.router.add_post("/staff/logout", auth.logout)
    get("/api/me", staff_only(me))
    SiteData(bot, auth.guild).add_routes(app, staff_only)
    get("/logs", staff_only(logs))
    app.router.add_post("/api/browser-error", browser_error)

    _, bad = read_settings()
    if bad:
        log.warning(f"  🌐  Website        : Staff sign-in is off. Missing or not valid: {', '.join(bad)}", extra={"code": codes.SIGN_IN_OFF})


def announce(port, database_problem: str = "") -> bool:
    """Say in the log what the website has ready, and return if its pages are. Called once, when its server runs and the database was tried."""
    from web.backend import auth

    console.heading("⚙️", "ESTATE BACKEND", console.API)
    if database_problem:
        console.failed("Database link", database_problem, console.API, code=codes.API_DB_DOWN)
    else:
        console.done("Database link", console.API)
    console.done("API routes", console.API)
    _, bad = read_settings()
    if auth.LOCAL_TESTING:
        console.done("Staff sign-in · OFF (local testing)", console.API)
    elif bad:
        console.failed("Staff sign-in", "off, settings are missing", console.API, logging.WARNING, code=codes.SIGN_IN_OFF)
    else:
        console.done("Staff sign-in", console.API)
    if not database_problem:
        console.heading("🚀", f"BACKEND READY · port {port}", console.API)
    console.status("Back", "down" if database_problem else "ready")

    console.heading("🖼️", "ESTATE FRONTEND", console.WEB)
    missing = [file.name for file in (FRONTEND / "about.html", FRONTEND / "signin.html", FRONTEND / "commands.json", PAGES / "staff.html")
               if not file.is_file()]
    if missing:
        console.failed("Pages", f"missing: {', '.join(missing)}", console.WEB, code=codes.PAGE_FILES_MISSING)
    else:
        console.done("Pages", console.WEB)
    console.done(f"Styles and scripts · {len(_files('css')) + len(_files('js'))} files", console.WEB)
    console.done(f"Season · {season()}", console.WEB)
    if not missing:
        console.heading("🚀", f"FRONTEND READY · {base_url() or f'http://localhost:{port}'}", console.WEB)
    console.status("Front", "down" if missing else "ready")
    return not missing
