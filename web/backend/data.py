"""The website's real data. View only: nothing here writes to the database or changes Discord.

The shape of every answer is fixed by the files in tests/sample_data/.
"""
import asyncio
import json
import logging
import math
import os
import re
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import discord
from aiohttp import web
from sqlalchemy import case, func, literal, or_, select

import config
from database.db import database_now, get_session
from database.failover import get_instance_info
from database.models import (
    AnnouncementRecord, Birthday, BotLeaderLock, FilteredWord, GiveawayData, HostTelemetry, MemberXP, ModerationAction,
    ServerPoll, ServerSuggestion, SetupPost, SquadRequestData, StaffNote, TempBanRecord, TicketRecord, UserStreak,
    VerifiedMember, Warning,
)
from utils import console, error_codes as codes, errors
from web.backend.auth import error

log = logging.getLogger(console.API)

PUBLIC_SECONDS, STAFF_SECONDS, REACTION_SECONDS = 30, 15, 60
KEEP_OLD_SECONDS = 300   # how long the last good answer may stand in for a failed refresh
FORGET_SECONDS = 3600    # also how long a name found at Discord is kept
REQUEST_LIMIT = 8
COUNT_LIMIT, NAME_LIMIT = 3, 2  # what Discord gets of those 8 seconds
MESSAGES_AT_ONCE = 5
NEW_NAMES = 5
SILENT_SECONDS = 30      # a host that is quiet for this long is offline

MOST = 5                 # items in one panel
MOST_RUNNING = 50        # running giveaways and open squads that are added up
MOST_WORK = 20           # tickets and temporary bans that staff see
SEARCH_RESULTS, SEARCH_LETTERS = 8, 50
CASE_ENTRIES = 50

INDIA = timedelta(hours=5, minutes=30)
SEASONS = ("gta-vi", "diwali", "winter")
HOSTS = {"homedroid": ("HomeDroid", "main"), "local": ("Local machine", "backup")}
NUMBER_EMOJIS = ("1️⃣", "2️⃣", "3️⃣", "4️⃣")
FORMER = "Former member"

LOG_FILE, LOG_TAIL_BYTES, LOG_LINES = "architect.log", 256 * 1024, 8

TEMP_BAN = "[Temp-ban"  # how /tempban starts the reason it saves
ACTIONS = {"warn": "Warning", "mute": "Timeout", "kick": "Kick", "ban": "Ban", "unban": "Unban"}


class Unavailable(Exception):
    """There is no answer, and no recent one to fall back on. The problem says why."""

    def __init__(self, problem: errors.Problem):
        super().__init__(problem.code.id)
        self.problem = problem


def problem_of(err: Exception) -> errors.Problem:
    return err.problem if isinstance(err, Unavailable) else errors.problem(err, logger=console.API)


# ── Times ─────────────────────────────────────────────────────

def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(at: datetime | None) -> str | None:
    """The database holds UTC without a zone, Discord's own times have one."""
    if at is None:
        return None
    if at.tzinfo:
        at = at.astimezone(timezone.utc).replace(tzinfo=None)
    return at.replace(microsecond=0).isoformat() + "Z"


def india_today() -> date:
    return (utc_now() + INDIA).date()


def day_start(day: date) -> datetime:
    """Midnight in India, in UTC."""
    return datetime(day.year, day.month, day.day) - INDIA


# ── Text ──────────────────────────────────────────────────────

_TOKENS = re.compile(r"<(?:[@#]|a?:\w+:|t:|/|id:)[^>]*>")  # mentions, emojis, times and command links
_MASKED_LINK = re.compile(r"\[([^\[\]]*)\]\([^)]*\)")
_LINE_MARKS = re.compile(r"^\s*(?:#{1,3}|-#|>{1,3})\s+", re.M)
_MARKS = re.compile(r"[*`~|\\]|(?<!\w)_+|_+(?!\w)")
_LINKS = re.compile(
    r"(?<![a-z0-9+.-])[a-z0-9+.-]*://\S*|www\.\S+|(?<![\w-])(?:[\w-]{1,63}\.){1,8}[a-z]{2,}(?:/|:\d)\S*"
    r"|(?<![\w-])(?:[\w-]{1,63}\.){1,8}(?:com|net|org|gg|io|me|tv|xyz|in|co|link|site|online|app|dev|ru)\b", re.I)
_NAMES = re.compile(r"@[\w.]+")
_LONG_NUMBER = re.compile(r"\d{15,}")


