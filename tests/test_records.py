"""Run: python -m tests.test_records

Checks what Franklin saves. Uses a temporary SQLite file and fake Discord objects, never the real ones.
A "restart" is a new cog that knows nothing except what is in the database.
"""
import asyncio
import itertools
import json
import logging
import os
import sys
import tempfile
import traceback
from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

_folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + os.path.join(_folder.name, "test.db").replace("\\", "/")

import discord  # noqa: E402
from sqlalchemy import delete, select, update  # noqa: E402

import config  # noqa: E402
import cogs.automod as automod  # noqa: E402
import cogs.birthday as birthday  # noqa: E402
import cogs.giveaway as giveaway  # noqa: E402
import cogs.moderation as moderation  # noqa: E402
import cogs.streaks as streaks  # noqa: E402
import cogs.tickets as tickets  # noqa: E402
import cogs.utility as utility  # noqa: E402
from database import db  # noqa: E402
from database.models import (  # noqa: E402
    Base, GiveawayData, MemberXP, ModerationAction, SquadRequestData, TempBanRecord, TicketRecord, UserStreak,
)

GUILD = config.GUILD_ID = 900000000000000001
message_ids = itertools.count(1000)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def rows(model):
    async with await db.get_session() as session:
        return (await session.scalars(select(model).order_by(model.id))).all()


async def add(*items):
    async with await db.get_session() as session:
        session.add_all(items)
        await session.commit()


async def change(model, **values):
    async with await db.get_session() as session:
        await session.execute(update(model).values(**values))
        await session.commit()


def http_error(kind, status, code=0):
    return kind(NS(status=status, reason="test"), {"code": code, "message": "test"})


def broken_db():
    return MagicMock(side_effect=RuntimeError("database is down"))


# ── Fake Discord ──────────────────────────────────────────────

class Reaction:
    emoji = "🎉"

    def __init__(self, *people):
        self.people = people

    async def users(self):
        for person in self.people:
            yield person


class Estate:
    """One server that outlives restarts of the bot."""

    def __init__(self):
        self.members = {}
        self.messages = {}
        self.guild = MagicMock(id=GUILD, icon=None, text_channels=[], owner_id=0)
        self.guild.name = "Estate"
        self.guild.get_member = self.members.get
        self.guild.fetch_member = AsyncMock(side_effect=http_error(discord.NotFound, 404, 10007))
        self.guild.get_channel.return_value = None
        self.guild.unban = AsyncMock()
        self.channel = MagicMock(spec=discord.TextChannel, id=50, guild=self.guild, mention="#prizes")
        self.channel.name = "prizes"
        self.channel.send = AsyncMock(side_effect=self._send)
        self.channel.fetch_message = AsyncMock(side_effect=self._fetch)
        self.channel.get_partial_message = lambda id: NS(id=id, channel=self.channel)

    def member(self, id, bot=False):
        person = MagicMock(spec=discord.Member, id=id, bot=bot, mention=f"<@{id}>", display_name=f"m{id}", roles=[], guild=self.guild)
        person.name = f"m{id}"
        self.members[id] = person
        return person

    async def _send(self, **kwargs):
        message = MagicMock(id=next(message_ids), channel=self.channel, guild=self.guild, embeds=[kwargs["embed"]], reactions=[])
        message.edit = AsyncMock(side_effect=lambda **k: setattr(message, "embeds", [k["embed"]]))
        message.add_reaction = AsyncMock()
        self.messages[message.id] = message
        return message

    async def _fetch(self, id):
        if id not in self.messages:
            raise http_error(discord.NotFound, 404, 10008)
        return self.messages[id]

    def announcements(self):
        return [c.kwargs["content"] for c in self.channel.send.await_args_list if "Congratulations" in (c.kwargs.get("content") or "")]

    def bot(self):
        """A freshly started Franklin."""
        bot = MagicMock(user=NS(id=1), loop=asyncio.get_running_loop())
        bot.wait_until_ready = AsyncMock(side_effect=asyncio.Event().wait)  # background loops stay asleep
        bot.get_guild.return_value = self.guild
        bot.get_channel.return_value = self.channel
        bot.fetch_user = AsyncMock(side_effect=lambda id: self.members[id])
        return bot

    def press(self, person, message):
        return MagicMock(
            user=person, message=message, guild=self.guild,
            response=NS(defer=AsyncMock(), send_message=AsyncMock(), is_done=lambda: True), followup=NS(send=AsyncMock()),
        )

    def ctx(self, author):
        return MagicMock(author=author, guild=self.guild, defer=AsyncMock(), respond=AsyncMock())


