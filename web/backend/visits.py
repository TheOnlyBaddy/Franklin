"""Writes one log line for each page visit and dashboard request. Never the address behind "?", an ID or who asked."""
import asyncio
import logging

from aiohttp import web

from utils.console import API, WEB

api, site = logging.getLogger(API), logging.getLogger(WEB)

MONITOR_PATHS = {"/", "/health", "/ping"}  # uptime monitors use these, so they are left alone
SLOW_MS = 2000
QUIET_SECONDS = 300       # the dashboard refreshes itself, so good answers are not repeated for this long
PAGE_DONE_SECONDS = 1     # no new file for this long: the page has loaded

PAGES = {"/about": ("🏠", "Public page"), "/staff": ("🗝️", "Staff page"), "/signin": ("🚪", "Sign-in page")}
SECTIONS = {
    "/api/overview": ("📊", "Overview"),
    "/api/members": ("👥", "Members"),
    "/api/members/search": ("👥", "Member search"),
    "/api/members/{id}/case": ("👥", "Case file"),
    "/api/moderation": ("🛡️", "Moderation"),
    "/api/community": ("🎉", "Community"),
    "/api/franklin": ("🐶", "Franklin"),
}
# A good answer from these is only worth a line when it was slow.
OTHERS = {
    "/api/public": ("🌐", "Public data"), "/api/me": ("🔑", "Session"), "/logs": ("📋", "Log file"),
    "/staff/login": ("🔑", "Sign-in"), "/staff/callback": ("🔑", "Sign-in"), "/staff/logout": ("👋", "Sign-out"),
    "/api/browser-error": ("🖼️", "Browser report"),
}
REFUSED = {"signed-out", "no-role", "standby", "local-only", "too-many-requests", "wrong-origin"}
ALREADY_LOGGED = "server-error"


def _took(ms: float) -> str:
    return f"{'🐢' if ms > SLOW_MS else '✅'} {{}}{ms:.0f} ms"


class Visits:
    def __init__(self):
        self._quiet_until: dict[str, float] = {}  # section -> when its next good answer is logged again
        self._loading: dict[tuple, dict] = {}     # visitor -> the page that is loading. Only in memory, never logged

    @web.middleware
    async def middleware(self, request: web.Request, handler):
        if request.path in MONITOR_PATHS:
            return await handler(request)
        started = asyncio.get_running_loop().time()
        try:
            response = await handler(request)
        except web.HTTPException as err:  # aiohttp's own 404 and 405
            self._report(request, err.status, "", started, {})
            raise
        problem = response.get("problem")
        self._report(request, response.status, response.get("error", ""), started, problem.extra if problem else {})
        return response

    def _report(self, request: web.Request, status: int, reason: str, started: float, extra: dict) -> None:
        now = asyncio.get_running_loop().time()
        resource = request.match_info.route.resource
        path = resource.canonical if resource else ""  # "/api/members/{id}/case", so without the ID
        icon, name = PAGES.get(path) or SECTIONS.get(path) or OTHERS.get(path) or ("", "")
        if reason == ALREADY_LOGGED:
            return
        if reason in REFUSED:
            api.info(f"⛔ {name or 'Website'} : Refused ({reason})", extra=extra)
        elif status >= 400 and name:
            api.log(logging.ERROR if status >= 500 else logging.WARNING, f"❌ {name} : {status} {reason}".rstrip(), extra=extra)
        elif status >= 400:
            # raw_path is still encoded, so nobody can put a line break in the log. It ends with the query string.
            site.warning("%s", f"{status} {request.raw_path.partition('?')[0][:100]}", extra={"mark": "❌", **extra})
        elif status in (200, 304) and path in PAGES:
            self._page(request, path, started, now)
        elif path in SECTIONS or path in OTHERS:
            ms = (now - started) * 1000
            if ms > SLOW_MS or path in SECTIONS and self._quiet_until.get(path, 0) <= now:
                self._quiet_until[path] = now + QUIET_SECONDS
                api.info(f"{icon} {name} : {_took(ms).format('')}")
        elif status < 400 and (visit := self._loading.get(self._visitor(request))):
            self._add_file(visit, now)

    @staticmethod
    def _visitor(request: web.Request) -> tuple:
        headers = request.headers
        return request.remote, headers.get("CF-Connecting-IP"), headers.get("User-Agent")

    def _page(self, request: web.Request, path: str, started: float, now: float) -> None:
        visitor = self._visitor(request)
        if visitor in self._loading:  # went to another page before this one was finished
            self._finish(visitor)
        visit = self._loading[visitor] = {"visitor": visitor, "path": path, "started": started, "files": 0, "timer": None}
        self._add_file(visit, now)

    def _add_file(self, visit: dict, now: float) -> None:
        visit["files"] += 1
        visit["last"] = now
        if visit["timer"]:
            visit["timer"].cancel()
        visit["timer"] = asyncio.get_running_loop().call_later(PAGE_DONE_SECONDS, self._finish, visit["visitor"])

    def _finish(self, visitor: tuple) -> None:
        visit = self._loading.pop(visitor)
        visit["timer"].cancel()
        icon, name = PAGES[visit["path"]]
        files = f"{visit['files']} file{'' if visit['files'] == 1 else 's'} · "
        site.info(f"{icon} {name} : {_took((visit['last'] - visit['started']) * 1000).format(files)}")
