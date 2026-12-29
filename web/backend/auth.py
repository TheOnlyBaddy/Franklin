"""Discord sign-in, sessions and the staff check for Franklin's website."""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit

import aiohttp
import discord
from aiohttp import web

import config
from utils import error_codes as codes, errors
from utils.checks import STAFF_ROLES, check_is_staff
from utils.console import API

log = logging.getLogger(API)

AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
TOKEN_URL = "https://discord.com/api/oauth2/token"
USER_URL = "https://discord.com/api/v10/users/@me"

SESSION_COOKIE, SESSION_SECONDS = "franklin_session", 8 * 3600
STATE_COOKIE, STATE_SECONDS = "franklin_state", 600

DISCORD_TIMEOUT = 15
MEMBER_TIMEOUT = 5
NOT_MEMBER_SECONDS = 60
SIGN_INS_PER_MINUTE = 30
MAX_EXCHANGES = 5
MIN_SECRET_LENGTH = 32
UNKNOWN_MEMBER, UNKNOWN_USER = 10007, 10013

SIGNED_OUT, NOT_STAFF, UNAVAILABLE = "signed-out", "no-role", "standby"

# Switches sign-in off for testing on this PC. Only run_local.py sets it, in code. Never read it from
# a setting: a host could then be opened to everyone by mistake.
LOCAL_TESTING = False


def bind_host() -> str:
    return "127.0.0.1" if LOCAL_TESTING else "0.0.0.0"


class SignInFailed(Exception):
    """Carries a short reason that is safe to log, and the code that the person sees."""

    def __init__(self, reason: str, code=codes.SIGN_IN_UNKNOWN):
        super().__init__(reason)
        self.code = code


# ── Settings ──────────────────────────────────────────────────

@dataclass(frozen=True)
class Settings:
    base_url: str
    client_id: str
    client_secret: str = field(repr=False)
    session_secret: str = field(repr=False)

    @property
    def secure(self) -> bool:
        return self.base_url.startswith("https://")


def _clean_base_url(raw: str) -> str:
    """The public address, or "" when it is missing or not acceptable."""
    url = raw.strip().rstrip("/").lower()
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port  # reading .port raises on a bad one
    except ValueError:
        return ""
    if not host or "@" in parts.netloc or url != f"{parts.scheme}://{parts.netloc}":
        return ""
    local = parts.scheme == "http" and host in ("localhost", "127.0.0.1")
    return url if parts.scheme == "https" or local else ""


def base_url() -> str:
    return _clean_base_url(os.getenv("DASHBOARD_BASE_URL", ""))


def read_settings() -> tuple[Settings | None, list[str]]:
    """The settings, or None with the names of the ones that are missing or not usable."""
    values = {
        "DASHBOARD_BASE_URL": base_url(),
        "DASHBOARD_CLIENT_ID": os.getenv("DASHBOARD_CLIENT_ID", "").strip(),
        "DASHBOARD_CLIENT_SECRET": os.getenv("DASHBOARD_CLIENT_SECRET", "").strip(),
        "DASHBOARD_SESSION_SECRET": os.getenv("DASHBOARD_SESSION_SECRET", "").strip(),
    }
    if len(values["DASHBOARD_SESSION_SECRET"]) < MIN_SECRET_LENGTH:
        values["DASHBOARD_SESSION_SECRET"] = ""
    bad = [name for name, value in values.items() if not value]
    return (None if bad else Settings(*values.values())), bad


# ── Signed cookies ────────────────────────────────────────────

def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8", "surrogatepass"), b.encode("utf-8", "surrogatepass"))


def _signature(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), body.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()


def sign(secret: str, purpose: str, value: str, seconds: int) -> str:
    now = int(time.time())
    payload = json.dumps({"purpose": purpose, "value": value, "issued": now, "expires": now + seconds})
    body = base64.urlsafe_b64encode(payload.encode()).decode()
    return f"{body}.{_signature(secret, body)}"


def unsign(secret: str, purpose: str, cookie: str | None) -> str | None:
    """The signed value, or None if the cookie is missing, changed, expired or made for something else."""
    body, _, signature = (cookie or "").partition(".")
    if not _same(signature, _signature(secret, body)):
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(body))
        if payload["purpose"] == purpose and time.time() < payload["expires"]:
            return payload["value"]
    except (ValueError, KeyError, TypeError):
        pass
    return None


# ── Responses ─────────────────────────────────────────────────

def redirect(path: str) -> web.Response:
    """Send the visitor to one of our own pages. The address never comes from the request."""
    return web.Response(status=302, headers={"Location": base_url() + path})


CODES = {
    SIGNED_OUT: codes.SIGNED_OUT, NOT_STAFF: codes.NO_STAFF_ROLE, UNAVAILABLE: codes.API_STANDBY,
    "failed": codes.SIGN_IN_UNKNOWN, "too-many-requests": codes.API_TOO_MANY, "wrong-origin": codes.WRONG_ORIGIN, "local-only": codes.API_LOCAL_ONLY,
    "bad-request": codes.API_BAD_REQUEST, "not-found": codes.API_NOT_FOUND, "logs-unavailable": codes.LOG_NOT_READ,
}