async def launch(estate, cog, duration="1h", winners=1):
    host = estate.member(10)
    setup = giveaway.GiveawaySetupView(cog, giveaway.GiveawayConfig(
        prize="Nitro", host=host, duration_str=duration, winner_count=winners, target_channel=estate.channel,
    ), estate.guild)
    await setup.execute_launch(estate.press(host, None))
    message = list(estate.messages.values())[-1]
    return message, estate.channel.send.await_args.kwargs["view"]


async def enter(estate, view, message, person):
    interaction = estate.press(person, message)
    await view.enter_button.callback(interaction)
    return interaction.followup.send.await_args.args[0]


# ── Giveaways ─────────────────────────────────────────────────

async def test_launch_saves_time_without_zone():
    estate = Estate()
    cog = giveaway.GiveawayCog(estate.bot())
    saved = []
    real_init = GiveawayData.__init__

    def spy(self, **values):
        saved.append(values)
        real_init(self, **values)

    with patch.object(GiveawayData, "__init__", spy):
        await launch(estate, cog)
    # The value itself: SQLite would accept a zone here, PostgreSQL refuses it.
    assert saved[0]["ends_at"].tzinfo is None
    assert abs(saved[0]["ends_at"] - now() - timedelta(hours=1)) < timedelta(seconds=5)
    assert [r.status for r in await rows(GiveawayData)] == ["ACTIVE"]


async def test_button_entries_count():
    estate = Estate()
    cog = giveaway.GiveawayCog(estate.bot())
    message, view = await launch(estate, cog, winners=5)
    button_only, both, robot, changed_mind = (estate.member(i, bot=i == 22) for i in (20, 21, 22, 23))
    message.reactions = [Reaction(both, robot)]

    # At the same moment: no entry may overwrite another.
    said = await asyncio.gather(*(enter(estate, view, message, p) for p in (button_only, both, robot, changed_mind)))
    assert all("You have entered" in s for s in said), said
    assert "removed your entry" in await enter(estate, view, message, changed_mind)
    assert json.loads((await rows(GiveawayData))[0].entrant_ids_json) == [20, 21, 22]
    assert sorted(p.id for p in await cog.get_entrants(message)) == [20, 21]

    shown = estate.press(button_only, message)
    await view.entrants_button.callback(shown)
    assert "`2 total" in shown.followup.send.await_args.args[0]

    await cog._end_giveaway(message, "Nitro", 5, estate.members[10], timedelta(0))
    row = (await rows(GiveawayData))[0]
    assert row.status == "CONCLUDED"
    assert json.loads(row.entrant_ids_json) == [20, 21] and sorted(json.loads(row.winner_ids_json)) == [20, 21]
    assert "already ended" in await enter(estate, view, message, changed_mind)

    # A reroll replaces the winners, never picks the last one again and also knows the button entries.
    message.reactions = []
    estate.members.pop(21)
    async with await db.get_session() as session:
        await session.execute(update(GiveawayData).values(winner_ids_json="[21]"))
        await session.commit()
    await cog._trigger_reroll_from_ui(estate.press(button_only, message), message, "Nitro", 1)
    assert json.loads((await rows(GiveawayData))[0].winner_ids_json) == [20]


