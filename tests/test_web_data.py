"""Run: python -m tests.test_web_data

Checks the website's real data. Uses a temporary SQLite file and a fake bot, never the real ones.
"""
import asyncio
import json
import logging
import os
import re
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from tests.test_web_auth import (  # sets DATABASE_URL to a temporary SQLite file first
    BASE, BOSS_ROLE, ENFORCER, GUILD, LOGS, MEMBER_ROLE, MIRA, PLAIN, Site, all_say, auth, make_session, not_found, says,
)

import discord
from sqlalchemy import delete, event, select

import config
from cogs import music, xp_events
from cogs.giveaway import GiveawayCog
from database import db
from database.models import (
    AnnouncementRecord, Base, Birthday, BotLeaderLock, FilteredWord, GiveawayData, HostTelemetry, MemberXP, ModerationAction,
    ServerPoll, ServerSuggestion, SetupPost, SquadRequestData, StaffNote, TempBanRecord, TicketRecord, UserStreak,
    VerifiedMember, Warning,
)
from radio import manager
from web.backend import data

SAMPLES = Path(__file__).parent / "sample_data"
SECTIONS = ("overview", "moderation", "members", "community", "franklin")
STAFF = (*(f"/api/{name}" for name in SECTIONS), "/api/members/search", f"/api/members/{PLAIN}/case")
OPEN, SECRET_ROOM, VOICE, PRIVATE_THREAD = 50, 51, 52, 53
FRANKLIN, GONE = 777000777000777, 666000666000666
MARK = "zqmarkerz"
NULLS = {"members", "invite_url", "uptime_seconds", "records", "latency_ms", "joined_at",  # the prompt allows these
         "oldest_ticket_at", "next_unban_at", "longest_streak_member", "url"}  # nothing to name when a list is empty


def ago(**time):
    return data.utc_now() - timedelta(**time)


async def add(*items):
    async with await db.get_session() as session:
        session.add_all(items)
        await session.commit()


async def dump():
    async with db.engine.connect() as connection:
        return {table.name: (await connection.execute(select(table))).all() for table in Base.metadata.sorted_tables}


# ── Fake Discord ──────────────────────────────────────────────

class Channel:
    def __init__(self, id, name, public=True, kind=discord.ChannelType.text):
        self.id, self.name, self.type, self.public, self.messages, self.error, self.fetches = id, name, kind, public, {}, None, 0

    def permissions_for(self, role):
        assert role.id == MEMBER_ROLE
        return NS(view_channel=self.public)

    async def fetch_message(self, id):
        self.fetches += 1
        if self.error:
            raise self.error
        if id not in self.messages:
            raise not_found(10008)
        return self.messages[id]


class Reaction:
    def __init__(self, emoji, *people, me=False):
        self.emoji, self.people, self.me, self.count = emoji, people, me, len(people) + me

    async def users(self):
        for person in self.people:
            yield person


class Estate(Site):
    """The website with a server that has channels, and someone from staff signed in."""

    def __init__(self, **state):
        super().__init__(**state)
        bot, guild = self.bot, self.bot.guild
        self.public, self.secret = Channel(OPEN, "🎁・prizes"), Channel(SECRET_ROOM, MARK, public=False)
        self.voice = Channel(VOICE, "🔊・Grand Lounge", kind=discord.ChannelType.voice)
        guild.channels = [self.public, self.secret, self.voice]
        guild.threads = [Channel(PRIVATE_THREAD, MARK, kind=discord.ChannelType.private_thread)]
        guild.get_channel = lambda id: next((c for c in guild.channels if c.id == id), None)
        guild.get_channel_or_thread = lambda id: next((c for c in (*guild.channels, *guild.threads) if c.id == id), None)
        bot.user, bot.latency, bot.boot_timestamp = NS(id=FRANKLIN), 0.0841, int(datetime.now().timestamp()) - 100
        bot.known, bot.lookups = {}, 0
        bot.get_user = lambda id: None
        bot.fetch_user = self.fetch_user
        cog = GiveawayCog.__new__(GiveawayCog)
        cog.bot, cog._active = bot, {}
        bot.get_cog = {"GiveawayCog": cog}.get

    async def fetch_user(self, id):
        self.bot.lookups += 1
        if id not in self.bot.known:
            raise not_found(10013)
        return NS(display_name=self.bot.known[id])

    def message(self, channel, id, *reactions):
        channel.messages[id] = NS(id=id, guild=self.bot.guild, reactions=list(reactions))

    async def __aenter__(self):
        for table in reversed(Base.metadata.sorted_tables):
            async with db.engine.begin() as connection:
                await connection.execute(delete(table))
        await super().__aenter__()
        self.sign_in_as(MIRA)
        return self

    def sign_in_as(self, user):
        self.set_cookie(auth.SESSION_COOKIE, make_session(user))

    async def json(self, path):
        response = await self.get(path)
        assert response.status == 200, (path, response.status, await response.text())
        return await response.json()

    def forget(self):
        """Make every kept answer old enough to be asked for again."""
        kept = self.data._kept
        kept._answers = {key: (made - 100, answer) for key, (made, answer) in kept._answers.items()}

    @property
    def data(self):
        for route in self.client.app.router.routes():
            if route.resource.canonical == "/api/public":
                return route.handler.__closure__[0].cell_contents


def giveaway(id, channel=OPEN, **values):
    return GiveawayData(**{"guild_id": GUILD, "channel_id": channel, "message_id": id, "host_id": MIRA, "prize": "Nitro",
                           "ends_at": ago(hours=-5), **values})


def poll(id, channel=OPEN, **values):
    return ServerPoll(**{"guild_id": GUILD, "channel_id": channel, "message_id": id, "author_id": MIRA, "question": "Which game?",
                         "options_json": '["GTA", "Valorant"]', "created_at": ago(hours=1), **values})