def clip(text: str | None, most: int = 120) -> str:
    """One line, shortened at a word."""
    text = " ".join((text or "").split())
    if len(text) <= most:
        return text
    cut = text[:most - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(" ,.;:") + "…"


def plain(text: str | None, most: int = 120) -> str:
    """Text without Discord markup, mentions or links. What is removed leaves a space, so nothing joins up into a link."""
    # Invisible characters go first, except line breaks and the joiner inside emojis.
    text = "".join(c for c in text or "" if c in "\n\u200d" or unicodedata.category(c) not in ("Cc", "Cf"))
    text = _MASKED_LINK.sub(r" \1 ", _TOKENS.sub(" ", text))
    text = _MARKS.sub("", _LINE_MARKS.sub("", text))
    for unwanted in (_LINKS, _NAMES, _LONG_NUMBER):
        text = unwanted.sub(" ", text)
    return clip(text, most)


def channel_name(channel) -> str:
    """"🔊・Grand Lounge" is "Grand Lounge"."""
    return plain(channel.name.split("・")[-1])


def sentence_case(text: str) -> str:
    text = plain(text)
    return text[:1].upper() + text[1:].lower()


def plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def saved_list(text: str | None) -> list:
    try:
        found = json.loads(text or "[]")
    except ValueError:
        return []
    return found if isinstance(found, list) else []


# ── Moderation words ──────────────────────────────────────────

def length_words(duration: str | None) -> str:
    """"1h" is "1 hour"."""
    found = re.fullmatch(r"\s*(\d+)\s*([smhd])\s*", duration or "", re.I)
    if not found:
        return ""
    return plural(int(found[1]), {"s": "second", "m": "minute", "h": "hour", "d": "day"}[found[2].lower()])


def action_type(action: str, reason: str | None) -> str:
    if action == "ban" and (reason or "").startswith(TEMP_BAN):
        return "Temporary ban"
    return ACTIONS.get(action, action.capitalize())


def shown_reason(reason: str | None) -> str:
    return re.sub(r"^\[Temp-ban[^\]]*\]\s*", "", reason or "").strip() or "No reason given"


# ── Log file ──────────────────────────────────────────────────

_LOG_LINE = re.compile(r"\[?(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d|\d\d [A-Z][a-z]{2} \d\d:\d\d:\d\d)\]?\s+\[?(?:DEBUG|INFO|WARNING|ERROR|CRITICAL)\]?\s+(\S.*)")
_VISIT = re.compile(r"(?:✅|🐢) .*\d ms$")  # the website's own traffic, staff looking at this panel included
_ADDRESS = re.compile(r"(?<!\S)\S*://\S*|\b(?:www\.|discord\.gg/)\S*", re.I)
# Tokens are runs joined by dots, dashes and underscores, so those count as part of the run.
_SECRET = re.compile(r"[A-Za-z0-9_.\-]{30,}")


def read_log() -> list[dict]:
    """The newest lines, without tracebacks. Reads only the end of the file."""
    try:
        with open(LOG_FILE, "rb") as file:
            size = file.seek(0, os.SEEK_END)
            file.seek(max(0, size - LOG_TAIL_BYTES))
            lines = file.read().decode("utf-8", "replace").splitlines()
    except FileNotFoundError:
        return []
    if size > LOG_TAIL_BYTES:
        lines = lines[1:]  # cut in half
    found = []
    for line in reversed(lines):
        if (match := _LOG_LINE.match(line)) and not _VISIT.search(line):
            text = console.EstateFormatter.EMOJI_PREFIX.sub("", match[2][:2000].replace("[✔]", "").lstrip(" ·"))
            text = re.sub(r"\s{2,}", ": ", text.strip(), count=1)  # the file lines its labels up with spaces
            text = _SECRET.sub("[hidden]", _ADDRESS.sub("[link]", text))
            found.append({"at": iso(console.read_time(match[1])), "text": clip(text, 160)})
            if len(found) == LOG_LINES:
                break
    return found


# ── Kept answers ──────────────────────────────────────────────

class Kept:
    """Keeps answers in memory. However many people ask at once, each answer is made once."""

    def __init__(self):
        self._answers: dict = {}  # key -> (when it was made, answer)
        self._running: dict = {}  # key -> the task that is making it

    async def get(self, key, seconds: float, make):
        if key not in self._answers or time.monotonic() - self._answers[key][0] >= seconds:
            if key not in self._running:
                self._running[key] = asyncio.create_task(self._refresh(key, make))
            # Shielded: a visitor who leaves must not stop it for the others.
            problem = await asyncio.shield(self._running[key])
        made, answer = self._answers.get(key, (-math.inf, None))
        if time.monotonic() - made >= max(seconds, KEEP_OLD_SECONDS):
            raise Unavailable(problem)
        return answer

    def last(self, key, otherwise=None):
        return self._answers.get(key, (0, otherwise))[1]

    async def _refresh(self, key, make) -> errors.Problem | None:
        try:
            answer = await asyncio.wait_for(make(), REQUEST_LIMIT)
            now = time.monotonic()
            self._answers = {k: kept for k, kept in self._answers.items() if now - kept[0] < FORGET_SECONDS}
            self._answers[key] = (now, answer)
        except Exception as err:
            what = key if isinstance(key, str) else key[0]
            problem = problem_of(err)
            log.error(f"  ❌  Website        : Could not refresh {what} {errors.place(err)}", extra=problem.extra)
            return problem
        finally:
            del self._running[key]


# ── Answers ───────────────────────────────────────────────────

def ours(model):
    return model.guild_id == config.GUILD_ID


def running_giveaways():
    return (select(GiveawayData).where(ours(GiveawayData), GiveawayData.status == "ACTIVE", GiveawayData.ends_at > utc_now())
            .order_by(GiveawayData.ends_at))


def recent_polls():
    return (select(ServerPoll).where(ours(ServerPoll), ServerPoll.created_at > utc_now() - timedelta(days=7))
            .order_by(ServerPoll.created_at.desc(), ServerPoll.id.desc()))


def open_squads():
    return (select(SquadRequestData)
            .where(ours(SquadRequestData), SquadRequestData.status == "OPEN",
                   SquadRequestData.created_at > utc_now() - timedelta(hours=24))
            .order_by(SquadRequestData.created_at.desc(), SquadRequestData.id.desc()))


def rated_setups():
    return (select(SetupPost).where(ours(SetupPost), SetupPost.total_votes > 0)
            .order_by(SetupPost.avg_rating.desc(), SetupPost.total_votes.desc(), SetupPost.id))


def pending_suggestions():
    # Nothing marks a suggestion as decided, so older ones would pile up for ever.
    return select(ServerSuggestion).where(ours(ServerSuggestion), ServerSuggestion.status == "PENDING",
                                          ServerSuggestion.created_at > utc_now() - timedelta(days=30))


def open_tickets():
    return select(TicketRecord).where(ours(TicketRecord), TicketRecord.status == "OPEN").order_by(TicketRecord.created_at)


def running_temp_bans():
    return (select(TempBanRecord).where(ours(TempBanRecord), TempBanRecord.active.is_(True), TempBanRecord.unban_at > utc_now())
            .order_by(TempBanRecord.unban_at))


async def rows(session, query, most: int) -> list:
    return list((await session.scalars(query.limit(most))).all())


async def count_of(session, query) -> int:
    return await session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))