async def test_no_entries_and_deleted_message():
    estate = Estate()
    cog = giveaway.GiveawayCog(estate.bot())
    empty, _ = await launch(estate, cog)
    await cog._end_giveaway(empty, "Nitro", 1, estate.members[10], timedelta(0))
    gone, _ = await launch(estate, cog)
    del estate.messages[gone.id]
    await cog._end_giveaway(gone, "Nitro", 1, estate.members[10], timedelta(0))
    third, _ = await launch(estate, cog)
    await cog.on_raw_message_delete(NS(message_id=third.id))
    result = [(r.status, r.winner_ids_json) for r in await rows(GiveawayData)]
    assert result == [("CONCLUDED", "[]"), ("CANCELLED", "[]"), ("CANCELLED", "[]")], result
    assert not estate.announcements() and not cog._active


async def test_giveaways_survive_restart():
    estate = Estate()
    message, view = await launch(estate, giveaway.GiveawayCog(estate.bot()))
    late, late_view = await launch(estate, giveaway.GiveawayCog(estate.bot()))
    fan = estate.member(20)
    await enter(estate, view, message, fan)
    await enter(estate, late_view, late, fan)
    async with await db.get_session() as session:
        for target, seconds in ((message, 0.5), (late, -3600)):
            await session.execute(update(GiveawayData).where(GiveawayData.message_id == target.id).values(ends_at=now() + timedelta(seconds=seconds)))
        await session.commit()

    bot = estate.bot()
    cog = giveaway.GiveawayCog(bot)
    await asyncio.gather(cog.on_ready(), cog.on_ready())
    await cog.on_ready()
    # Registered once each, and per message, because the button IDs are the same everywhere.
    # (The one without a message is the reroll button of ended giveaways.)
    assert sorted(c.kwargs["message_id"] for c in bot.add_view.call_args_list if c.kwargs) == sorted([message.id, late.id])
    assert cog._active[message.id]["sponsor"] == "<@10>"
    await asyncio.sleep(0.2)
    status = {r.message_id: r.status for r in await rows(GiveawayData)}
    assert status == {message.id: "ACTIVE", late.id: "CONCLUDED"}, status
    assert len(estate.announcements()) == 1

    new_view = next(c.args[0] for c in bot.add_view.call_args_list if c.kwargs.get("message_id") == message.id)
    assert "You have entered" in await enter(estate, new_view, message, estate.member(21))
    await asyncio.sleep(0.8)
    assert {r.status for r in await rows(GiveawayData)} == {"CONCLUDED"}
    assert len(estate.announcements()) == 2
    await cog.on_ready()
    await asyncio.sleep(0.1)
    assert len(estate.announcements()) == 2


async def test_roll_and_timer_draw_once():
    for first in ("timer", "roll"):
        estate = Estate()
        cog = giveaway.GiveawayCog(estate.bot())
        message, view = await launch(estate, cog)
        fan = estate.member(20)
        await enter(estate, view, message, fan)
        # Two processes would not share the lock, so the database claim has to hold on its own as well.
        cog._lock = lambda _: asyncio.Lock()
        both = [
            cog._end_giveaway(message, "Nitro", 1, estate.members[10], timedelta(0)),
            cog._trigger_roll_from_ui(estate.press(fan, message), message, "Nitro", 1),
        ]
        await asyncio.gather(*(both if first == "timer" else both[::-1]))
        assert len(estate.announcements()) == 1, first


async def test_giveaway_without_database():
    """Saving fails from start to end: people can still enter, and it still ends exactly once."""
    estate = Estate()
    cog = giveaway.GiveawayCog(estate.bot())
    with patch.object(giveaway, "GiveawayData", side_effect=RuntimeError("database is down")):
        message, view = await launch(estate, cog)
    assert not await rows(GiveawayData)
    fan = estate.member(20)
    await enter(estate, view, message, fan)
    for _ in range(2):
        await cog._end_giveaway(message, "Nitro", 1, estate.members[10], timedelta(0))
        message.embeds = []
    assert len(estate.announcements()) == 1 and "<@20>" in estate.announcements()[0]