def squad(id, channel=OPEN, **values):
    return SquadRequestData(**{"guild_id": GUILD, "channel_id": channel, "message_id": id, "host_id": MIRA, "game_name": "GTA",
                               "party_size": 4, "details": "mic needed", "member_ids_json": f"[{MIRA}, {PLAIN}]",
                               "created_at": ago(hours=1), **values})


def news(category="ESTATE_NEWS", channel=OPEN, **values):
    return AnnouncementRecord(**{"guild_id": GUILD, "channel_id": channel, "author_id": MIRA, "category": category, "title": "News",
                                 "content": "Text", "created_at": ago(days=1), **values})


def setup(id, channel=OPEN, **values):
    return SetupPost(**{"guild_id": GUILD, "channel_id": channel, "message_id": id, "user_id": MIRA, "category_name": "Gaming Setup",
                        "image_url": "x", "total_votes": 3, "sum_stars": 13, "avg_rating": 4.3333, **values})


def suggestion(id, **values):
    return ServerSuggestion(**{"guild_id": GUILD, "channel_id": OPEN, "message_id": id, "user_id": PLAIN, "suggestion_text": "Movies",
                               "created_at": ago(days=2), **values})


def action(kind, reason="spam", duration=None, user=PLAIN, **values):
    return ModerationAction(**{"guild_id": GUILD, "user_id": user, "moderator_id": MIRA, "action": kind, "reason": reason,
                               "duration": duration, "created_at": ago(hours=3), **values})


def warning(user=PLAIN, **values):
    return Warning(**{"guild_id": GUILD, "user_id": user, "moderator_id": MIRA, "reason": "rude", "created_at": ago(hours=2), **values})


def ban(user=GONE, **values):
    return TempBanRecord(**{"guild_id": GUILD, "user_id": user, "moderator_id": MIRA, "reason": "slurs", "unban_at": ago(hours=-9),
                            "active": True, **values})


def ticket(id, **values):
    return TicketRecord(**{"guild_id": GUILD, "channel_id": OPEN, "thread_id": id, "user_id": PLAIN, "created_at": ago(hours=6), **values})


def song(title="Neon Highway", seconds=222):
    return NS(title=title, duration=seconds, requester=NS(id=PLAIN, display_name=MARK))


def playing(channel=VOICE, **values):
    player = NS(**{"current_song": song(), "current_channel": NS(id=channel), "queue": [song("Palm Avenue", 0)],
                   "is_playing": lambda: True, "count_human_listeners": lambda: 3, **values})
    return patch.object(music, "_GLOBAL_FRANKLIN_RECORDS_PLAYER", player)


def everything():
    """One or more of each thing the website shows."""
    today = data.india_today()
    return [
        giveaway(1, entrant_ids_json=f"[{PLAIN}]"),
        giveaway(2, status="CONCLUDED", ends_at=ago(days=2), entrant_ids_json="[1, 2, 3]", winner_ids_json="[]"),
        poll(3), squad(4), news(), setup(5), suggestion(6), ticket(7), ban(), warning(), warning(user=GONE),
        action("mute", duration="1h", created_at=ago(hours=5)), action("kick", created_at=ago(hours=4)), action("ban", "[Temp-ban 2d] slurs", "2d", user=GONE), action("ban", "raid"),
        action("unban", user=GONE), StaffNote(guild_id=GUILD, user_id=PLAIN, moderator_id=MIRA, note="says sorry", created_at=ago(days=1)),
        FilteredWord(guild_id=GUILD, word="badword", added_by=MIRA),
        MemberXP(guild_id=GUILD, user_id=MIRA, total_xp=900, current_level=41, messages_sent=50),
        MemberXP(guild_id=GUILD, user_id=PLAIN, total_xp=300, current_level=4, messages_sent=9),
        UserStreak(guild_id=GUILD, user_id=MIRA, current_streak=6, max_streak=9, last_date_str=today.isoformat()),
        Birthday(guild_id=GUILD, user_id=MIRA, birth_month=today.month, birth_day=min(today.day, 28), birth_year=1999),
        VerifiedMember(guild_id=GUILD, user_id=PLAIN, verified_at=ago(hours=1)),
        HostTelemetry(instance_name="homedroid", display_name="x", status="ACTIVE", seconds_this_month=500,
                      month_key=data.utc_now().strftime("%Y-%m"), last_heartbeat=ago(seconds=3)),
        HostTelemetry(instance_name="local", display_name="x", status="STANDBY", seconds_this_month=500, month_key="2020-01",
                      last_heartbeat=ago(minutes=5)),
        BotLeaderLock(id=1, leader_name="homedroid", priority=1, last_heartbeat=ago(seconds=3)),
    ]


def with_messages(estate):
    guild = estate.bot.guild
    robot = NS(id=5, bot=True)
    guild.people[MIRA].bot = guild.people[PLAIN].bot = False
    estate.message(estate.public, 1, Reaction("🎉", guild.people[MIRA], guild.people[PLAIN], robot))
    estate.message(estate.public, 3, Reaction("1️⃣", 1, 2, me=True), Reaction("2️⃣", me=True), Reaction("😀", 1, 2, 3))
    guild.scheduled_events = [
        NS(name="Trivia", status=discord.ScheduledEventStatus.scheduled, start_time=datetime(2027, 1, 2, 20, tzinfo=timezone(timedelta(hours=5))),
           location=NS(value=NS(id=VOICE))),
        NS(name="Meet", status=discord.ScheduledEventStatus.active, start_time=datetime(2027, 1, 1, tzinfo=timezone.utc), location=NS(value="Goa")),
        NS(name="Over", status=discord.ScheduledEventStatus.completed, start_time=datetime(2020, 1, 1, tzinfo=timezone.utc), location=NS(value="x")),
    ]


# ── Shapes ────────────────────────────────────────────────────