def error(name: str, status: int, problem: errors.Problem | None = None) -> web.Response:
    """An answer with an error. Pass the problem when the log already has a line about it."""
    problem = problem or errors.problem(code=CODES[name])
    response = web.json_response({"error": name, "code": problem.code.id, "message": problem.code.message, "ref": problem.reference}, status=status)
    response["error"], response["problem"] = name, problem  # for the log
    return response


def to_sign_in(name: str, code=None) -> tuple[web.Response, errors.Problem]:
    """Send the visitor to the sign-in page, which shows the code. The log line needs the problem too."""
    problem = errors.problem(code=code or CODES[name])
    return redirect(f"/signin?error={name}&problem={problem.code.id}&ref={problem.reference}"), problem


def _cookie_options(secure: bool) -> dict:
    return {"path": "/", "httponly": True, "samesite": "Lax", "secure": secure}


def rank_of(member: discord.Member) -> str:
    """The name of the highest staff role. check_is_staff has already said yes."""
    for role in sorted(member.roles, key=lambda r: r.position, reverse=True):
        if role.id in config.ALL_STAFF or role.name in STAFF_ROLES:
            return role.name
    return "Owner" if member.guild.owner_id == member.id else "Administrator"


class Auth:
    def __init__(self, bot, get_proxy):
        self.bot = bot
        self.get_proxy = get_proxy
        self.local_testing = LOCAL_TESTING
        self._not_members: dict[int, float] = {}  # user ID -> when to ask Discord again
        self._used_states: dict[str, float] = {}  # state -> when it would have expired anyway
        self._recent: deque[float] = deque()
        self._exchanges = 0

    # ── Staff check ───────────────────────────────────────────

    def guild(self):
        """The server, or None unless Franklin is connected to Discord right now."""
        if getattr(self.bot, "stop_requested", False):  # /stop: his memory of the server is old from here on
            return None
        ws = getattr(self.bot, "ws", None)
        try:
            connected = self.bot.is_ready() and not self.bot.is_closed() and ws is not None and ws.open
        except AttributeError:  # half-made connection
            return None
        guild = self.bot.get_guild(config.GUILD_ID) if connected else None
        return None if guild is None or guild.unavailable else guild

    async def check_user(self, user_id: int) -> tuple[str | None, discord.Member | None]:
        """(None, member) for staff, otherwise (NOT_STAFF or UNAVAILABLE, None)."""
        guild = self.guild()
        if guild is None:
            return UNAVAILABLE, None
        member = guild.get_member(user_id)
        if member is None:
            if self._not_members.get(user_id, 0) > time.monotonic():
                return NOT_STAFF, None
            try:
                member = await asyncio.wait_for(guild.fetch_member(user_id), MEMBER_TIMEOUT)
            except Exception as err:
                if isinstance(err, discord.NotFound) and err.code in (UNKNOWN_MEMBER, UNKNOWN_USER):
                    self._remember(self._not_members, user_id, NOT_MEMBER_SECONDS)
                    return NOT_STAFF, None
                log.warning(f"  🌐  Website        : Could not look up a member ({type(err).__name__})")
                return UNAVAILABLE, None
        return (None, member) if check_is_staff(member) else (NOT_STAFF, None)

    async def check(self, request: web.Request) -> tuple[str | None, discord.Member | None]:
        """Who is asking? Every protected route calls this, on every request."""
        if self.local_testing:
            guild = self.guild()
            return await self.check_user(guild.owner_id) if guild else (UNAVAILABLE, None)
        settings, _ = read_settings()
        user_id = settings and unsign(settings.session_secret, "session", request.cookies.get(SESSION_COOKIE))
        if not user_id:
            return SIGNED_OUT, None
        return await self.check_user(int(user_id))

    @staticmethod
    def _remember(store: dict, key, seconds: float) -> None:
        now = time.monotonic()
        for old in [k for k, until in store.items() if until <= now]:
            del store[old]
        store[key] = now + seconds

    # ── Sign-in ───────────────────────────────────────────────

    def _too_many(self) -> web.Response | None:
        now = time.monotonic()
        while self._recent and self._recent[0] <= now - 60:
            self._recent.popleft()
        if len(self._recent) >= SIGN_INS_PER_MINUTE:
            return error("too-many-requests", 429)
        self._recent.append(now)
        return None

    async def login(self, request: web.Request) -> web.Response:
        if self.local_testing:
            return redirect("/staff")
        if refused := self._too_many():
            return refused
        settings, _ = read_settings()
        if settings is None:
            response, problem = to_sign_in("failed", codes.SIGN_IN_OFF)
            log.info("⛔ Sign-in : Refused (settings are missing)", extra=problem.extra)
            return response
        if self.guild() is None:
            return self._refuse(UNAVAILABLE)
        state = secrets.token_urlsafe(32)
        query = urlencode({
            "response_type": "code",
            "client_id": settings.client_id,
            "scope": "identify",
            "state": state,
            "redirect_uri": f"{settings.base_url}/staff/callback",
        })
        response = web.Response(status=302, headers={"Location": f"{AUTHORIZE_URL}?{query}"})
        response.set_cookie(STATE_COOKIE, sign(settings.session_secret, "state", state, STATE_SECONDS),
                            max_age=STATE_SECONDS, **_cookie_options(settings.secure))
        return response

    async def callback(self, request: web.Request) -> web.Response:
        try:
            response = self._too_many() or await self._finish(request)
        except SignInFailed as reason:
            response, problem = to_sign_in("failed", reason.code)
            log.warning(f"❌ Sign-in : Failed ({reason})", extra=problem.extra)
        self._drop_cookie(response, STATE_COOKIE)  # a state is good for one try
        return response

    @staticmethod
    def _refuse(reason: str) -> web.Response:
        response, problem = to_sign_in(reason)
        log.info(f"⛔ Sign-in : Refused ({reason})", extra=problem.extra)
        return response

    async def _finish(self, request: web.Request) -> web.Response:
        settings, _ = read_settings()
        if settings is None:
            raise SignInFailed("sign-in is off", codes.SIGN_IN_OFF)

        expected = unsign(settings.session_secret, "state", request.cookies.get(STATE_COOKIE))
        if not expected or not _same(expected, request.query.get("state", "")):
            raise SignInFailed("state did not match", codes.SIGN_IN_EXPIRED)
        if self._used_states.get(expected, 0) > time.monotonic():
            raise SignInFailed("state was used before", codes.SIGN_IN_EXPIRED)
        self._remember(self._used_states, expected, STATE_SECONDS)

        if "error" in request.query:
            raise SignInFailed("cancelled at Discord", codes.SIGN_IN_CANCELLED)
        code = request.query.get("code")
        if not code:
            raise SignInFailed("no code")
        if self.guild() is None:
            return self._refuse(UNAVAILABLE)

        if self._exchanges >= MAX_EXCHANGES:
            return error("too-many-requests", 429)
        self._exchanges += 1
        try:
            user_id = await asyncio.wait_for(self._ask_discord(settings, code), DISCORD_TIMEOUT)
        except asyncio.TimeoutError:
            raise SignInFailed("Discord was too slow", codes.SIGN_IN_DISCORD_DOWN) from None
        except (aiohttp.ClientError, OSError) as err:
            raise SignInFailed(f"could not reach Discord, {type(err).__name__}", codes.SIGN_IN_DISCORD_DOWN) from None
        except ValueError as err:
            raise SignInFailed(f"odd answer from Discord, {type(err).__name__}") from None
        finally:
            self._exchanges -= 1

        problem, member = await self.check_user(user_id)
        if problem:
            return self._refuse(problem)
        log.info(f"🔑 Sign-in : {member.display_name} signed in")
        response = redirect("/staff")
        response.set_cookie(SESSION_COOKIE, sign(settings.session_secret, "session", str(user_id), SESSION_SECONDS),
                            max_age=SESSION_SECONDS, **_cookie_options(settings.secure))
        return response

    async def _ask_discord(self, settings: Settings, code: str) -> int:
        """Swap the code for the person's Discord ID. The access token never leaves this function."""
        async with aiohttp.ClientSession() as session:
            token = await self._json(session.post(TOKEN_URL, proxy=self.get_proxy(), allow_redirects=False, data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": f"{settings.base_url}/staff/callback",
                "client_id": settings.client_id,
                "client_secret": settings.client_secret,
            }), "access_token")
            user_id = await self._json(session.get(USER_URL, proxy=self.get_proxy(), allow_redirects=False,
                                                   headers={"Authorization": f"Bearer {token}"}), "id")
        if not (user_id.isascii() and user_id.isdigit()):
            raise SignInFailed("odd answer from Discord")
        return int(user_id)

    @staticmethod
    async def _json(call, key: str) -> str:
        async with call as response:
            if response.status != 200:
                down = response.status >= 500 or response.status == 429
                raise SignInFailed(f"Discord answered {response.status}", codes.SIGN_IN_DISCORD_DOWN if down else codes.SIGN_IN_REFUSED)
            data = await response.json(content_type=None)
        value = data.get(key) if isinstance(data, dict) else None
        if not isinstance(value, str) or not value:
            raise SignInFailed("odd answer from Discord")
        return value

    # ── Sign-out ──────────────────────────────────────────────

    async def logout(self, request: web.Request) -> web.Response:
        origin = request.headers.get("Origin")
        if origin is not None and origin != base_url():
            return error("wrong-origin", 403)
        response = web.Response(status=204)
        self.end_session(response)
        log.info("👋 Sign-out : A staff member signed out")
        return response

    def end_session(self, response: web.Response) -> None:
        self._drop_cookie(response, SESSION_COOKIE)

    @staticmethod
    def _drop_cookie(response: web.Response, name: str) -> None:
        response.del_cookie(name, **_cookie_options(base_url().startswith("https://")))