# ── Temporary bans and timeouts ───────────────────────────────

def moderator(estate):
    boss = estate.member(11)
    boss.top_role = 9
    return boss


def target(estate, id=30):
    person = estate.member(id)
    person.top_role = 1
    person.timeout, person.ban, person.kick, person.send = AsyncMock(), AsyncMock(), AsyncMock(), AsyncMock()
    estate.guild.me.top_role = 8
    return person


async def tempban(cog, estate, person, duration="1h"):
    ctx = estate.ctx(moderator(estate))
    await cog.tempban.callback(cog, ctx, person, duration, "spam")
    return ctx


async def test_tempban_survives_restart():
    estate = Estate()
    cog = moderation.ModerationCog(estate.bot())
    person = target(estate)
    ctx = await tempban(cog, estate, person)
    assert ctx.respond.await_count == 1
    row = (await rows(TempBanRecord))[0]
    assert row.active and row.unban_at.tzinfo is None and abs(row.unban_at - now() - timedelta(hours=1)) < timedelta(seconds=5)
    assert not moderation._unban_timers  # one unban, not two

    checker = automod.AutoModCog(estate.bot())
    await checker.temp_ban_checker.coro(checker)
    estate.guild.unban.assert_not_awaited()

    await add(TempBanRecord(guild_id=GUILD, user_id=31, moderator_id=11, reason="x", unban_at=now(), active=True))
    await change(TempBanRecord, unban_at=now() - timedelta(minutes=1))
    outcomes = {30: http_error(discord.HTTPException, 500), 31: None}

    async def unban(user, reason):
        if outcomes[user.id]:
            raise outcomes[user.id]

    estate.guild.unban.side_effect = unban
    await checker.temp_ban_checker.coro(checker)
    assert [r.active for r in await rows(TempBanRecord)] == [True, False]  # one failure does not stop the next

    outcomes[30] = http_error(discord.NotFound, 404, 0)
    await checker.temp_ban_checker.coro(checker)
    assert (await rows(TempBanRecord))[0].active  # an unclear 404 is no proof
    outcomes[30] = http_error(discord.NotFound, 404, 10026)
    await checker.temp_ban_checker.coro(checker)
    assert not (await rows(TempBanRecord))[0].active


async def test_old_row_never_lifts_newer_ban():
    estate = Estate()
    cog = moderation.ModerationCog(estate.bot())
    person = target(estate)
    active = lambda all: [r.active for r in all]

    await tempban(cog, estate, person)
    await tempban(cog, estate, person, "7d")
    assert active(await rows(TempBanRecord)) == [False, True]
    await cog.ban.callback(cog, estate.ctx(moderator(estate)), person, "worse", 0)
    assert active(await rows(TempBanRecord)) == [False, False]

    await tempban(cog, estate, person)
    await cog.unban.callback(cog, estate.ctx(moderator(estate)), "30", "ok")
    assert not any(active(await rows(TempBanRecord)))

    # An unban made in Discord itself, right after one made with the command
    await tempban(cog, estate, person)
    await cog.on_member_unban(estate.guild, person)
    assert not any(active(await rows(TempBanRecord)))

    # Saving failed: the timer in memory takes over, and a newer ban cancels it.
    with patch.object(moderation, "get_session", broken_db()):
        await tempban(cog, estate, person)
    timer = moderation._unban_timers[30]
    await cog.ban.callback(cog, estate.ctx(moderator(estate)), person, "worse", 0)
    await asyncio.sleep(0)
    assert timer.cancelled() and not moderation._unban_timers