async def verified_by_day(session) -> list[dict]:
    """The last 14 days in India, oldest first, with zeros for the empty ones."""
    days = [india_today() - timedelta(days=back) for back in range(13, -1, -1)]
    at = VerifiedMember.verified_at
    counts = (await session.execute(select(*(
        func.count(case(((at >= day_start(day)) & (at < day_start(day + timedelta(days=1))), 1))) for day in days
    )).where(ours(VerifiedMember), at >= day_start(days[0])))).one()
    return [{"date": day.isoformat(), "count": count} for day, count in zip(days, counts)]


async def tickets_and_bans(session) -> tuple[dict, list, list]:
    """The two figures that Overview and Moderation share, with their rows."""
    tickets = await rows(session, open_tickets(), MOST_WORK)
    bans = await rows(session, running_temp_bans(), MOST_WORK)
    return {
        "open_tickets": await count_of(session, open_tickets()),
        "oldest_ticket_at": iso(tickets[0].created_at) if tickets else None,
        "temp_bans": await count_of(session, running_temp_bans()),
        "next_unban_at": iso(bans[0].unban_at) if bans else None,
    }, tickets, bans


def ticket_item(ticket: TicketRecord, names: dict) -> dict:
    return {
        "member": names[ticket.user_id],
        "text": "Support ticket",  # no subject is stored
        "since": iso(ticket.created_at),
        "url": f"https://discord.com/channels/{ticket.guild_id}/{ticket.thread_id}",
    }


def giveaway_item(giveaway: GiveawayData, entries: dict) -> dict:
    over = giveaway.status != "ACTIVE"
    return {
        "prize": plain(giveaway.prize),
        "entries": entries[giveaway.message_id],
        "winners": len(saved_list(giveaway.winner_ids_json)) if over else giveaway.winner_count,
        # One that staff ended early still has its planned end, which would look as if it were running.
        "ends_at": iso(min(giveaway.ends_at, utc_now()) if over else giveaway.ends_at),
    }


RANK_POWERS = {  # the only permissions the public page may name
    "attach_files": "Attach files",
    "embed_links": "Embed links",
    "external_emojis": "Use emojis from other servers",
    "external_stickers": "Use stickers from other servers",
    "add_reactions": "Add reactions",
    "change_nickname": "Change your nickname",
    "create_public_threads": "Create public threads",
    "send_polls": "Create polls",
    "send_voice_messages": "Send voice messages",
    "stream": "Share your screen or camera",
    "use_soundboard": "Use the soundboard",
    "use_external_sounds": "Use sounds from other servers",
    "priority_speaker": "Be a priority speaker",
    "start_embedded_activities": "Use activities",
}
RANK_POWER_BITS = {name: getattr(discord.Permissions, name).flag for name in RANK_POWERS}
VIEW, CONNECT = discord.Permissions.view_channel.flag, discord.Permissions.connect.flag
VOICE_ROOMS = (discord.ChannelType.voice, discord.ChannelType.stage_voice)


def rank_gains(guild) -> list[dict]:
    """For each rank, lowest first, what it can do that no lower rank and no ordinary member can."""
    member = guild and guild.get_role(config.Roles.GENTLEMEN)
    rooms = []  # each room with its allow and deny bits by role id, read once because a big server has thousands
    if member:
        for _, channels in guild.by_category():
            for channel in channels:
                pairs = ((who.id, overwrite.pair()) for who, overwrite in channel.overwrites.items())
                rooms.append((channel, channel.type in VOICE_ROOMS, {who: (allow.value, deny.value) for who, (allow, deny) in pairs}))

    def allowed(voice: bool, pairs: dict, *held) -> int:
        """The permission bits an ordinary member with these roles has in a room, or 0 if they can't enter it.

        Administrator is ignored on purpose: it opens every room, private ones too.
        """
        everyone, *others = (pairs.get(role.id, (0, 0)) for role in (guild.default_role, member, *held))
        value = guild.default_role.permissions.value | member.permissions.value
        for role in held:
            value |= role.permissions.value
        value = value & ~everyone[1] | everyone[0]
        for _, deny in others:
            value &= ~deny
        for allow, _ in others:
            value |= allow
        return value if value & VIEW and (value & CONNECT or not voice) else 0

    def reach(*held) -> tuple[int, set[int]]:
        powers, entered = 0, set()
        for channel, voice, pairs in rooms:
            if value := allowed(voice, pairs, *held):
                powers |= value
                entered.add(channel.id)
        return powers, entered

    # A room that one of these roles opens is not a perk of the rank. Staff and bots get in everywhere, so they don't count.
    no_perk = {role_id for role_id, _ in config.LEVEL_ROLES.values()} | config.ALL_STAFF | {config.Roles.DOT}
    openers = [role for role in guild.roles if role.id not in no_perk
               and not (role.members and all(person.bot for person in role.members))] if rooms else []
    had_powers, had_rooms = reach()

    def opened_otherwise(voice: bool, pairs: dict) -> bool:
        ordinary = guild.default_role.permissions.value | member.permissions.value
        return any(allowed(voice, pairs, role) for role in openers
                   if role.id in pairs or role.permissions.value & ~ordinary & (VIEW | CONNECT))  # the rest change nothing

    ranks = []
    for level in sorted(config.LEVEL_ROLES):
        role = member and guild.get_role(config.LEVEL_ROLES[level][0])
        powers, entered = reach(role) if role else (0, set())
        ranks.append({
            "level": level,
            "known": bool(role),  # False: nothing could be read, which is not the same as nothing new
            "powers": [text for name, text in RANK_POWERS.items() if RANK_POWER_BITS[name] & powers & ~had_powers],
            "rooms": [{"name": channel_name(channel), "voice": voice} for channel, voice, pairs in rooms
                      if channel.id in entered - had_rooms and not opened_otherwise(voice, pairs)],
            "notes": list(config.RANK_NOTES.get(level, ())),
        })
        had_powers |= powers
        had_rooms |= entered
    return ranks