def same_shape(sample, real, where):
    if real is None:
        assert sample is None or where.rsplit(".", 1)[-1] in NULLS, f"{where} is null"
    elif isinstance(sample, dict):
        assert isinstance(real, dict) and sample.keys() == real.keys(), (where, sample.keys() ^ real.keys())
        for key in sample:
            same_shape(sample[key], real[key], f"{where}.{key}")
    elif isinstance(sample, list):
        assert isinstance(real, list), where
        shapes = {tuple(item): item for item in sample}  # items of "live" come in three shapes
        for item in real:
            assert tuple(item) in shapes, (where, tuple(item))
            same_shape(shapes[tuple(item)], item, f"{where}[]")
    elif sample is not None:
        numbers = (int, float) if isinstance(sample, float) else int
        kind = bool if isinstance(sample, bool) else numbers if isinstance(sample, (int, float)) else type(sample)
        assert isinstance(real, kind) and isinstance(real, bool) == isinstance(sample, bool), (where, sample, real)
        if isinstance(sample, str) and sample.endswith("Z"):
            assert datetime.strptime(real, "%Y-%m-%dT%H:%M:%SZ"), where


async def check_shapes(estate):
    paths = {"public": "/api/public", **{name: f"/api/{name}" for name in SECTIONS},
             "members_search": "/api/members/search?q=", "case": f"/api/members/{PLAIN}/case"}
    answers = {name: await estate.json(path) for name, path in paths.items()}
    for name, answer in answers.items():
        same_shape(json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8")), answer, name)
    return answers


async def test_full():
    async with Estate() as estate:
        with_messages(estate)
        await add(*everything())
        voice = NS(is_connected=lambda: True, is_playing=lambda: False)
        radio = NS(station_id="radio_los_santos", voice_client=voice, count_human_listeners=lambda: 2)
        with playing(), patch.object(manager, "ALL_RADIO_BOTS", [radio]):
            got = await check_shapes(estate)

        public = got["public"]
        assert public["estate"]["members"] == 4 and public["franklin"]["online"] and public["franklin"]["uptime_seconds"] >= 100
        assert public["franklin"]["records"] == {"title": "Neon Highway", "duration_seconds": 222, "channel": "Grand Lounge", "listeners": 3,
                                                 "queue": [{"title": "Palm Avenue", "duration_seconds": 0}]}
        assert [(g["entries"], g["winners"]) for g in public["giveaways"]] == [(2, 1)]  # button and reaction count once, no bots
        assert public["polls"] == [{"question": "Which game?", "options": [{"name": "GTA", "votes": 2}, {"name": "Valorant", "votes": 0}]}]
        assert public["events"] == [{"name": "Meet", "detail": "Goa", "starts_at": "2027-01-01T00:00:00Z"},
                                    {"name": "Trivia", "detail": "Grand Lounge", "starts_at": "2027-01-02T15:00:00Z"}]
        assert public["squads"] == [{"game": "GTA", "detail": "mic needed", "joined": 2, "size": 4}]
        assert public["setups"] == [{"type": "Gaming setup", "rating": 4.3, "votes": 3}]

        over = got["overview"]
        assert [w["type"] for w in over["waiting"]] == ["Ticket", "Suggestion", "Temp ban"]
        assert over["waiting"][0]["url"] == f"https://discord.com/channels/{GUILD}/7" and over["waiting"][2]["member"] == "Former member"
        assert over["figures"]["giveaway_entries"] == 2 and over["franklin"] == {"online": True, "host": "HomeDroid"}
        assert {a["action"] for a in over["recent_actions"]} <= {"Warning", "Timeout for 1 hour", "Kick", "Ban", "Temporary ban", "Unban"}
        assert [item["detail"] for item in over["live"]] == ["Giveaway, 2 entries", "2 votes, GTA leads", "GTA"]
        assert over["live"][2]["name"] == "1 squad" and over["live"][2]["status"] == "2 places left"

        moderation = got["moderation"]
        assert {t["type"]: t["count"] for t in moderation["actions_by_type"]} == {"Warning": 2, "Timeout": 1, "Kick": 1, "Ban": 1, "Temporary ban": 1}
        assert moderation["figures"]["actions_30_days"] == 6 and moderation["figures"]["filtered_words"] == 1

        members = got["members"]
        assert [rank["rank"] for rank in members["levels"]] == [
            "The King", "Yonko", "Warlord", "Fleet Admiral", "Vice Admiral", "Supernova", "Rookie", "Cabin Boy", "Deckhand", "Castaway"]
        assert {r["rank"]: r["count"] for r in members["levels"] if r["count"]} == {"The King": 1, "Deckhand": 1}
        assert [(t["name"], t["streak"]) for t in members["top"]] == [("mira", 6), ("plain", 0)]
        assert members["figures"]["longest_streak_member"] == "mira" and "1999" not in json.dumps(members["birthdays"])

        assert [(g["entries"], g["winners"]) for g in got["community"]["giveaways"]] == [(2, 1), (3, 0)]
        franklin = got["franklin"]
        assert franklin["latency_ms"] == 84
        assert [(h["name"], h["state"], h["seconds_this_month"]) for h in franklin["hosts"]] == [("HomeDroid", "active", 500), ("Local machine", "offline", 0)]
        assert [(s["frequency"], s["connected"], s["playing"], s["listeners"]) for s in franklin["stations"]] == [
            ("106.1", True, False, 2), ("95.6", False, False, 0), ("100.7", False, False, 0)]

        case = got["case"]
        assert case["id"] == str(PLAIN) and case["strikes"] == 1 and case["joined_at"] == "2026-11-04T10:00:00Z"
        assert [(e["type"], e["text"]) for e in case["entries"]] == [  # newest first
            ("Warning", "rude"), ("Ban", "raid"), ("Kick", "spam"), ("Timeout", "spam, 1 hour"), ("Note", "says sorry")]


async def test_empty():
    async with Estate() as estate:
        estate.bot.latency = float("nan")
        with patch.object(music, "_GLOBAL_FRANKLIN_RECORDS_PLAYER", None), patch.object(music, "_GLOBAL_FRANKLIN_RECORDS_BOT", None):
            got = await check_shapes(estate)
            assert music._GLOBAL_FRANKLIN_RECORDS_PLAYER is None  # looking did not create one
        assert got["franklin"]["latency_ms"] is None and got["public"]["franklin"]["records"] is None
        assert len(got["members"]["levels"]) == 10 and len(got["overview"]["verified_by_day"]) == 14


async def test_who_may_ask():
    async with Estate() as estate:
        await add(*everything())
        for path in STAFF:
            response = await estate.get(path)
            assert response.status == 200 and response.headers["Cache-Control"] == "no-store", path
        estate.sign_in_as(PLAIN)
        for path in STAFF:
            await says(await estate.get(path), 403, "no-role")
        estate.sign_in_as(MIRA)
        estate.bot.ws = NS(open=False)  # the old server is still in memory, and the answers are still kept
        for path in STAFF:
            await says(await estate.get(path), 503, "standby")
        estate.client.session.cookie_jar.clear()
        for path in STAFF:
            await says(await estate.get(path), 401, "signed-out")
        response = await estate.get("/api/public")
        assert response.status == 200 and response.headers["Cache-Control"] == "no-cache"


async def test_public_is_private():
    async with Estate() as estate:
        with_messages(estate)
        guild = estate.bot.guild
        guild.people[MIRA].display_name = guild.people[PLAIN].display_name = guild.people[MIRA].name = MARK
        real = 123456789012345678
        await add(
            *everything(),
            FilteredWord(guild_id=GUILD, word=MARK, added_by=MIRA), FilteredWord(guild_id=GUILD, word="100%", added_by=MIRA),
            warning(reason=MARK), action("mute", MARK), ticket(70), suggestion(71, suggestion_text=MARK), ban(reason=MARK),
            StaffNote(guild_id=GUILD, user_id=PLAIN, moderator_id=MIRA, note=MARK),
            news("ANNOUNCEMENT", title=MARK, content=MARK),
            squad(72, details=f"join, {MARK.upper()}!"), squad(73, details="zq**marker**z"), squad(74, game_name=MARK),
            giveaway(75, prize=f"Skin from <@{real}> {real}"), news(title=f"Ask <@!{real}> or @{MARK}", content="**Read** [this](https://evil.example/x)"),
            *(kind for room in (SECRET_ROOM, PRIVATE_THREAD, 999) for kind in (
                giveaway(room * 10, room, prize=MARK), poll(room * 10, room, question=MARK), squad(room * 10, room, game_name="Secret game"),
                news(channel=room, title=MARK), setup(room * 10, room, category_name=MARK))),
        )
        for room in (estate.secret, guild.threads[0]):
            estate.message(room, room.id * 10, Reaction("1️⃣", me=True))
        guild.scheduled_events.append(NS(name=MARK, status=discord.ScheduledEventStatus.scheduled, location=NS(value=NS(id=SECRET_ROOM)),
                                         start_time=datetime(2027, 1, 1, tzinfo=timezone.utc)))
        with playing(SECRET_ROOM):
            text = await (await estate.get("/api/public")).text()
        for private in (MARK, "Secret game", "zqmarker", str(MIRA), str(PLAIN), str(real), str(FRANKLIN), str(GONE), "homedroid", "HomeDroid", "rude", "evil"):
            assert private.lower() not in text.lower(), private
        answer = json.loads(text)
        assert answer["franklin"]["records"] is None
        assert sorted(s["detail"] for s in answer["squads"]) == ["", "", "mic needed"]
        assert {n["title"] for n in answer["news"]} == {"News", "Ask or"} and "Read this" in {n["text"] for n in answer["news"]}
        assert len(answer["giveaways"]) == 2 and len(answer["polls"]) == 1

        # Without the role there is no telling what is public.
        for role in (0, 404):
            with patch.object(config.Roles, "GENTLEMEN", role), playing():
                estate.forget()
                answer = await estate.json("/api/public")
            assert not any(answer[name] for name in ("giveaways", "polls", "squads", "news", "setups"))
            assert [e["name"] for e in answer["events"]] == ["Meet"] and answer["franklin"]["records"] is None  # not in a channel


async def test_standby_host():
    async with Estate() as estate:
        await add(*everything())
        estate.bot.ready = False
        answer = await estate.json("/api/public")
        assert answer["estate"]["members"] is None and answer["franklin"] == {"online": True, "uptime_seconds": None, "records": None}
        async with await db.get_session() as session:
            (await session.get(BotLeaderLock, 1)).last_heartbeat = ago(seconds=31)
            await session.commit()
        estate.forget()
        assert (await estate.json("/api/public"))["franklin"]["online"] is False


def broken_database():
    return patch.object(data, "get_session", side_effect=RuntimeError(f"postgresql://{MARK}@host"))


async def test_shared_reads():
    statements = []
    event.listen(db.engine.sync_engine, "before_cursor_execute", lambda *a: statements.append(a[2]))
    async with Estate() as estate:
        await add(*everything())
        statements.clear()
        await estate.json("/api/public")
        one_read, _ = len(statements), statements.clear()

        estate.forget()
        slow = data.get_session

        async def slowly():
            await asyncio.sleep(0.2)
            return slow()
        with patch.object(data, "get_session", slowly):
            # Someone who closes the page does not stop the read for the others.
            leaver = asyncio.create_task(estate.data._kept.get("public", 30, estate.data._public))
            await asyncio.sleep(0.05)
            leaver.cancel()
            answers = await asyncio.gather(*(estate.json("/api/public") for _ in range(100)))
        assert len(statements) == one_read and all(a == answers[0] for a in answers), (len(statements), one_read)
        assert all(s.lstrip().upper().startswith("SELECT") for s in statements)

        with broken_database():
            estate.forget()
            assert await estate.json("/api/public") == answers[0]  # the last good answer
            for _ in range(3):
                estate.forget()
            await says(await estate.get("/api/public"), 500, "data-unavailable")  # more than five minutes old


async def test_broken_database():
    async with Estate() as estate:
        for broken in (broken_database(), patch.object(db, "SessionLocal", None)):  # down, or not started yet
            with broken:
                for path in STAFF:
                    await says(await estate.get(path), 500, "data-unavailable")
                estate.bot.ready = False
                await says(await estate.get("/api/public"), 500, "data-unavailable")
                estate.bot.ready = True

        async def never():
            await asyncio.sleep(60)
        with patch.object(data, "get_session", never), patch.object(data, "REQUEST_LIMIT", 0.05):
            for path in STAFF:
                await says(await estate.get(path), 500, "data-unavailable")
        assert (await estate.get("/api/overview")).status == 200  # and it recovers by itself
        await says(await estate.get("/api/members/424242/case"), 404, "not-found")
        for bad in ("abc", "0", "-1", "9" * 19, "9" * 30, "1.5", "%D9%A1"):
            await says(await estate.get(f"/api/members/{bad}/case"), 400, "bad-request")
    assert MARK not in LOGS.getvalue()


async def test_totals():
    # 20:00 UTC on 9 December is already 10 December in India.
    async with Estate() as estate:
        now = datetime(2026, 12, 9, 20, 0)
        for id in range(5000, 5012):
            estate.bot.guild.add(id, f"m{id}")
        times = [datetime(2026, 12, 9, 18, 29, 59), datetime(2026, 12, 9, 18, 30), datetime(2026, 11, 26, 18, 30), datetime(2026, 11, 26, 18, 29, 59)]
        await add(
            *(VerifiedMember(guild_id=GUILD, user_id=i, verified_at=at) for i, at in enumerate(times)),
            VerifiedMember(guild_id=1, user_id=1, verified_at=now),
            *(MemberXP(guild_id=GUILD, user_id=id, total_xp=5, current_level=(id - 5000) * 4, messages_sent=id % 3) for id in range(5000, 5012)),
            MemberXP(guild_id=GUILD, user_id=GONE, total_xp=9999, current_level=9, messages_sent=9),
            *(UserStreak(guild_id=GUILD, user_id=5000 + i, current_streak=days, last_date_str=last)
              for i, (days, last) in enumerate([(3, "2026-12-10"), (5, "2026-12-09"), (8, "2026-12-08")])),
            UserStreak(guild_id=GUILD, user_id=GONE, current_streak=99, last_date_str="2026-12-10"),
            *(Birthday(guild_id=GUILD, user_id=user, birth_month=month, birth_day=day, birth_year=2000)
              for user, month, day in ((5000, 12, 10), (5001, 12, 9), (5002, 2, 8), (5003, 2, 9), (GONE, 12, 11))),
        )
        with patch.object(data, "utc_now", return_value=now):
            members, overview = await estate.json("/api/members"), await estate.json("/api/overview")
        days = {day["date"]: day["count"] for day in members["verified_by_day"]}
        assert len(days) == 14 and days["2026-11-27"] == 1 and days["2026-12-09"] == 1 and days["2026-12-10"] == 1 and "2026-11-26" not in days
        assert sum(days.values()) == overview["figures"]["verified_14_days"] == 3 and overview["verified_by_day"] == members["verified_by_day"]
        assert sum(rank["count"] for rank in members["levels"]) == members["figures"]["earning_xp"] == 8
        assert members["figures"]["longest_streak"] == 5 and members["figures"]["longest_streak_member"] == "m5001"
        assert members["birthdays"] == [{"name": "m5000", "date": "2026-12-10"}, {"name": "m5002", "date": "2027-02-08"}]  # 60 days
        assert all(person["name"] != "Former member" for person in members["top"])

        # 29 February
        async with await db.get_session() as session:
            session.add(Birthday(guild_id=GUILD, user_id=5004, birth_month=2, birth_day=29))
            await session.commit()
            for today, expected in ((date(2027, 2, 20), "2027-02-28"), (date(2028, 2, 20), "2028-02-29")):
                assert await estate.data._birthdays(session, {5004: NS(display_name="x")}, today) == [{"name": "x", "date": expected}]


async def test_old_things_are_left_out():
    async with Estate() as estate:
        for id in (1, 2, 3):
            estate.message(estate.public, id, Reaction("1️⃣", me=True))
        await add(
            giveaway(1, ends_at=ago(minutes=1)), giveaway(2, status="CANCELLED"), giveaway(4, status="CONCLUDED", ends_at=ago(days=15)),
            giveaway(5, status="CONCLUDED", winner_ids_json="[1]"),  # ended early by staff
            poll(3, created_at=ago(days=8)), poll(9),  # the message of 9 is gone
            squad(6, created_at=ago(hours=25)), squad(7, status="FULL"), squad(8, status="CANCELLED"),
            suggestion(10, created_at=ago(days=31)), suggestion(11, status="APPROVED"),
            ban(unban_at=ago(minutes=1)), ban(active=False), ticket(12, status="CLOSED"), news(created_at=ago(days=31)), setup(13, total_votes=0),
            action("kick", created_at=ago(days=31)), action("unban"), warning(guild_id=1), giveaway(14, guild_id=1), ticket(15, guild_id=1),
        )
        public, overview, community, moderation = [await estate.json(f"/api/{name}") for name in ("public", "overview", "community", "moderation")]
        assert not any(public[name] for name in ("giveaways", "polls", "squads", "news", "setups"))
        assert overview["waiting"] == overview["live"] == [] and overview["figures"]["suggestions"] == overview["figures"]["temp_bans"] == 0
        assert moderation["tickets"] == moderation["temp_bans"] == moderation["actions_by_type"] == []
        assert community["squads"] == community["suggestions"] == community["polls"] == community["setups"] == []
        assert [g["winners"] for g in community["giveaways"]] == [1] and community["giveaways"][0]["ends_at"] <= data.iso(data.utc_now())


async def test_reactions():
    """Discord is asked once a minute, for five messages at a time, and the last known count stands in when it fails."""
    async with Estate() as estate:
        await add(*(giveaway(id, entrant_ids_json="[1, 2, 3]") for id in range(1, 13)))
        busy = most = 0

        async def fetch(id):
            nonlocal busy, most
            busy, most = busy + 1, max(most, busy + 1)
            await asyncio.sleep(0.02)
            busy -= 1
            return NS(id=id, guild=estate.bot.guild, reactions=[Reaction("🎉", *(NS(id=i, bot=False) for i in range(10, 19)))])
        with patch.object(estate.public, "fetch_message", fetch), patch.object(GiveawayCog, "get_entrants", reactors):
            assert (await estate.json("/api/overview"))["figures"]["giveaway_entries"] == 12 * 9
        assert most == 5
        estate.public.error = RuntimeError("down")
        estate.forget()
        assert (await estate.json("/api/overview"))["figures"]["giveaway_entries"] == 12 * 9
        estate.data._kept._answers.clear()
        assert (await estate.json("/api/overview"))["figures"]["giveaway_entries"] == 12 * 3  # what the database knows
        asked = estate.public.fetches
        await estate.json("/api/community")
        assert estate.public.fetches == asked + 12  # a failure is not remembered as an answer


async def reactors(cog, message):
    return [person async for person in message.reactions[0].users()]


async def test_names():
    async with Estate() as estate:
        strangers = range(8001, 8009)
        estate.bot.known = {id: f"known {id - 8000}" for id in strangers if id != 8001}
        await add(*(ticket(id, user_id=id, created_at=ago(hours=9000 - id)) for id in strangers), warning(moderator_id=FRANKLIN))
        names = [t["member"] for t in (await estate.json("/api/moderation"))["tickets"]]
        assert names == ["Former member", "known 2", "known 3", "known 4", "known 5"] + ["Former member"] * 3 and estate.bot.lookups == 5
        estate.forget()
        names = [t["member"] for t in (await estate.json("/api/moderation"))["tickets"]]
        assert names[4:] == ["known 5", "known 6", "known 7", "known 8"] and estate.bot.lookups == 8  # only the new ones
        assert (await estate.json("/api/overview"))["recent_actions"][0]["by"] == "Franklin"


async def test_search():
    async with Estate() as estate:
        guild = estate.bot.guild
        for id, name in enumerate(("100% real", "under_score", "o'brien \"x\"", "UPPER", "back\\slash", *(f"twin{i}" for i in range(9))), 6000):
            guild.add(id, name)
        guild.people[6003].name = "handle"
        guild.people[6004].joined_at = datetime(2030, 1, 1, tzinfo=timezone.utc)
        await add(warning(GONE, created_at=ago(minutes=5)), warning(GONE), *(warning(6001) for _ in range(7)), action("kick", user=6002, created_at=ago(minutes=1)))

        async def found(text):
            response = await estate.client.get("/api/members/search", params={"q": text})
            assert response.status == 200, text
            return (await response.json())["results"]

        async def names(text):
            return [r["name"] for r in await found(text)]
        assert await names("%") == ["100% real"] and await names("_") == ["under_score"] and await names("\\") == ["back\\slash"]
        assert await names("'") == ["o'brien \"x\""] and await names("upper") == ["UPPER"] and await names(" HANDLE ") == ["UPPER"]
        assert await names("' OR 1=1 --") == [] and await names("x" * 5000) == []
        assert len(await found("twin")) == 8
        assert await found("6001") == [{"id": "6001", "name": "under_score", "strikes": 7}]
        assert await found(str(GONE)) == [{"id": str(GONE), "name": "Former member", "strikes": 2}] and await found(str(GONE)[:-1]) == []
        first = await found("")
        assert [r["id"] for r in first[:4]] == ["6002", str(GONE), "6001", "6004"] and len(first) == 8
        case = await estate.json(f"/api/members/{GONE}/case")
        assert case["joined_at"] is None and case["name"] == "Former member" and case["strikes"] == 2


async def test_log():
    with tempfile.TemporaryDirectory() as folder:
        file = os.path.join(folder, "architect.log")
        token = "MTIzNDU2Nzg5MDEyMzQ1Njc4.GabcDE.fake-part_with-dashes_and-letters0"
        lines = ["2026-12-26 10:00:00  INFO      Old                   line"] * 9000 + [
            "2026-12-27 10:00:00  INFO      Host                  'homedroid' is running the bot",
            "[2026-12-27 10:00:01] [WARNING] architect.tts: an older format",
            f"2026-12-27 10:00:02  ERROR     Bot                   token={token} at https://user:pw@db.example/x  [architect]",
            "Traceback (most recent call last):", '  File "main.py", line 1, in x', "ValueError: https://secret.example",
            "2026-12-27 10:00:03  INFO      TTS                   " + "word " * 100, "A" * 300_000]
        Path(file).write_text("\n".join(lines[:-1]), encoding="utf-8")
        with patch.object(data, "LOG_FILE", file):
            found = data.read_log()
        assert len(found) == 8 and [line["text"] for line in found[2:4]] == ["architect.tts: an older format", "Host: 'homedroid' is running the bot"]
        assert found[1]["text"] == "Bot: token=[hidden] at [link] [architect]", found[1]
        text = json.dumps(found)
        assert token not in text and "fake-part" not in text and "example" not in text and "Traceback" not in text and "main.py" not in text
        assert len(found[0]["text"]) <= 160 and found[0]["text"].endswith("word…")
        local = datetime(2026, 12, 27, 10, 0, 3).astimezone(timezone.utc)
        assert found[0]["at"] == data.iso(local)
        with patch.object(data, "LOG_FILE", file + "x"):
            assert data.read_log() == []

        # Today's format has no year. The website's own visits are left out, or staff would only read about themselves.
        lines = ["31 Dec 23:59:59  INFO      🎵  Music                 a song", "01 Jan 00:00:01  INFO      [✔] Database",
                 "01 Jan 00:00:02  INFO      📊  Overview              ✅ 12 ms", "01 Jan 00:00:03  WARNING   ⚠️  Discord               lost  [architect]"]
        Path(file).write_text("\n".join(lines), encoding="utf-8")
        with patch.object(data, "LOG_FILE", file):
            found = data.read_log()
        assert [line["text"] for line in found] == ["Discord: lost [architect]", "Database", "Music: a song"], found
        times = [datetime.fromisoformat(line["at"][:-1]) for line in found]
        assert times[0] - times[2] == timedelta(seconds=4) and data.utc_now() - timedelta(days=367) < times[0] < data.utc_now() + timedelta(days=1)


async def test_text():
    for raw, clean in {
        "**bold** __under__ ~~no~~ ||hidden|| `code`": "bold under no hidden code",
        "# Big\n> quote\n-# small": "Big quote small",
        "snake_case stays, _this_ goes": "snake_case stays, this goes",
        "hi <@123> <@!123> <@&123> <#123> <:pog:123> <a:pog:123> <t:123:R> </play music:123> there": "hi there",
        "@everyone @here @some.one look": "look",
        "a https://x.example/y b www.x.example c discord.gg/abc d example.com e x.example/path f": "a b c d e f",
        "exa*mple.com/x ht\u200btps://x.example ok": "ok",
        "[click](https://x.example) now": "click now",
        "id 123456789012345678 end": "id end",
        "Ranked, Gold 2.5 and up": "Ranked, Gold 2.5 and up",
        None: "",
    }.items():
        assert data.plain(raw) == clean, (raw, data.plain(raw))
    long = data.plain("word " * 60)
    assert len(long) <= 120 and long.endswith("word…") and len(data.plain("x" * 500)) == 120
    started = asyncio.get_running_loop().time()
    for nasty in ("a" * 9000, "a-" * 4500, "a." * 4500, "_" * 9000, "[" * 9000, "<@" * 4500):
        data.plain(nasty)
    assert asyncio.get_running_loop().time() - started < 2


async def test_season_and_boost():
    async with Estate() as estate:
        for value, expected in (("diwali", "diwali"), (" Winter ", "winter"), ("summer", "gta-vi"), ("", "gta-vi")):
            with patch.dict(os.environ, {"DASHBOARD_SEASON": value}):
                estate.forget()
                assert (await estate.json("/api/public"))["season"] == expected
        for invite, expected in (("", None), ("https://discord.gg/abc", "https://discord.gg/abc")):
            with patch.object(config, "SERVER_INVITE", invite):
                estate.forget()
                assert (await estate.json("/api/public"))["estate"]["invite_url"] == expected
        until = datetime.now(timezone.utc) + timedelta(hours=1)
        for boost, name in ((2.0, "Double XP"), (1.5, "1.5x XP")):
            with patch.multiple(xp_events, xp_multiplier=boost, multiplier_end=until):
                estate.forget()
                assert (await estate.json("/api/overview"))["live"] == [{"name": name, "detail": "All channels", "ends_at": data.iso(until)}]


# ── What each rank unlocks ────────────────────────────────────

CASTAWAY, DECKHAND, CABIN_BOY, ROOKIE, PATRON, BOTS = 21, 22, 23, 24, 31, 32
RANKS = {0: (CASTAWAY, "Castaway"), 1: (DECKHAND, "Deckhand"), 5: (CABIN_BOY, "Cabin Boy"), 10: (ROOKIE, "Rookie")}
ROBOT = 888


def house(roles=(), rooms=()):
    """A server made of real py-cord objects. roles: {id: permissions}. rooms: (name, kind, {role or member id: (allow, deny)})."""
    bits = lambda names: str(discord.Permissions(**dict.fromkeys(names.split(), True)).value)
    given = {GUILD: "view_channel send_messages connect", MEMBER_ROLE: "add_reactions", BOSS_ROLE: "", PATRON: "", BOTS: "",
             **dict.fromkeys((CASTAWAY, DECKHAND, CABIN_BOY, ROOKIE), ""), **dict(roles)}
    people = {MIRA, ROBOT}
    state = MagicMock(self_id=FRANKLIN, member_cache_flags=discord.MemberCacheFlags.all(), shard_count=None)
    state.store_user = lambda user: discord.User(state=state, data=user)
    return discord.Guild(state=state, data={
        "id": str(GUILD), "name": "Estate",
        "roles": [{"id": str(id), "name": str(id), "permissions": bits(names), "position": n, "color": 0, "colors": {"primary_color": 0},
                   "hoist": False, "managed": False, "mentionable": False} for n, (id, names) in enumerate(given.items()) if names is not None],
        "members": [{"user": {"id": str(id), "username": "someone", "discriminator": "0", "avatar": None, "bot": id == ROBOT},
                     "roles": [str(BOTS)] if id == ROBOT else [], "joined_at": "2026-01-01T00:00:00+00:00", "flags": 0} for id in people],
        "channels": [{"id": str(500 + n), "name": name, "type": {"text": 0, "voice": 2, "category": 4}[kind], "position": n, "permission_overwrites": [
            {"id": str(id), "type": int(id in people), "allow": bits(allow), "deny": bits(deny)} for id, (allow, deny) in who.items()]}
            for n, (name, kind, who) in enumerate(rooms)],
    })


SHUT = {GUILD: ("", "view_channel")}
SEES = ("view_channel", "")


def gains(guild, notes=None, ranks=RANKS):
    with patch.object(config, "LEVEL_ROLES", ranks), patch.object(config, "RANK_NOTES", notes or {}):
        found = data.rank_gains(guild)
    json.dumps(found)
    return {rank["level"]: rank for rank in found}


async def test_rank_gains_are_not_repeated():
    got = gains(house(
        {MEMBER_ROLE: "add_reactions embed_links", CASTAWAY: "embed_links", DECKHAND: "attach_files embed_links", CABIN_BOY: "attach_files send_polls",
         ROOKIE: "attach_files add_reactions"},
        [("🛋️・lounge", "text", {}),
         ("🥃・cabin", "text", {**SHUT, CABIN_BOY: SEES, ROOKIE: SEES}),
         ("🎬・cinema", "voice", {GUILD: ("", "connect"), ROOKIE: ("connect stream", "")}),
         ("Cabins", "category", {**SHUT, CABIN_BOY: SEES})]), {5: ["Your own colour"]})
    assert list(got) == [0, 1, 5, 10] and all(rank["known"] for rank in got.values())
    assert got[0]["powers"] == [] and got[0]["rooms"] == []  # every member can already do that
    assert got[1]["powers"] == ["Attach files"] and got[1]["rooms"] == []
    assert got[5]["powers"] == ["Create polls"] and got[5]["rooms"] == [{"name": "cabin", "voice": False}] and got[5]["notes"] == ["Your own colour"]
    assert got[10]["powers"] == ["Share your screen or camera"] and got[10]["rooms"] == [{"name": "cinema", "voice": True}] and got[10]["notes"] == []


async def test_rank_gains_hide_private_rooms():
    hidden = [
        ("staff", "text", {**SHUT, BOSS_ROLE: SEES}),
        ("staff-files", "text", {**SHUT, BOSS_ROLE: SEES, ROOKIE: ("attach_files", "")}),
        ("ticket-1", "text", {**SHUT, BOSS_ROLE: SEES, MIRA: SEES}),
        ("patrons", "text", {**SHUT, PATRON: SEES}),
        ("patrons-and-rookies", "text", {**SHUT, PATRON: SEES, ROOKIE: SEES}),
        ("members", "text", {**SHUT, MEMBER_ROLE: SEES}),
        ("locked-voice", "voice", {GUILD: ("", "connect"), ROOKIE: SEES}),
    ]
    shown = ("rookies", "text", {**SHUT, BOSS_ROLE: SEES, BOTS: SEES, ROOKIE: SEES})
    got = gains(house({ROOKIE: "administrator manage_messages kick_members mention_everyone move_members"}, [*hidden, shown]))
    assert got[10] == {"level": 10, "known": True, "powers": [], "rooms": [{"name": "rookies", "voice": False}], "notes": []}
    assert not any(got[level]["rooms"] or got[level]["powers"] for level in (0, 1, 5))
    assert not [name for name in data.RANK_POWERS if re.search("manage|kick|ban|moderate|mute|deafen|move|administrator|mention|view_", name)]
    assert set(data.RANK_POWERS) <= set(discord.Permissions.VALID_FLAGS)


async def test_rank_gains_from_the_role_itself():
    bar = [("bar", "voice", {})]
    base = {GUILD: "view_channel", ROOKIE: "connect"}
    assert gains(house(base, bar))[10]["rooms"] == [{"name": "bar", "voice": True}]
    assert gains(house({**base, PATRON: "connect"}, bar))[10]["rooms"] == []  # patrons get in too


async def test_rank_gains_without_roles():
    unknown = {"known": False, "powers": [], "rooms": []}
    got = gains(house({CABIN_BOY: None, ROOKIE: "attach_files"}, [("lounge", "text", {})]))
    assert got[5] == {"level": 5, "notes": [], **unknown} and got[1]["known"] and got[10]["powers"] == ["Attach files"]
    for guild in (None, house({MEMBER_ROLE: None})):  # without the member role there is no telling what everyone has already
        got = gains(guild, {1: ["A note"]})
        assert list(got) == [0, 1, 5, 10] and all(unknown.items() <= rank.items() for rank in got.values()) and got[1]["notes"] == ["A note"]
    assert not gains(house(), ranks={0: (0, "Castaway")})[0]["known"]  # the role is not set up


async def test_ranks_in_the_public_answer():
    async with Estate() as estate:
        ranks = (await estate.json("/api/public"))["ranks"]
        assert [rank["level"] for rank in ranks] == sorted(config.LEVEL_ROLES) and not any(rank["known"] for rank in ranks)
        real = house({ROOKIE: "attach_files"}, [("lounge", "text", {})])
        guild = estate.bot.guild
        guild.default_role, guild.roles, guild.get_role, guild.by_category = real.default_role, real.roles, real.get_role, real.by_category
        guild.channels = real.channels
        with patch.object(config, "LEVEL_ROLES", RANKS):
            estate.forget()
            assert (await estate.json("/api/public"))["ranks"][3]["powers"] == ["Attach files"]
            estate.bot.ready = False
            estate.forget()
            assert not any(rank["known"] or rank["powers"] for rank in (await estate.json("/api/public"))["ranks"])


async def test_nothing_is_written():
    async with Estate() as estate:
        with_messages(estate)
        await add(*everything())
        before = await dump()
        with playing():
            for path in ("/api/public", *STAFF, "/api/members/search?q=a"):
                await estate.json(path)
        assert await dump() == before


async def main():
    logging.getLogger("architect").addHandler(logging.StreamHandler(LOGS))
    logging.getLogger("architect").propagate = False
    await db.setup()
    assert db.engine.dialect.name == "sqlite", "tests must never touch the real database"
    with (patch.object(config, "GUILD_ID", GUILD), patch.object(config, "ALL_STAFF", {BOSS_ROLE}),
          patch.object(config.Roles, "GENTLEMEN", MEMBER_ROLE), patch.dict(os.environ, {"INSTANCE_NAME": "homedroid"})):
        for name, test in list(globals().items()):
            if name.startswith("test_"):
                await test()
                print("ok ", name)
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