async def test_timeouts_saved_once():
    estate = Estate()
    cog = moderation.ModerationCog(estate.bot())
    person, boss = target(estate), moderator(estate)
    await cog.timeout.callback(cog, estate.ctx(boss), person, "10m", "loud")
    for strike in (1, 3, 5, 7, 10):
        await moderation.apply_escalation(person, boss, strike, "spam", estate.guild)
    saved = [(r.action, r.duration, r.moderator_id, r.active) for r in await rows(ModerationAction)]
    assert saved == [
        ("mute", "10m", 11, True), ("mute", "1h", 11, True), ("mute", "24h", 11, True),
        ("kick", None, 11, True), ("ban", None, 11, True),
    ], saved

    # Discord reports the kick and ban back. They are Franklin's own, so they are not saved again.
    entry = NS(target=person, created_at=datetime.now(timezone.utc), user=NS(id=1, mention="F"), reason="x")

    async def audit(limit, action):
        yield entry

    estate.guild.audit_logs = audit
    estate.guild.members, estate.guild.member_count = [], 1
    with patch.object(moderation.asyncio, "sleep", AsyncMock()):
        await cog.on_member_ban(estate.guild, person)
        await cog.on_member_remove(person)
    assert len(await rows(ModerationAction)) == 5

    await cog.untimeout.callback(cog, estate.ctx(boss), person, "fine")
    assert [r.active for r in await rows(ModerationAction)] == [False, False, False, True, True]

    # A timeout Discord refused is not history, and a failed save does not stop a timeout that worked.
    person.timeout.side_effect = http_error(discord.Forbidden, 403)
    await cog.timeout.callback(cog, estate.ctx(boss), person, "10m", "loud")
    await moderation.apply_escalation(person, boss, 3, "spam", estate.guild)
    assert len(await rows(ModerationAction)) == 5
    person.timeout.side_effect = None
    ctx = estate.ctx(boss)
    with patch.object(moderation, "get_session", broken_db()):
        await cog.timeout.callback(cog, ctx, person, "10m", "loud")
    assert "timed out" in ctx.respond.await_args.args[0]


# ── Tickets ───────────────────────────────────────────────────

def ticket(thread_id):
    return TicketRecord(guild_id=GUILD, channel_id=5, thread_id=thread_id, user_id=30, status="OPEN")


async def ticket_states():
    return {r.thread_id: r.status for r in await rows(TicketRecord)}


async def test_ticket_close():
    estate = Estate()
    await add(ticket(70))
    staff = estate.member(11)
    role = MagicMock()
    role.name = "The Enforcer"
    staff.roles = [role]

    async def history(**_):
        return
        yield

    seen = []

    async def archive(locked):
        seen.append((await ticket_states())[70])

    thread = MagicMock(id=70, history=history, send=AsyncMock(), archive=archive)
    thread.name = "ticket-m30"
    press = estate.press(staff, None)
    press.channel = thread
    with patch.object(config, "get_log_channel", return_value=None):
        await tickets.TicketControlView().close_ticket.callback(press)
    row = (await rows(TicketRecord))[0]
    assert (row.status, row.closed_by_id) == ("CLOSED", 11) and row.closed_at.tzinfo is None
    assert seen == ["CLOSED"]  # saved before the thread was archived

    # The archive comes back as an event and must not wipe who closed it.
    cog = tickets.TicketsCog(estate.bot())
    await cog.on_raw_thread_update(NS(guild_id=GUILD, thread_id=70, data={"thread_metadata": {"archived": True, "locked": True}}))
    assert (await rows(TicketRecord))[0].closed_by_id == 11