def season() -> str:
    chosen = os.getenv("DASHBOARD_SEASON", "").strip().lower()
    return chosen if chosen in SEASONS else SEASONS[0]


class SiteData:
    def __init__(self, bot, connected_guild):
        self.bot = bot
        self._guild = connected_guild  # gives None unless Franklin is connected right now
        self._kept = Kept()
        self._asking = asyncio.Semaphore(MESSAGES_AT_ONCE)

    # ── Discord ───────────────────────────────────────────────

    def _server(self) -> discord.Guild:
        guild = self._guild()
        if guild is None:  # he disconnected after the staff check
            raise Unavailable(errors.problem(code=codes.API_STANDBY))
        return guild

    @staticmethod
    def _people(guild) -> list[discord.Member]:
        return [member for member in guild.members if not member.bot]

    @staticmethod
    def _public_channels(guild) -> set[int]:
        """The channels and threads that every verified member can open."""
        role_id = config.Roles.GENTLEMEN
        role = guild.get_role(role_id) if role_id else None
        if role is None:
            return set()

        def seen(channel) -> bool:
            try:
                return channel.type is not discord.ChannelType.private_thread and channel.permissions_for(role).view_channel
            except discord.ClientException:  # a thread whose channel is unknown
                return False
        return {channel.id for channel in (*guild.channels, *guild.threads) if seen(channel)}

    async def _names(self, ids) -> dict[int, str]:
        """A name for every ID. Call it once per answer: it asks Discord about a few new people at most."""
        guild, names, unknown = self._guild(), {}, []
        for user_id in dict.fromkeys(ids):
            person = (guild and guild.get_member(user_id)) or self.bot.get_user(user_id)
            if self.bot.user and user_id == self.bot.user.id:
                names[user_id] = "Franklin"
            elif person:
                names[user_id] = person.display_name
            else:
                names[user_id] = self._kept.last(("a name", user_id))
                if names[user_id] is None:
                    names[user_id] = FORMER
                    unknown.append(user_id)

        async def ask(user_id: int) -> None:
            async def make():
                try:
                    return (await self.bot.fetch_user(user_id)).display_name
                except discord.NotFound:
                    return FORMER
            try:
                names[user_id] = await asyncio.wait_for(self._kept.get(("a name", user_id), FORGET_SECONDS, make), NAME_LIMIT)
            except (Unavailable, asyncio.TimeoutError):
                pass  # "Former member" for now, and asked again next time
        await asyncio.gather(*(ask(user_id) for user_id in unknown[:NEW_NAMES]))
        return names

    async def _read_messages(self, what: str, items: list, read, otherwise) -> dict:
        """Read something from the Discord message of each item. Falls back to what was last known."""
        guild = self._server()
        answers = {}

        async def one(item) -> None:
            key = (what, item.message_id)

            async def make():
                async with self._asking:
                    channel = guild.get_channel_or_thread(item.channel_id)
                    try:
                        return await read(await channel.fetch_message(item.message_id)) if channel else None
                    except discord.NotFound:
                        return None  # the message is gone
            try:
                answer = await asyncio.wait_for(self._kept.get(key, REACTION_SECONDS, make), COUNT_LIMIT)
            except (Unavailable, asyncio.TimeoutError):
                answer = self._kept.last(key)
            answers[item.message_id] = otherwise(item) if answer is None else answer
        await asyncio.gather(*(one(item) for item in items))
        return answers

    async def _entries(self, giveaways: list) -> dict[int, int]:
        """How many people entered each giveaway, by message ID."""
        def saved(giveaway) -> int:
            return len(saved_list(giveaway.entrant_ids_json))

        async def read(message) -> int:
            return len(await self.bot.get_cog("GiveawayCog").get_entrants(message))
        running = [g for g in giveaways if g.status == "ACTIVE"]
        return {g.message_id: saved(g) for g in giveaways} | await self._read_messages("giveaway entries", running, read, saved)

    async def _polls(self, polls: list) -> list[dict]:
        async def read(message) -> dict[str, int]:
            return {str(r.emoji): r.count - bool(r.me) for r in message.reactions}
        votes = await self._read_messages("poll votes", polls, read, lambda poll: None)
        return [{
            "question": plain(poll.question),
            "options": [{"name": plain(str(name)), "votes": votes[poll.message_id].get(emoji, 0)}
                        for emoji, name in zip(NUMBER_EMOJIS, saved_list(poll.options_json))],
        } for poll in polls if votes[poll.message_id] is not None][:MOST]

    def _records(self, guild, channels: set[int] | None = None) -> dict | None:
        """The song on Franklin Records, or None. The public passes the channels it may know about."""
        from cogs.music import get_franklin_records_player  # loaded with the bot, never on the standby host

        player = get_franklin_records_player()  # without a bot it never creates one
        if not player or not player.current_song or not player.current_channel or not player.is_playing():
            return None
        channel = guild.get_channel(player.current_channel.id)
        if channel is None or (channels is not None and channel.id not in channels):
            return None

        def song(item) -> dict:
            return {"title": plain(item.title), "duration_seconds": item.duration}
        return {**song(player.current_song), "channel": channel_name(channel), "listeners": player.count_human_listeners(),
                "queue": [song(item) for item in player.queue]}

    def _stopped(self) -> bool:
        return getattr(self.bot, "stop_requested", False)

    def _uptime(self) -> int | None:
        started = getattr(self.bot, "boot_timestamp", None)
        return max(0, int(time.time() - started)) if started else None

    # ── Public ────────────────────────────────────────────────

    async def _public(self) -> dict:
        """Open to the whole internet. Built field by field, never from a staff answer."""
        guild = self._guild()
        answer = {
            "season": season(),
            "estate": {"members": len(self._people(guild)) if guild else None, "invite_url": config.SERVER_INVITE or None},
            "franklin": {"online": True, "uptime_seconds": self._uptime(), "records": None},
            "giveaways": [], "events": [], "polls": [], "squads": [], "news": [], "setups": [],
            "ranks": rank_gains(guild),
        }
        if guild is None:
            async with await get_session() as session:
                lock = await session.get(BotLeaderLock, 1)
                now = await database_now(session)
            online = lock is not None and now - lock.last_heartbeat < timedelta(seconds=SILENT_SECONDS)
            if self._stopped() and online:  # the lock can still be fresh from before /stop
                online = lock.leader_name != get_instance_info()[0]
            answer["franklin"] = {"online": online, "uptime_seconds": None, "records": None}
            return answer  # without the server there is no telling which channels are public

        channels = self._public_channels(guild)
        answer["franklin"]["records"] = self._records(guild, channels)
        if playing := answer["franklin"]["records"]:
            playing["queue"] = playing["queue"][:MOST]
        answer["events"] = self._events(guild, channels)
        async with await get_session() as session:
            giveaways = await rows(session, running_giveaways().where(GiveawayData.channel_id.in_(channels)), MOST)
            polls = await rows(session, recent_polls().where(ServerPoll.channel_id.in_(channels)), 2 * MOST)
            squads = await rows(session, open_squads().where(SquadRequestData.channel_id.in_(channels)), 2 * MOST)
            words = await self._filtered_words(session, squads)
            news = await rows(session, select(AnnouncementRecord).where(
                ours(AnnouncementRecord), AnnouncementRecord.category == "ESTATE_NEWS",
                AnnouncementRecord.channel_id.in_(channels), AnnouncementRecord.created_at > utc_now() - timedelta(days=30),
            ).order_by(AnnouncementRecord.created_at.desc()), MOST)
            setups = await rows(session, rated_setups().where(SetupPost.channel_id.in_(channels)), MOST)

        def filtered(text: str | None) -> bool:
            versions = ((text or "").lower(), plain(text, 10_000).lower())  # markup can split a word
            return any(re.search(rf"\b{re.escape(word)}\b", version) for word in words for version in versions)

        entries, answer["polls"] = await asyncio.gather(self._entries(giveaways), self._polls(polls))
        answer["giveaways"] = [giveaway_item(g, entries) for g in giveaways]
        answer["squads"] = [{
            "game": plain(squad.game_name),
            "detail": "" if filtered(squad.details) else plain(squad.details),
            "joined": len(saved_list(squad.member_ids_json)),
            "size": squad.party_size,
        } for squad in squads if not filtered(squad.game_name)][:MOST]  # members can type their own game
        answer["news"] = [{"title": plain(n.title), "text": plain(n.content), "posted_at": iso(n.created_at)} for n in news]
        answer["setups"] = [{"type": sentence_case(s.category_name), "rating": round(s.avg_rating, 1), "votes": s.total_votes}
                            for s in setups]
        return answer

    @staticmethod
    def _events(guild, channels: set[int]) -> list[dict]:
        found = []
        for event in guild.scheduled_events:
            place = event.location.value
            if event.status not in (discord.ScheduledEventStatus.scheduled, discord.ScheduledEventStatus.active):
                continue
            if not isinstance(place, str):
                place = guild.get_channel(place.id) if place.id in channels else None
            if place is not None:
                found.append((event.start_time, event.name, plain(place) if isinstance(place, str) else channel_name(place)))
        return [{"name": plain(name), "detail": detail, "starts_at": iso(at)}
                for at, name, detail in sorted(found, key=lambda e: e[0])[:MOST]]

    @staticmethod
    async def _filtered_words(session, squads: list) -> list[str]:
        """The filtered words that may be in these squads. The caller checks them as whole words."""
        texts = [text for s in squads for raw in (s.game_name, s.details) for text in (raw or "", plain(raw, 10_000))]
        if not any(texts):
            return []
        return await rows(session, select(func.lower(FilteredWord.word)).where(
            ours(FilteredWord), literal("\n".join(texts).lower()).contains(func.lower(FilteredWord.word))), 500)

    # ── Staff sections ────────────────────────────────────────

    async def _overview(self) -> dict:
        guild = self._server()
        async with await get_session() as session:
            shared, tickets, bans = await tickets_and_bans(session)
            suggestions = await rows(session, pending_suggestions().order_by(ServerSuggestion.created_at), MOST)
            suggestion_count = await count_of(session, pending_suggestions())
            days = await verified_by_day(session)
            giveaways = await rows(session, running_giveaways(), MOST_RUNNING)
            polls = await rows(session, recent_polls(), 2 * MOST)
            squads = await rows(session, open_squads(), MOST_RUNNING)
            recent = [(a.created_at, a) for model in (ModerationAction, Warning)
                      for a in await rows(session, select(model).where(ours(model)).order_by(model.created_at.desc()), MOST)]
        recent = [a for _, a in sorted(recent, key=lambda pair: pair[0], reverse=True)[:MOST]]
        entries, polls = await asyncio.gather(self._entries(giveaways), self._polls(polls))
        names = await self._names(
            [row.user_id for row in (*tickets[:MOST], *suggestions, *bans[:MOST])] + [i for a in recent for i in (a.user_id, a.moderator_id)])

        waiting = [{"type": "Ticket", **ticket_item(t, names)} for t in tickets[:MOST]]
        waiting += [{
            "type": "Suggestion", "member": names[s.user_id], "text": plain(s.suggestion_text), "since": iso(s.created_at),
            "url": f"https://discord.com/channels/{s.guild_id}/{s.channel_id}/{s.message_id}" if s.message_id else None,
        } for s in suggestions]
        waiting += [{"type": "Temp ban", "member": names[b.user_id], "text": "Unbans by itself", "since": iso(b.unban_at), "url": None}
                    for b in bans[:MOST]]

        def action(row) -> str:
            if isinstance(row, Warning):
                return "Warning"
            kind = action_type(row.action, row.reason)
            length = length_words(row.duration) if kind == "Timeout" else ""
            return f"{kind} for {length}" if length else kind
        return {
            "figures": {
                "members": len(self._people(guild)),
                "verified_14_days": sum(day["count"] for day in days),
                **shared,
                "suggestions": suggestion_count,
                "giveaways": len(giveaways),
                "giveaway_entries": sum(entries.values()),
            },
            "franklin": {"online": True, "host": HOSTS[get_instance_info()[0]][0]},
            "waiting": waiting[:MOST],
            "recent_actions": [{"member": names[a.user_id], "action": action(a), "by": names[a.moderator_id], "at": iso(a.created_at)}
                               for a in recent],
            "verified_by_day": days,
            "live": self._live(giveaways[:MOST], entries, polls, squads),
        }

    @staticmethod
    def _live(giveaways: list, entries: dict, polls: list[dict], squads: list) -> list[dict]:
        from cogs.xp_events import get_xp_multiplier_info  # loaded with the bot

        live = [{"name": plain(g.prize), "detail": f"Giveaway, {plural(entries[g.message_id], 'entry', 'entries')}",
                 "ends_at": iso(g.ends_at)} for g in giveaways]
        for poll in polls:
            votes = Counter({option["name"]: option["votes"] for option in poll["options"]})
            first, second = [*votes.most_common(2), ("", 0), ("", 0)][:2]
            result = f"{first[0]} leads" if first[1] > second[1] else "a tie"
            detail = f"{plural(votes.total(), 'vote')}, {result}" if votes.total() else "No votes yet"
            live.append({"name": poll["question"], "detail": detail, "status": "Open"})
        if squads:
            games = dict.fromkeys(plain(s.game_name) for s in squads)
            live.append({"name": plural(len(squads), "squad"), "detail": clip(", ".join(games)),
                         "status": f"{plural(places_left(squads), 'place')} left"})
        boost, until = get_xp_multiplier_info()
        if boost > 1:
            name = "Double XP" if boost == 2 else f"{boost:g}x XP"
            live.append({"name": name, "detail": "All channels", **({"ends_at": iso(until)} if until else {"status": "On"})})
        return live

    async def _moderation(self) -> dict:
        self._server()
        month_ago = utc_now() - timedelta(days=30)
        kind = case((ModerationAction.action != "ban", ModerationAction.action),
                    (ModerationAction.reason.startswith(TEMP_BAN, autoescape=True), "temp"), else_="ban")
        async with await get_session() as session:
            shared, tickets, bans = await tickets_and_bans(session)
            warnings = select(Warning.id).where(ours(Warning))
            warning_count = await count_of(session, warnings)
            counts = Counter(dict((await session.execute(
                select(kind, func.count()).where(ours(ModerationAction), ModerationAction.created_at > month_ago).group_by(kind)
            )).all()))
            counts["warn"] += await count_of(session, warnings.where(Warning.created_at > month_ago))
            words = await count_of(session, select(FilteredWord.id).where(ours(FilteredWord)))
        types = {"Warning": "warn", "Timeout": "mute", "Kick": "kick", "Ban": "ban", "Temporary ban": "temp"}
        by_type = [{"type": name, "count": counts[key]} for name, key in types.items() if counts[key]]
        names = await self._names([t.user_id for t in tickets] + [i for b in bans for i in (b.user_id, b.moderator_id)])
        return {
            "figures": {**shared, "warnings": warning_count, "actions_30_days": sum(t["count"] for t in by_type), "filtered_words": words},
            "tickets": [ticket_item(t, names) for t in tickets],
            "actions_by_type": by_type,
            "temp_bans": [{"member": names[b.user_id], "reason": clip(shown_reason(b.reason)), "by": names[b.moderator_id],
                           "until": iso(b.unban_at)} for b in bans],
        }

    async def _members(self) -> dict:
        guild = self._server()
        people = {member.id: member for member in self._people(guild)}
        today = india_today()
        async with await get_session() as session:
            xp = [row for row in (await session.execute(
                select(MemberXP.user_id, MemberXP.current_level, MemberXP.total_xp, MemberXP.messages_sent).where(ours(MemberXP))
            )).all() if row.user_id in people]
            top = sorted((row for row in xp if row.total_xp > 0), key=lambda row: -row.total_xp)[:8]
            streaks = select(UserStreak.user_id, UserStreak.current_streak).where(
                ours(UserStreak), UserStreak.current_streak > 0,
                UserStreak.last_date_str.in_([today.isoformat(), (today - timedelta(days=1)).isoformat()]))
            top_streaks = dict((await session.execute(streaks.where(UserStreak.user_id.in_([row.user_id for row in top])))).all())
            # More than one, because the longest can belong to someone who just left.
            longest = next(((user_id, days) for user_id, days in (await session.execute(
                streaks.order_by(UserStreak.current_streak.desc()).limit(100))).all() if user_id in people), None)
            days = await verified_by_day(session)
            birthdays = await self._birthdays(session, people, today)
        earning = [row for row in xp if row.messages_sent > 0]
        ranks = Counter(max(level for level in config.LEVEL_ROLES if level <= max(0, row.current_level)) for row in earning)
        return {
            "figures": {
                "members": len(people),
                "earning_xp": len(earning),
                "messages": sum(row.messages_sent for row in xp),
                "longest_streak": longest[1] if longest else 0,
                "longest_streak_member": people[longest[0]].display_name if longest else None,
            },
            "top": [{"name": people[row.user_id].display_name, "level": row.current_level, "xp": row.total_xp,
                     "messages": row.messages_sent, "streak": top_streaks.get(row.user_id, 0)} for row in top],
            "levels": [{"rank": "The King" if level == max(config.LEVEL_ROLES) else config.LEVEL_ROLES[level][1], "count": ranks[level]}
                       for level in sorted(config.LEVEL_ROLES, reverse=True)],
            "birthdays": birthdays,
            "verified_by_day": days,
        }

    @staticmethod
    async def _birthdays(session, people: dict, today: date) -> list[dict]:
        last = today + timedelta(days=60)
        months = {(today + timedelta(days=ahead)).month for ahead in range(61)}
        saved = (await session.execute(
            select(Birthday.user_id, Birthday.birth_month, Birthday.birth_day)
            .where(ours(Birthday), Birthday.birth_month.in_(months)).limit(5000))).all()

        def upcoming(month: int, day: int) -> date | None:
            for year in (today.year, today.year + 1):
                try:
                    found = date(year, month, day)
                except ValueError:
                    if (month, day) != (2, 29):
                        return None
                    found = date(year, 2, 28)
                if found >= today:
                    return found
        found = [(upcoming(b.birth_month, b.birth_day), people[b.user_id].display_name) for b in saved if b.user_id in people]
        found = sorted((day, name) for day, name in found if day and day <= last)
        return [{"name": name, "date": day.isoformat()} for day, name in found[:3]]

    async def _community(self) -> dict:
        self._server()
        async with await get_session() as session:
            running = await rows(session, running_giveaways(), MOST_RUNNING)
            ended = await rows(session, select(GiveawayData).where(
                ours(GiveawayData), GiveawayData.status == "CONCLUDED", GiveawayData.ends_at > utc_now() - timedelta(days=14),
            ).order_by(GiveawayData.ends_at.desc()), MOST)
            polls = await rows(session, recent_polls(), 2 * MOST)
            suggestions = await rows(session, pending_suggestions().order_by(ServerSuggestion.created_at.desc()), MOST)
            suggestion_count = await count_of(session, pending_suggestions())
            squads = await rows(session, open_squads(), MOST_RUNNING)
            setups = await rows(session, rated_setups(), MOST)
            setup_count = await count_of(session, rated_setups())
        entries, polls = await asyncio.gather(self._entries([*running, *ended]), self._polls(polls))
        names = await self._names([s.user_id for s in (*suggestions, *setups)] + [s.host_id for s in squads[:MOST]])
        return {
            "figures": {
                "giveaways": len(running),
                "entries": sum(entries[g.message_id] for g in running),
                "squads": len(squads),
                "places_left": places_left(squads),
                "suggestions": suggestion_count,
                "rated_setups": setup_count,
            },
            "giveaways": [giveaway_item(g, entries) for g in (*running, *ended)][:MOST],
            "polls": polls,
            "suggestions": [{"text": plain(s.suggestion_text), "member": names[s.user_id], "since": iso(s.created_at)}
                            for s in suggestions],
            "squads": [{"game": plain(s.game_name), "host": names[s.host_id], "joined": len(saved_list(s.member_ids_json)),
                        "size": s.party_size} for s in squads[:MOST]],
            "setups": [{"member": names[s.user_id], "type": sentence_case(s.category_name), "votes": s.total_votes,
                        "rating": round(s.avg_rating, 1)} for s in setups],
        }

    async def _franklin(self) -> dict:
        from radio.manager import ALL_RADIO_BOTS  # loaded with the bot

        guild = self._server()
        async with await get_session() as session:
            saved = {host.instance_name: host for host in await rows(
                session, select(HostTelemetry).where(HostTelemetry.instance_name.in_(HOSTS)), len(HOSTS))}
            now = await database_now(session)

        def host(name: str) -> dict:
            row = saved[name]
            silent = now - row.last_heartbeat >= timedelta(seconds=SILENT_SECONDS)
            return {
                "name": HOSTS[name][0], "role": HOSTS[name][1],
                "state": "offline" if silent else row.status.lower(),
                # A host that has not run this month still has last month's number.
                "seconds_this_month": row.seconds_this_month if row.month_key == utc_now().strftime("%Y-%m") else 0,
                "last_heartbeat": iso(row.last_heartbeat),
            }

        def station(settings: dict) -> dict:
            radio = next((b for b in ALL_RADIO_BOTS if b.station_id == settings["id"]), None)
            voice = radio and radio.voice_client
            connected = bool(voice and voice.is_connected())
            return {
                "name": settings["name"], "frequency": settings["freq"].removesuffix(" FM"),
                "listeners": radio.count_human_listeners() if connected else 0,
                "connected": connected, "playing": connected and bool(voice.is_playing()),
            }
        latency = self.bot.latency
        return {
            "online": True,
            "latency_ms": round(latency * 1000) if math.isfinite(latency) else None,
            "uptime_seconds": self._uptime(),
            "hosts": [host(name) for name in HOSTS if name in saved],
            "stations": [station(settings) for settings in config.RadioStations.ALL_STATIONS],
            "log": await asyncio.to_thread(read_log),
            "records": self._records(guild),
        }

    # ── Search and case files ─────────────────────────────────

    async def _search(self, text: str) -> dict:
        guild = self._server()
        wanted = text.strip()[:SEARCH_LETTERS].strip().casefold()
        async with await get_session() as session:
            if wanted:
                found = [m for m in self._people(guild) if wanted in (m.display_name.casefold(), m.name.casefold(), str(m.id))]
                near = [m for m in self._people(guild) if wanted in m.display_name.casefold() or wanted in m.name.casefold()]
                ids = [m.id for m in (*found, *sorted(near, key=lambda m: m.display_name.casefold()))]
                user_id = read_id(wanted)
                if user_id and user_id not in ids and await self._has_records(session, user_id):
                    ids.insert(0, user_id)
            else:
                newest: dict[int, datetime] = {}
                for model in (Warning, ModerationAction):
                    at = func.max(model.created_at)
                    for user_id, last in (await session.execute(
                            select(model.user_id, at).where(ours(model)).group_by(model.user_id).order_by(at.desc()).limit(SEARCH_RESULTS))).all():
                        newest[user_id] = max(newest.get(user_id, last), last)
                recent = sorted(self._people(guild), key=lambda m: m.joined_at.timestamp() if m.joined_at else 0, reverse=True)
                ids = [*sorted(newest, key=newest.get, reverse=True), *(m.id for m in recent[:SEARCH_RESULTS])]
            ids = list(dict.fromkeys(ids))[:SEARCH_RESULTS]
            strikes = dict((await session.execute(
                select(Warning.user_id, func.count()).where(ours(Warning), Warning.user_id.in_(ids)).group_by(Warning.user_id))).all())
        names = await self._names(ids)
        return {"results": [{"id": str(i), "name": names[i], "strikes": strikes.get(i, 0)} for i in ids]}

    @staticmethod
    async def _has_records(session, user_id: int) -> bool:
        models = (Warning, ModerationAction, StaffNote, TempBanRecord, MemberXP)
        return bool(await session.scalar(select(or_(*(
            select(model.id).where(ours(model), model.user_id == user_id).exists() for model in models)))))

    async def _case(self, user_id: int) -> dict | None:
        member = self._server().get_member(user_id)
        async with await get_session() as session:
            if member is None and not await self._has_records(session, user_id):
                return None
            saved = [row for model in (Warning, ModerationAction, StaffNote) for row in await rows(
                session, select(model).where(ours(model), model.user_id == user_id).order_by(model.created_at.desc()), CASE_ENTRIES)]
            strikes = await count_of(session, select(Warning.id).where(ours(Warning), Warning.user_id == user_id))
            xp = await session.scalar(select(MemberXP).where(ours(MemberXP), MemberXP.user_id == user_id))
        saved = sorted(saved, key=lambda row: row.created_at, reverse=True)[:CASE_ENTRIES]
        names = await self._names([user_id, *(row.moderator_id for row in saved)])

        def entry(row) -> dict:
            if isinstance(row, StaffNote):
                kind, text = "Note", row.note
            elif isinstance(row, Warning):
                kind, text = "Warning", shown_reason(row.reason)
            else:
                kind, text = action_type(row.action, row.reason), shown_reason(row.reason)
                if length := length_words(row.duration):
                    text += f", {length}"
            return {"type": kind, "text": text, "by": names[row.moderator_id], "at": iso(row.created_at)}
        return {
            "id": str(user_id),
            "name": names[user_id],
            "joined_at": iso(member.joined_at) if member else None,
            "level": xp.current_level if xp else 0,
            "messages": xp.messages_sent if xp else 0,
            "strikes": strikes,
            "entries": [entry(row) for row in saved],
        }

    # ── Routes ────────────────────────────────────────────────

    def add_routes(self, app: web.Application, staff_only) -> None:
        async def public(request: web.Request) -> web.Response:
            # Its own name after /stop, so an answer from before it is never shown again.
            return await self._kept_answer("public, stopped" if self._stopped() else "public", PUBLIC_SECONDS, self._public)

        def section(name: str, make):
            async def handler(request: web.Request, member) -> web.Response:
                return await self._kept_answer(name, STAFF_SECONDS, make)
            return staff_only(handler)

        async def search(request: web.Request, member) -> web.Response:
            return await self._fresh_answer(self._search(request.query.get("q", "")))

        async def case_file(request: web.Request, member) -> web.Response:
            user_id = read_id(request.match_info["id"])
            return await self._fresh_answer(self._case(user_id)) if user_id else error("bad-request", 400)

        get = app.router.add_get
        get("/api/public", public)
        for name in ("overview", "moderation", "members", "community", "franklin"):
            get(f"/api/{name}", section(name, getattr(self, f"_{name}")))
        get("/api/members/search", staff_only(search))
        get("/api/members/{id}/case", staff_only(case_file))

    async def _kept_answer(self, name: str, seconds: int, make) -> web.Response:
        try:
            return web.json_response(await self._kept.get(name, seconds, make))
        except Unavailable as err:  # already logged
            return error("data-unavailable", 500, err.problem)

    @staticmethod
    async def _fresh_answer(making) -> web.Response:
        try:
            answer = await asyncio.wait_for(making, REQUEST_LIMIT)
        except Exception as err:
            # Not the message: it could hold what was searched for, or the database address.
            problem = problem_of(err)
            log.error(f"  ❌  Website        : A member lookup failed {errors.place(err)}", extra=problem.extra)
            return error("data-unavailable", 500, problem)
        return error("not-found", 404) if answer is None else web.json_response(answer)


def places_left(squads: list) -> int:
    return sum(max(0, squad.party_size - len(saved_list(squad.member_ids_json))) for squad in squads)


def read_id(text: str) -> int | None:
    """A Discord ID, or None if the text is not one that fits the database."""
    return int(text) if text.isascii() and text.isdigit() and len(text) < 20 and 0 < int(text) < 2 ** 63 else None
