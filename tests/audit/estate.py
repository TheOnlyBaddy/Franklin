"""A fake Discord for the audit. The bot, its cogs and every py-cord object are real; only the two functions that
send requests are replaced. The fake refuses what the real Discord refuses (too long, empty, wrong permissions).
Nothing here can reach the internet: connections to anything but this PC are refused.
"""
import asyncio
import itertools
import json
import logging
import os
import re
import socket
import tempfile
from datetime import datetime, timedelta, timezone

_folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + os.path.join(_folder.name, "audit.db").replace("\\", "/")
for name in ("GEMINI_API_KEY", "INSTANCE_NAME"):
    os.environ[name] = ""

_connect, _connect_ex = socket.socket.connect, socket.socket.connect_ex


def _only_here(real):
    def connect(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise ConnectionRefusedError("the audit has no internet")
        return real(self, address)
    return connect


socket.socket.connect, socket.socket.connect_ex = _only_here(_connect), _only_here(_connect_ex)
_getaddrinfo = socket.getaddrinfo


def _no_dns(host, *args, **kwargs):
    if host not in ("127.0.0.1", "::1", "localhost", None):
        raise socket.gaierror("the audit has no internet")
    return _getaddrinfo(host, *args, **kwargs)


socket.getaddrinfo = _no_dns

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False  # the audit never opens .env
# Every channel and role setting gets its own number, as on the real server.
with open(os.path.join(os.path.dirname(__file__), "..", "..", "bot", "config.py"), encoding="utf-8") as f:
    for number, name in enumerate(dict.fromkeys(re.findall(r'_int\("((?!GUILD|RADIO|WEST|NON_|DISCORD)[A-Z0-9_]+)"\)', f.read()))):
        os.environ[name] = str(1300000000000000000 + number * 1000)

import discord  # noqa: E402
from discord.webhook.async_ import AsyncWebhookAdapter  # noqa: E402

import config  # noqa: E402
import main as program  # noqa: E402
from database import db  # noqa: E402

POSTGRES = "postgresql+asyncpg://audit@127.0.0.1:54329/"  # a throwaway server on this PC, used when AUDIT_PG is set


async def throwaway_postgres():
    """A new empty database for this run."""
    import asyncpg
    connection = await asyncpg.connect(POSTGRES.replace("+asyncpg", "") + "postgres")
    name = f"audit_{os.getpid()}"
    await connection.execute(f"DROP DATABASE IF EXISTS {name}")
    await connection.execute(f"CREATE DATABASE {name}")
    await connection.close()
    os.environ["DATABASE_URL"] = POSTGRES + name


assert "sqlite" in os.environ["DATABASE_URL"]
GUILD = config.GUILD_ID = 900000000000000001
BOT, OWNER, GODFATHER, LAWYER, SOLDIER, MEMBER, OTHER = range(700000000000000001, 700000000000000008)
STAFF = [("GODFATHER", "The Godfather"), ("UNDERBOSS", "The Underboss"), ("CONSIGLIERE", "The Consigliere"), ("LAWYER", "The Lawyer"),
         ("ENFORCER", "The Enforcer"), ("SOLDIER", "The Soldier"), ("ASSOCIATE", "The Associate"), ("PROSPECT", "The Prospect")]
ids = itertools.count(1400000000000000000, 1000)
REAL_SLEEP = asyncio.sleep


async def quick_sleep(seconds, result=None):
    return await REAL_SLEEP(min(seconds, 0.02), result)


def stamp(ago=timedelta()):
    return (datetime.now(timezone.utc) - ago).isoformat()


class Refused(Exception):
    pass


def text(where, value, limit, empty_ok=True):
    if value is None:
        return 0
    if len(value) > limit:
        raise Refused(f"{where}: {len(value)} characters, Discord allows {limit}")
    if not value.strip() and not empty_ok:
        raise Refused(f"{where}: empty")
    return len(value)


def check_embed(e):
    total = text("embed title", e.get("title"), 256) + text("embed description", e.get("description"), 4096)
    total += text("embed footer", (e.get("footer") or {}).get("text"), 2048) + text("embed author", (e.get("author") or {}).get("name"), 256)
    if len(e.get("fields", [])) > 25:
        raise Refused(f"embed: {len(e['fields'])} fields, Discord allows 25")
    for f in e.get("fields", []):
        total += text(f"embed field name {f['name'][:20]!r}", f["name"], 256, False) + text(f"embed field {f['name'][:30]!r}", f["value"], 1024, False)
    for part in ("image", "thumbnail"):
        url = (e.get(part) or {}).get("url")
        if url is not None and not re.match(r"(https?|attachment)://", str(url)):
            raise Refused(f"embed {part}: not a web address")
    url = e.get("url")
    if url and not re.match(r"https?://", url):
        raise Refused("embed url: not a web address")
    if total == 0 and not any(e.get(k) for k in ("image", "thumbnail", "fields", "url")):
        raise Refused("embed: empty")
    return total


def check_components(rows):
    seen = set()
    if len(rows) > 5:
        raise Refused("more than 5 rows of buttons")
    for row in rows:
        width = 0
        for c in row.get("components", []):
            width += 5 if c["type"] in (3, 5, 6, 7, 8) else 1
            if cid := c.get("custom_id"):
                text("custom_id", cid, 100, False)
                if cid in seen:
                    raise Refused(f"custom_id {cid!r} is used twice")
                seen.add(cid)
            if c["type"] == 2:
                text("button label", c.get("label"), 80)
                if not c.get("label") and not c.get("emoji"):
                    raise Refused("button without label or emoji")
                if c.get("url") and not re.match(r"(https?|discord)://", c["url"]):
                    raise Refused("button url: not a web address")
            if c["type"] == 3:
                text("menu placeholder", c.get("placeholder"), 150)
                if not 1 <= len(c["options"]) <= 25:
                    raise Refused(f"menu with {len(c['options'])} options")
                values = [o["value"] for o in c["options"]]
                if len(set(values)) != len(values):
                    raise Refused("menu with the same value twice")
                for o in c["options"]:
                    text("menu option", o["label"], 100, False), text("menu value", o["value"], 100, False), text("menu text", o.get("description"), 100)
                if c.get("max_values", 1) > len(c["options"]):
                    raise Refused("menu max_values is higher than its options")
        if width > 5:
            raise Refused("more than 5 buttons in a row")


def check_message(p, files=False, edit=False):
    text("message", p.get("content"), 2000)
    embeds = p.get("embeds") or []
    if len(embeds) > 10:
        raise Refused(f"{len(embeds)} embeds, Discord allows 10")
    if sum(check_embed(e) for e in embeds) > 6000:
        raise Refused("embeds: over 6000 characters together")
    check_components(p.get("components") or [])
    if not edit and not ((p.get("content") or "").strip() or embeds or files or p.get("components") or p.get("sticker_ids") or p.get("poll")):
        raise Refused("empty message")


class Discord:
    """What Discord knows, and what was asked of it."""

    def __init__(self):
        self.log, self.refused, self.unknown, self.messages = [], [], set(), {}
        self.pings = []         # public texts that would ping everyone
        self.answered = {}      # interaction token -> "thinking" or "answered"
        self.fail = None        # (method, path) -> (status, code) or None
        self.bans, self.history = set(), {}

    def error(self, status, code, message):
        kind = {403: discord.Forbidden, 404: discord.NotFound}.get(status, discord.HTTPException if status < 500 else discord.DiscordServerError)

        class Response:
            reason = "fake"
        Response.status = status
        return kind(Response(), {"code": code, "message": message})

    def message(self, channel, p, author=BOT, extra=None):
        m = {"id": str(next(ids)), "channel_id": str(channel), "author": user(author), "content": p.get("content") or "", "timestamp": stamp(),
             "edited_timestamp": None, "tts": False, "mention_everyone": False, "mentions": [], "mention_roles": [], "attachments": [],
             "embeds": p.get("embeds") or [], "components": p.get("components") or [], "pinned": False, "type": 0, "flags": p.get("flags") or 0,
             "guild_id": str(GUILD), **(extra or {})}
        self.messages[m["id"]] = m
        self.history.setdefault(str(channel), []).append(m)
        return m

    def check(self, method, path, p, files, public=True):
        if path.endswith("/threads"):
            return
        if "/messages" in path or "/callback" in path or path.startswith("/webhooks"):
            check_message(p, files, edit=method == "PATCH" or "/callback" in path)  # callbacks are checked again below
            content, allowed = p.get("content") or "", p.get("allowed_mentions")
            if public and re.search(r"@(everyone|here)", content) and (allowed is None or "everyone" in allowed.get("parse", [])):
                self.pings.append((path, content[:120]))

    async def http(self, route, files, form, kwargs):
        method, path = route.method, route.url.split("/api/v", 1)[1].split("/", 1)[1]
        path = "/" + path.split("?")[0]
        p = kwargs.get("json") or {}
        if form:
            for part in form:
                if part["name"] == "payload_json":
                    p = json.loads(part["value"])
        self.log.append((method, path, p, kwargs.get("reason")))
        if self.fail and (bad := self.fail(method, path)):
            raise self.error(*bad, "the audit refuses this")
        try:
            if kwargs.get("reason"):
                text("audit log reason", kwargs["reason"], 512)
            return self.answer(method, path, p, files or form, kwargs)
        except Refused as why:
            self.refused.append(f"{method} {re.sub(r'[0-9]{15,}', '#', path)}: {why}")
            raise self.error(400, 50035, f"Invalid Form Body: {why}") from None

    def answer(self, method, path, p, files, kwargs):
        def match(pattern):
            return re.fullmatch(pattern, path)
        self.check(method, path, p, files) if method in ("POST", "PATCH") and not path.endswith("bulk-delete") else None
        if m := match(r"/channels/(\d+)/messages"):
            if method == "POST":
                return self.message(m[1], p)
            found = list(reversed(self.history.get(m[1], [])))
            params = kwargs.get("params") or {}
            if before := params.get("before"):
                found = [x for x in found if int(x["id"]) < int(before)]
            if (after := params.get("after")) is not None:
                return [x for x in found if int(x["id"]) > int(after)][-int(params.get("limit", 50)):]  # the page right after it
            return found[:int(params.get("limit", 50))]
        if match(r"/channels/\d+/messages/bulk-delete"):
            if not 2 <= len(p["messages"]) <= 100:
                raise Refused("bulk delete needs 2 to 100 messages")
            return None
        if m := match(r"/channels/(\d+)/messages/(\d+)"):
            if m[2] not in self.messages:
                raise self.error(404, 10008, "Unknown Message")
            if method == "DELETE":
                self.history[m[1]] = [x for x in self.history.get(m[1], []) if x["id"] != m[2]]
                return self.messages.pop(m[2]) and None
            if method == "PATCH":
                self.messages[m[2]].update({k: v for k, v in p.items() if k in ("content", "embeds", "components") and v is not None})
            return self.messages[m[2]]
        if m := match(r"/channels/(\d+)/messages/(\d+)/threads") or match(r"/channels/(\d+)/threads"):
            text("thread name", p.get("name"), 100, False)
            return thread(p["name"], m[1], p.get("type", 11))
        if "/reactions" in path:
            return [] if method == "GET" else None
        if match(r"/channels/\d+/thread-members.*") or match(r"/channels/\d+/(typing|pins.*|permissions/\d+)"):
            return [] if method == "GET" else None
        if m := match(r"/channels/(\d+)/webhooks"):
            return [] if method == "GET" else {"id": str(next(ids)), "type": 1, "token": "x" * 20, "channel_id": m[1], "guild_id": str(GUILD), "name": "x"}
        if match(r"/channels/\d+/threads/archived/.*"):
            return {"threads": [], "members": [], "has_more": False}
        if m := match(r"/channels/(\d+)"):
            if method == "PATCH":
                text("channel topic", p.get("topic"), 1024), text("channel name", p.get("name"), 100)
                if not 0 <= (p.get("rate_limit_per_user") or 0) <= 21600:
                    raise Refused("slowmode")
            for c in CHANNELS:
                if c["id"] == m[1]:
                    return {**c, "guild_id": str(GUILD), **p}
            return thread("t", str(CHANNELS[0]["id"]), 11, m[1])
        if m := match(r"/guilds/\d+/members/(\d+)"):
            if method == "PATCH":
                text("nickname", p.get("nick"), 32)
                until = p.get("communication_disabled_until")
                if until and datetime.fromisoformat(until) > datetime.now(timezone.utc) + timedelta(days=28):
                    raise Refused("timeout: longer than 28 days")
                if until and datetime.fromisoformat(until) < datetime.now(timezone.utc):
                    self.refused.append("timeout ends in the past, so Discord does nothing")
            if method == "DELETE":
                return None
            found = next((x for x in MEMBERS if x["user"]["id"] == m[1]), None)
            if not found:
                raise self.error(404, 10007, "Unknown Member")
            return found
        if m := match(r"/guilds/\d+/bans/(\d+)"):
            if method == "PUT":
                seconds = p.get("delete_message_seconds", (p.get("delete_message_days") or 0) * 86400)
                if not 0 <= seconds <= 604800:
                    raise Refused(f"ban: delete {seconds / 86400:g} days of messages, Discord allows 0 to 7")
                self.bans.add(m[1])
            elif m[1] not in self.bans:
                raise self.error(404, 10026, "Unknown Ban")
            else:
                self.bans.discard(m[1])
            return None
        if match(r"/guilds/\d+/members/\d+/roles/\d+"):
            return None
        if match(r"/guilds/\d+/audit-logs"):
            return {"audit_log_entries": [], "users": [], "webhooks": [], "integrations": [], "threads": [], "application_commands": [],
                    "auto_moderation_rules": [], "guild_scheduled_events": []}
        if match(r"/guilds/\d+/channels"):
            text("channel name", p.get("name"), 100, False), text("channel topic", p.get("topic"), 1024)
            return channel(p["name"], p.get("type", 0))
        if match(r"/guilds/\d+/threads/active"):
            return {"threads": [], "members": []}
        if match(r"/guilds/\d+/(invites|webhooks|emojis|bans|scheduled-events|stickers|integrations)") and method == "GET":
            return []
        if match(r"/guilds/\d+/roles(/\d+)?"):
            return role("x", 5)
        if match(r"/users/@me/channels"):
            return {"id": str(next(ids)), "type": 1, "last_message_id": None, "recipients": [user(int(p["recipient_id"]))]}
        if m := match(r"/users/(\d+)"):
            if int(m[1]) not in range(BOT, OTHER + 1):
                raise self.error(404, 10013, "Unknown User")
            return user(int(m[1]))
        if match(r"/webhooks/\d+/[^/]+"):
            return self.message(1, p)
        self.unknown.add(f"{method} {re.sub(r'[0-9]{15,}', '#', path)}")
        return {}

    async def webhook(self, route, payload, multipart, files):
        method, path = route.method, "/" + route.url.split("/api/v", 1)[1].split("/", 1)[1].split("?")[0]
        p = dict(payload or {})
        for part in multipart or []:
            if part["name"] == "payload_json":
                p = json.loads(part["value"])
        self.log.append((method, path, p, None))
        token = path.split("/")[3]
        try:
            if path.endswith("/callback"):
                data = p.get("data") or {}
                if self.answered.get(token):
                    raise self.error(400, 40060, "Interaction has already been acknowledged")
                if p["type"] == 9:
                    check_modal(data)
                elif p["type"] in (4, 7):
                    self.check(method, path, data, bool(files), public=not (data.get("flags") or 0) & 64)
                    if p["type"] == 4:
                        check_message(data, bool(files))
                self.answered[token] = "thinking" if p["type"] == 5 else "answered"
                m = self.message(COMMANDS_CHANNEL, data) if p["type"] in (4, 5) else None
                if m:
                    self.messages[token] = m
                elif p["type"] == 7 and token in self.messages:
                    self.messages[token].update({k: v for k, v in data.items() if k in ("content", "embeds", "components") and v is not None})
                return {"interaction": {"id": "1", "type": 2, "response_message_id": m["id"] if m else None, "response_message_loading": False,
                                        "response_message_ephemeral": False, "channel_id": str(COMMANDS_CHANNEL)},
                        "resource": {"type": p["type"], **({"message": m} if m else {})}}
            if token.startswith("i-") and not self.answered.get(token):
                raise self.error(404, 10015, "Unknown Webhook")
            if method == "DELETE":
                return None
            if method in ("POST", "PATCH"):
                self.check(method, path, p, bool(files), public=not (p.get("flags") or 0) & 64)
                self.answered[token] = "answered"
                changed = self.messages.get(token) if path.endswith("@original") else self.messages.get(path.split("/")[-1]) if method == "PATCH" else None
                if changed:
                    changed.update({k: v for k, v in p.items() if k in ("content", "embeds", "components") and v is not None})
                    return changed
                m = self.message(COMMANDS_CHANNEL, p)
                if path.endswith("@original"):
                    self.messages[token] = m
                return m
            return self.messages.get(token) or self.message(COMMANDS_CHANNEL, {"content": "x"})
        except Refused as why:
            self.refused.append(f"{method} {re.sub(r'[0-9]{15,}|i-[0-9]+', '#', path)}: {why}")
            raise self.error(400, 50035, f"Invalid Form Body: {why}") from None


def check_modal(data):
    text("form title", data["title"], 45, False)
    if not 1 <= len(data["components"]) <= 5:
        raise Refused("form needs 1 to 5 inputs")
    for row in data["components"]:
        for c in row.get("components", [row]):
            if c["type"] == 4:
                text("form label", c.get("label"), 45), text("form placeholder", c.get("placeholder"), 100)
                if c.get("value") and c.get("max_length") and len(c["value"]) > c["max_length"]:
                    raise Refused("form value is longer than its max_length")


NAMES = {BOT: "Franklin", OWNER: "owner", GODFATHER: "godfather", LAWYER: "lawyer", SOLDIER: "soldier", MEMBER: "member", OTHER: "other"}


def user(id):
    return {"id": str(id), "username": NAMES.get(id, f"user{id}"), "discriminator": "0", "global_name": NAMES.get(id), "avatar": None, "bot": id == BOT}


def role(name, position, id=None, permissions=0, managed=False):
    colors = {"primary_color": 0, "secondary_color": None, "tertiary_color": None}
    return {"id": str(id or next(ids)), "name": name, "color": 0, "colors": colors, "hoist": False, "position": position,
            "permissions": str(permissions), "managed": managed, "mentionable": False, "flags": 0}


def channel(name, type=0, id=None, parent=None, position=0):
    c = {"id": str(id or next(ids)), "name": name, "type": type, "position": position, "permission_overwrites": [], "nsfw": False,
         "parent_id": parent, "guild_id": str(GUILD), "topic": None, "rate_limit_per_user": 0, "last_message_id": None, "flags": 0}
    return {**c, "bitrate": 64000, "user_limit": 0, "rtc_region": None} if type in (2, 13) else c


def thread(name, parent, type, id=None):
    return {"id": str(id or next(ids)), "guild_id": str(GUILD), "parent_id": str(parent), "owner_id": str(BOT), "name": name, "type": type,
            "last_message_id": None, "message_count": 0, "member_count": 1, "rate_limit_per_user": 0, "flags": 0, "applied_tags": [],
            "thread_metadata": {"archived": False, "auto_archive_duration": 1440, "archive_timestamp": stamp(), "locked": False}}


ROLES = [role("@everyone", 0, GUILD, permissions=0x33CC40)]
CHANNELS, MEMBERS = [], []
COMMANDS_CHANNEL = VOICE_CHANNEL = 0


def build():
    """One server with a channel and a role for every setting that has a number."""
    global COMMANDS_CHANNEL, VOICE_CHANNEL
    place = itertools.count(1)
    for key, value in vars(config.Roles).items():
        staff = dict(STAFF).get(key)
        if key.isupper() and isinstance(value, int) and not staff and key != "DOT" and not any(r["id"] == str(value) for r in ROLES):
            ROLES.append(role(key.replace("_", " ").title(), next(place), value or None))
    by_key = {}
    for key, name in reversed(STAFF):
        permissions = 8 if key == "GODFATHER" else 0x10016C06 if key != "PROSPECT" else 0x10000000000
        ROLES.append(role(name, next(place), getattr(config.Roles, key) or None, permissions))
        by_key[key] = ROLES[-1]["id"]
    ROLES.append(role(".", next(place), int(os.environ["ROLE_DOT"])))
    ROLES.append(role("Franklin", next(place), permissions=8))
    franklin = ROLES[-1]["id"]
    seen = set()
    for key, value in vars(config.Channels).items():
        if key.isupper() and isinstance(value, int) and value not in seen:
            seen.add(value or object())
            CHANNELS.append(channel(key.lower().replace("_", "-"), 2 if key.startswith("VC_") else 0, value or None, position=len(CHANNELS)))
            if key == "BUTLER_COMMANDS":
                COMMANDS_CHANNEL = int(CHANNELS[-1]["id"])
            if key == "VC_GRAND_LOUNGE":
                VOICE_CHANNEL = int(CHANNELS[-1]["id"])
    groups = {BOT: [franklin], OWNER: [], GODFATHER: [by_key["GODFATHER"]], LAWYER: [by_key["LAWYER"]], SOLDIER: [by_key["SOLDIER"]], MEMBER: [], OTHER: []}
    for id, roles in groups.items():
        MEMBERS.append({"user": user(id), "roles": roles, "joined_at": stamp(timedelta(days=90)), "deaf": False, "mute": False, "nick": None,
                        "avatar": None, "flags": 0, "premium_since": None, "communication_disabled_until": None})
    return {"id": str(GUILD), "name": "Estate", "roles": ROLES, "channels": CHANNELS, "members": MEMBERS, "threads": [], "emojis": [], "stickers": [],
            "voice_states": [], "presences": [], "stage_instances": [], "guild_scheduled_events": [], "features": ["COMMUNITY"],
            "member_count": len(MEMBERS), "owner_id": str(OWNER), "icon": None, "verification_level": 1, "default_message_notifications": 1,
            "explicit_content_filter": 0, "mfa_level": 0, "premium_tier": 0, "premium_subscription_count": 0, "nsfw_level": 0,
            "preferred_locale": "en-US", "afk_timeout": 300, "system_channel_flags": 0, "joined_at": stamp(timedelta(days=90)), "large": False}


class Estate:
    def __init__(self):
        self.errors, self.number = [], itertools.count(1)
        self.discord = Discord()

    async def open(self):
        fake = self.discord

        async def http(client, route, *, files=None, form=None, **kwargs):
            return await fake.http(route, files, form, kwargs)

        async def webhook(adapter, route, session, *, payload=None, multipart=None, files=None, **kwargs):
            return await fake.webhook(route, payload, multipart, files)
        discord.http.HTTPClient.request, AsyncWebhookAdapter.request = http, webhook
        asyncio.sleep = quick_sleep
        if os.environ.get("AUDIT_PG"):
            await throwaway_postgres()
        assert os.environ["DATABASE_URL"].startswith(("sqlite", POSTGRES))
        await db.setup()
        self.data = build()
        return self.start()

    def start(self):
        """A fresh bot in the same server. A second call is a restart: Discord and the database keep what they had."""
        self.bot = bot = program.ArchitectBot()
        # Only the actions under test matter here: nothing may log in, start music bots or leave the fake.
        bot._connection.http.token = "fake"
        bot._connection.user = discord.ClientUser(state=bot._connection, data=user(BOT))
        bot._connection.application_id = BOT
        real = bot.dispatch

        def dispatch(event, *args, **kwargs):
            if event == "application_command_error":
                self.errors.append(getattr(args[1], "original", args[1]))
            return real(event, *args, **kwargs)
        bot.dispatch = dispatch

        async def on_error(event, *args, **kwargs):
            import sys
            self.errors.append(sys.exc_info()[1])
        bot.on_error = on_error
        loaded, failed = program.load_cogs(bot)
        assert not failed, failed
        bot._connection._add_guild_from_data(self.data)
        bot._ready.set()
        self.guild = bot.get_guild(GUILD)
        logging.getLogger("discord").setLevel(logging.CRITICAL)
        return self

    async def ready(self):
        """on_ready of every cog, one by one, so that a failure has a name."""
        problems = []
        for name, cog in self.bot.cogs.items():
            for event, listener in cog.get_listeners():
                if event == "on_ready":
                    try:
                        await asyncio.wait_for(listener(), 15)
                    except Exception as err:
                        problems.append((name, repr(err)[:300]))
        return problems

    def _interaction(self, type, who, data, channel_id=None, message=None):
        token = f"i-{next(self.number)}"
        m = next(x for x in MEMBERS if x["user"]["id"] == str(who))
        d = {"id": str(next(ids)), "application_id": str(BOT), "type": type, "token": token, "version": 1, "guild_id": str(GUILD),
             "channel_id": str(channel_id or COMMANDS_CHANNEL), "channel": next(c for c in CHANNELS if c["id"] == str(channel_id or COMMANDS_CHANNEL)),
             "member": {**m, "permissions": str(self.guild.get_member(who).guild_permissions.value)}, "data": data, "locale": "en-US",
             "guild_locale": "en-US", "entitlements": [], "authorizing_integration_owners": {"0": str(GUILD)}, "context": 0, "attachment_size_limit": 1}
        if message:
            d["message"] = message
        return token, d

    async def command(self, name, who, options=None, channel_id=None, seconds=8):
        """Run a slash command the way Discord sends it. Returns (errors, what the visitor saw)."""
        options = options or {}
        parts = name.split(" ")
        top = next(c for c in self.bot.application_commands + self.bot.pending_application_commands if c.name == parts[0])
        command = top if len(parts) == 1 else next(c for c in top.subcommands if c.name == parts[1])
        resolved, given = {}, []
        for o in command.options:
            if o.name not in options:
                continue
            value = options[o.name]
            kind = o.input_type.value
            low, high = (o.min_value, o.max_value) if kind in (4, 10) else (None, None)
            if (kind == 3 and len(value) > (o.max_length or 6000)) or (low is not None and value < low) or (high is not None and value > high):
                return [], "refused by Discord"
            if kind == 6:
                resolved.setdefault("users", {})[str(value)] = user(value)
                resolved.setdefault("members", {})[str(value)] = {k: v for k, v in next(m for m in MEMBERS if m["user"]["id"] == str(value)).items() if k != "user"} | {"permissions": "0"}
                value = str(value)
            elif kind == 7:
                resolved.setdefault("channels", {})[str(value)] = next(c for c in CHANNELS if c["id"] == str(value)) | {"permissions": "8"}
                value = str(value)
            elif kind == 8:
                resolved.setdefault("roles", {})[str(value)] = next(r for r in ROLES if r["id"] == str(value))
                value = str(value)
            elif kind == 11:
                resolved.setdefault("attachments", {})[str(value)] = {"id": str(value), "filename": "a.png", "size": 10, "url": "https://cdn.discordapp.com/a.png",
                                                                      "proxy_url": "https://cdn.discordapp.com/a.png", "content_type": "image/png", "width": 9, "height": 9}
                value = str(value)
            given.append({"name": o.name, "type": kind, "value": value})
        if len(parts) == 2:
            given = [{"name": parts[1], "type": 1, "options": given}]
        self.bot._application_commands["9"] = top
        token, d = self._interaction(2, who, {"id": "9", "name": parts[0], "type": 1, "guild_id": str(GUILD), "options": given, "resolved": resolved}, channel_id)
        self.errors.clear()
        try:
            await asyncio.wait_for(self.bot.process_application_commands(discord.Interaction(data=d, state=self.bot._connection)), seconds)
        except asyncio.TimeoutError:
            self.errors.append(TimeoutError(f"still busy after {seconds}s"))
        await self.settle()
        return list(self.errors), self.discord.answered.get(token)

    async def settle(self):
        for _ in range(4):
            await REAL_SLEEP(0.005)

    async def press(self, message, custom_id, who, kind=2, values=None):
        data = {"custom_id": custom_id, "component_type": kind, "values": [str(v) for v in values or []], "resolved": {}}
        for value in data["values"]:
            if kind in (5, 7):
                data["resolved"].setdefault("users", {})[value] = user(int(value))
                data["resolved"].setdefault("members", {})[value] = {k: v for k, v in next(m for m in MEMBERS if m["user"]["id"] == value).items() if k != "user"} | {"permissions": "0"}
            elif kind == 6:
                data["resolved"].setdefault("roles", {})[value] = next(r for r in ROLES if r["id"] == value)
            elif kind == 8:
                data["resolved"].setdefault("channels", {})[value] = next(c for c in CHANNELS if c["id"] == value) | {"permissions": "8"}
        return await self._dispatch(3, who, data, message)

    async def submit(self, form, who, values, message=None):
        """Fill in a form that the bot showed, and send it."""
        rows = [{"type": 1, "components": [{"type": 4, "custom_id": c["custom_id"], "value": value}]}
                for c, value in zip((r["components"][0] for r in form["components"]), values)]
        return await self._dispatch(5, who, {"custom_id": form["custom_id"], "components": rows}, message)

    async def _dispatch(self, type, who, data, message):
        place = int(message["channel_id"]) if message and any(c["id"] == message["channel_id"] for c in CHANNELS) else None
        token, d = self._interaction(type, who, data, place, message)
        if message:
            self.discord.messages[token] = message
        self.errors.clear()
        seen = []
        real = discord.ui.View.on_error

        async def on_error(view, error, item, interaction):
            seen.append(error)
            await real(view, error, item, interaction)
        discord.ui.View.on_error = on_error
        real_form = discord.ui.Modal.on_error

        async def form_error(form, error, interaction):
            seen.append(error)
            await real_form(form, error, interaction)
        discord.ui.Modal.on_error = form_error
        try:
            before = asyncio.all_tasks()
            self.bot._connection.parse_interaction_create(d)
            tasks = asyncio.all_tasks() - before
            if tasks:
                await asyncio.wait(tasks, timeout=8)
        finally:
            discord.ui.View.on_error, discord.ui.Modal.on_error = real, real_form
        await self.settle()
        return seen + list(self.errors), self.discord.answered.get(token)

    async def say(self, who, content, channel_id=None, **extra):
        """A member writes a message. Every listener runs; returns the errors by name of the cog."""
        m = self.discord.message(channel_id or COMMANDS_CHANNEL, {"content": content}, who, extra)
        m["member"] = {k: v for k, v in next(x for x in MEMBERS if x["user"]["id"] == str(who)).items() if k != "user"}
        message = discord.Message(state=self.bot._connection, channel=self.guild.get_channel(int(m["channel_id"])), data=m)
        problems = []
        for name, cog in self.bot.cogs.items():
            for event, listener in cog.get_listeners():
                if event == "on_message":
                    try:
                        await asyncio.wait_for(listener(message), 8)
                    except Exception as err:
                        problems.append((name, repr(err)[:200]))
        return message, problems