async def test_ticket_events_and_startup():
    estate = Estate()
    bot = estate.bot()
    cog = tickets.TicketsCog(bot)
    await add(*(ticket(i) for i in range(71, 80)))
    update_event = lambda id, archived, locked: NS(guild_id=GUILD, thread_id=id, data={"thread_metadata": {"archived": archived, "locked": locked}})
    await cog.on_raw_thread_delete(NS(guild_id=GUILD, thread_id=71))
    await cog.on_raw_thread_update(update_event(72, True, True))
    await cog.on_raw_thread_update(update_event(73, True, False))  # Discord archived it by itself
    assert [k for k, v in (await ticket_states()).items() if v == "CLOSED"] == [71, 72]

    answers = {
        73: NS(archived=True, locked=False), 74: http_error(discord.NotFound, 404, 10003), 75: NS(archived=True, locked=True),
        76: NS(archived=False, locked=False), 77: http_error(discord.Forbidden, 403), 78: http_error(discord.DiscordServerError, 503),
        79: asyncio.TimeoutError(),
    }
    bot.fetch_channel = AsyncMock(side_effect=lambda id: answers[id])

    async def fetch(id):
        if isinstance(answers[id], BaseException):
            raise answers[id]
        return answers[id]

    bot.fetch_channel.side_effect = fetch
    with patch.object(tickets, "TicketControlView"), patch.object(tickets, "OpenTicketButton"), patch.object(tickets.asyncio, "sleep", AsyncMock()):
        await cog.on_ready()
        await cog.on_ready()
    assert bot.fetch_channel.await_count == 7  # once after start-up, not on every reconnect
    assert [k for k, v in (await ticket_states()).items() if v == "CLOSED"] == [71, 72, 74, 75]


# ── Streaks ───────────────────────────────────────────────────

def says_hello(estate, id=40):
    author = estate.members.get(id) or estate.member(id)
    return MagicMock(author=author, guild=estate.guild)


def on(day):
    return patch.object(streaks, "today_in_india", return_value=day)


async def test_streak_survives_restart():
    estate = Estate()
    today = datetime(2026, 5, 7).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    await add(
        UserStreak(guild_id=GUILD, user_id=40, current_streak=6, max_streak=9, last_date_str=yesterday, today_claimed=True),
        UserStreak(guild_id=GUILD, user_id=41, current_streak=30, max_streak=30, last_date_str="2026-04-01", today_claimed=True),
    )
    with on(today):
        cog = streaks.StreaksCog(estate.bot())
        with patch.object(streaks, "get_session", broken_db()) as down:
            await cog.on_message(says_hello(estate))
            await cog.on_message(says_hello(estate))
            assert down.call_count == 1  # not one attempt per message
        assert [r.current_streak for r in await rows(UserStreak)] == [6, 30]

        cog._next_load = 0
        await asyncio.gather(*(cog.on_message(says_hello(estate)) for _ in range(3)))
        row = (await rows(UserStreak))[0]
        assert (row.current_streak, row.max_streak, row.last_date_str) == (7, 9, today.isoformat())
        assert cog._streaks[(GUILD, 41)]["streak"] == 0  # broken long ago: not back on the leaderboard

        # Later the same day, after another restart: nothing changes and nothing is awarded again.
        again = streaks.StreaksCog(estate.bot())
        with patch.object(again, "_save", AsyncMock()) as save:
            await again.on_message(says_hello(estate))
            save.assert_not_awaited()
        assert again._streaks[(GUILD, 40)]["streak"] == 7
    with on(today + timedelta(days=2)):
        await again.on_message(says_hello(estate))
        row = (await rows(UserStreak))[0]
        assert (row.current_streak, row.max_streak) == (1, 9)


async def test_streak_day_is_indian():
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 5, 6, 18, 31, tzinfo=timezone.utc).astimezone(tz)

    with patch.object(streaks, "datetime", Clock):
        assert streaks.today_in_india().isoformat() == "2026-05-07"  # one minute past midnight in India


# ── Squads, birthdays, daily claim ────────────────────────────

async def test_squads_end():
    estate = Estate()
    cog = utility.UtilityCog(estate.bot())
    squad = lambda id, status, hours: SquadRequestData(
        guild_id=GUILD, channel_id=5, message_id=id, host_id=1, game_name="GTA", status=status, created_at=now() - timedelta(hours=hours))
    await add(squad(1, "OPEN", 25), squad(2, "OPEN", 23), squad(3, "FULL", 25), squad(4, "OPEN", 1), squad(5, "OPEN", 1))
    await cog.expire_squads.coro(cog)
    await cog.on_raw_message_delete(NS(message_id=4))
    await cog.on_raw_bulk_message_delete(NS(message_ids={5, 99}))
    assert [r.status for r in await rows(SquadRequestData)] == ["CANCELLED", "OPEN", "FULL", "CANCELLED", "CANCELLED"]
    assert cog.expire_squads.minutes == 15
    cog.expire_squads.cancel()


async def test_birthday_time():
    assert birthday.BirthdayCog.birthday_check._time == [time(8, tzinfo=timezone.utc)]


async def test_claim_without_xp():
    estate = Estate()
    cog = utility.UtilityCog(estate.bot())
    person = estate.member(50)
    await add(MemberXP(guild_id=2, user_id=50, total_xp=500))  # the same person in another server
    day = datetime(2026, 5, 7).date()

    async def claim(on_day):
        ctx = estate.ctx(person)
        with patch.object(utility, "today_in_india", return_value=on_day):
            await cog.claim_cmd.callback(cog, ctx)
        return ctx.respond.await_args

    async def xp():
        return {r.guild_id: r.total_xp for r in await rows(MemberXP)}

    # Saving fails: the member hears it, and may still claim today.
    with patch.object(utility, "get_session", broken_db()):
        assert "could not be saved" in (await claim(day)).args[0]
    assert await xp() == {2: 500}

    # Once a day, also with two presses at once or after a restart.
    answers = await asyncio.gather(claim(day), claim(day))
    assert sum("embed" in a.kwargs for a in answers) == 1
    cog = utility.UtilityCog(estate.bot())
    assert "already claimed" in (await claim(day)).args[0]
    assert await xp() == {2: 500, GUILD: 25}
    assert "embed" in (await claim(day + timedelta(days=1))).kwargs
    assert await xp() == {2: 500, GUILD: 50}


async def test_modstats_counts():
    estate = Estate()
    boss, person = moderator(estate), target(estate)
    mod = moderation.ModerationCog(estate.bot())
    await mod.ban.callback(mod, estate.ctx(boss), person, "bad", 0)
    await tempban(mod, estate, person)
    await tempban(mod, estate, person)
    await add(ticket(70), ticket(71))
    await tickets.close_ticket_record(70, boss.id)

    cog = automod.AutoModCog(estate.bot())
    ctx = estate.ctx(boss)
    await cog.modstats.callback(cog, ctx, None)
    shown = {f.name.split(" ", 1)[1]: f.value.strip("*`") for f in ctx.respond.await_args.kwargs["embed"].fields}
    assert (shown["Permanent Bans"], shown["TempBans Issued"], shown["Tickets Resolved"]) == ("1", "2", "1"), shown


async def main():
    await db.setup()
    if db.engine.dialect.name != "sqlite":
        raise SystemExit("Refusing to run: this is not the temporary SQLite database.")
    logging.getLogger("architect").setLevel(logging.CRITICAL)
    failed = 0
    with patch.object(moderation, "has_any", return_value=True), patch.object(moderation, "send_punishment_dm", AsyncMock(return_value=(True, "sent"))), \
            patch.object(moderation, "post_to_incident_log", AsyncMock()):
        for name, test in list(globals().items()):
            if not name.startswith("test_"):
                continue
            async with await db.get_session() as session:
                for table in Base.metadata.sorted_tables:
                    await session.execute(delete(table))
                await session.commit()
            try:
                await asyncio.wait_for(test(), 20)
                print("ok ", name)
            except Exception:
                failed += 1
                print("FAILED", name)
                traceback.print_exc()
            leftovers = asyncio.all_tasks() - {asyncio.current_task()}
            for task in leftovers:
                task.cancel()
            await asyncio.gather(*leftovers, return_exceptions=True)
    await db.close()
    _folder.cleanup()
    sys.exit(bool(failed))


if __name__ == "__main__":
    asyncio.run(main())
