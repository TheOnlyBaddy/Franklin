"""Run: python -m tests.test_fixes [name ...]   One test for every problem in AUDIT.md that was fixed (F01, F02, ...)."""
import asyncio
import logging
import os
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from tests.audit import estate as E  # sets a temporary DATABASE_URL first
from tests.audit.estate import GODFATHER, GUILD, LAWYER, MEMBER, OTHER, OWNER, SOLDIER
from tests.audit.scenarios import broken, count, did, new_id, person, rows, save, texts

import config
import discord
from database import db, models as M
from sqlalchemy import delete, select

VIEW, SEND = 1 << 10, 1 << 11


def replies(estate, since=0):
    """Everything Franklin answered to commands and buttons, as text."""
    out = []
    for method, path, p, _ in estate.discord.log[since:]:
        data = p.get("data") or p
        if "/callback" in path or "/webhooks/" in path or "WEBHOOK" in method:
            out.append((data.get("content") or "") + " ".join((e.get("title") or "") + " " + (e.get("description") or "") for e in data.get("embeds") or []))
    return out


async def raid_rule(**values):
    await save(M.ServerAntiRaidConfig(**({"guild_id": GUILD, "enabled": True, "join_threshold": 5, "time_window": 30, "raid_action": "LOCKDOWN",
                                          "min_account_age_days": 0, "age_action": "FLAG"} | values)))


def everyone(estate, channel_id):
    """The last @everyone setting that Franklin sent for a channel: (allow, deny), or None."""
    sent = [p for m, path, p, _ in estate.discord.log if m == "PUT" and path == f"/channels/{channel_id}/permissions/{GUILD}"]
    return (int(sent[-1]["allow"]), int(sent[-1]["deny"])) if sent else None


def set_everyone(estate, channel, allow=0, deny=0):
    channel._overwrites = [discord.abc._Overwrites({"id": GUILD, "type": 0, "allow": allow, "deny": deny})]


def in_voice(estate, *people):
    vc = estate.guild.get_channel(E.VOICE_CHANNEL)
    for who in people:
        estate.guild._voice_states[who] = discord.VoiceState(data={"self_mute": False, "self_deaf": False, "mute": False, "deaf": False, "suppress": False, "session_id": "x"}, channel=vc)


def at(*when):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(*when, tzinfo=tz)

        @classmethod
        def utcnow(cls):
            return datetime(*when)
    return Fixed


def stop_tasks():
    """The bot is gone: everything it still had running stops."""
    for task in asyncio.all_tasks() - {asyncio.current_task(), runner}:
        task.cancel()


async def until(check, seconds=6):
    end = time.time() + seconds
    while not check():
        assert time.time() < end, "it never happened"
        await E.REAL_SLEEP(0.05)


async def until_async(check, seconds=6):
    end = time.time() + seconds
    while not await check():
        assert time.time() < end, "it never happened"
        await E.REAL_SLEEP(0.05)


# ── Critical ──────────────────────────────────────────────────

async def test_f01_ban_commands_ban(estate):
    for command, options in (("ban", {}), ("tempban", {"duration": "1d"})):
        estate.discord.log.clear()
        errors, _ = await estate.command(command, OWNER, {"member": MEMBER, "reason": "x"} | options)
        assert not errors and did(estate, "/bans/"), (command, errors)


async def test_f01_strike_ten_bans(estate):
    from cogs.moderation import apply_escalation
    guild = estate.guild
    answer = await apply_escalation(guild.get_member(MEMBER), guild.get_member(OWNER), 10, "x", guild)
    assert did(estate, "/bans/") and "ban applied" in answer, answer


async def test_f01_young_account_is_banned(estate):
    await raid_rule(min_account_age_days=7, age_action="BAN")
    await estate.bot.get_cog("ServerToolsCog").on_member_join(person(estate, new_id(timedelta(days=1))))
    assert did(estate, "/bans/")


async def test_f01_staff_are_told_when_a_removal_fails(estate):
    await raid_rule(min_account_age_days=7, age_action="BAN")
    estate.discord.fail = lambda method, path: (403, 50013) if "/bans/" in path else None
    await estate.bot.get_cog("ServerToolsCog").on_member_join(person(estate, new_id(timedelta(days=1))))
    assert "failed" in texts(estate)[-1].lower(), texts(estate)[-1]


async def test_f02_every_raider_is_removed(estate):
    for action, where in (("KICK", "/members/"), ("BAN", "/bans/")):
        async with await db.get_session() as s:
            await s.execute(delete(M.ServerAntiRaidConfig))
            await s.commit()
        await raid_rule(raid_action=action)
        cog = type(estate.bot.get_cog("ServerToolsCog"))(estate.bot)
        estate.discord.log.clear()
        for _ in range(12):
            await cog.on_member_join(person(estate, new_id()))
        gone = [x for x in did(estate, where) if x.startswith(("DELETE", "PUT /guilds"))]
        assert len(gone) == 12, (action, len(gone))
        assert len([t for t in texts(estate) if "RAID" in t]) == 1


async def test_f02_someone_who_joins_after_the_raid_is_safe(estate):
    await raid_rule(raid_action="KICK")
    cog = estate.bot.get_cog("ServerToolsCog")
    for _ in range(6):
        await cog.on_member_join(person(estate, new_id()))
    cog._recent_joins[GUILD] = type(cog._recent_joins[GUILD])((when - timedelta(minutes=5), m) for when, m in cog._recent_joins[GUILD])
    estate.discord.log.clear()
    await cog.on_member_join(person(estate, new_id()))
    assert not did(estate, "/members/")


async def test_f03_another_server_does_not_switch_protection_off(estate):
    await raid_rule(raid_action="KICK")
    cog = estate.bot.get_cog("ServerToolsCog")
    for _ in range(12):
        member = SimpleNamespace(bot=False, id=new_id(), created_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
                                 guild=SimpleNamespace(id=1, name="Other", default_role=None, text_channels=[], get_channel=lambda _: None))
        await cog.on_member_join(member)
    for _ in range(5):
        await cog.on_member_join(person(estate, new_id()))
    assert [x for x in did(estate, "/members/") if x.startswith("DELETE")]


async def test_f72_locking_keeps_a_hidden_channel_hidden(estate):
    hidden, normal = estate.guild.text_channels[:2]
    set_everyone(estate, hidden, deny=VIEW)
    cog = estate.bot.get_cog("ServerToolsCog")
    await raid_rule()
    for how in ("lockdown", "lock", "raid"):
        estate.discord.log.clear()
        if how == "raid":
            for _ in range(5):
                await cog.on_member_join(person(estate, new_id()))
        else:
            errors, _ = await estate.command(how, OWNER, {"channel": hidden.id} if how == "lock" else {})
            assert not errors, errors
        assert everyone(estate, hidden.id) == (0, VIEW | SEND), (how, everyone(estate, hidden.id))
        await estate.command("unlockdown" if how != "lock" else "unlock", OWNER, {"channel": hidden.id} if how == "lock" else {})
        assert everyone(estate, hidden.id) == (0, VIEW), ("after", how, everyone(estate, hidden.id))


# ── High ──────────────────────────────────────────────────────

async def test_f04_cleaning_a_channel_ends_when_discord_refuses(estate):
    from utils.reboot_cleaner import safe_purge_channel
    channel = estate.guild.text_channels[0]
    for status, code in ((403, 50013), (500, 0)):
        for age in (0, 20):
            estate.discord.history.clear()
            for _ in range(3):
                m = estate.discord.message(channel.id, {"content": "x"}, MEMBER)
                m["id"] = str(new_id(timedelta(days=age)))
                m["timestamp"] = E.stamp(timedelta(days=age))
                estate.discord.messages[m["id"]] = m
            estate.discord.log.clear()
            estate.discord.fail = lambda method, path: (status, code) if method == "DELETE" or path.endswith("bulk-delete") else None
            await asyncio.wait_for(safe_purge_channel(channel), 5)
            assert len(estate.discord.log) < 40, (status, age, len(estate.discord.log))


async def test_f05_elevate_with_two_godfathers(estate):
    second = next(m for m in E.MEMBERS if m["user"]["id"] == str(SOLDIER))
    second["roles"], before = next(m for m in E.MEMBERS if m["user"]["id"] == str(GODFATHER))["roles"], second["roles"]
    try:
        estate.start()
        errors, _ = await estate.command("elevate", GODFATHER, {"target": MEMBER, "member": MEMBER, "reason": "x"})
        assert not errors, errors
    finally:
        second["roles"] = before


async def test_f06_suggest_is_posted_and_saved(estate):
    errors, _ = await estate.command("suggest", MEMBER, {"suggestion": "more music"})
    assert not errors, errors
    assert any("more music" in t for t in texts(estate)) and await count(M.ServerSuggestion) == 1


async def test_f07_welcome_card_buttons_answer(estate):
    from cogs.welcome import WelcomeEntranceView
    view = WelcomeEntranceView()
    estate.bot.add_view(WelcomeEntranceView())
    card = estate.discord.message(E.COMMANDS_CHANNEL, {"content": "Welcome", "embeds": [{"title": "Welcome"}], "components": view.to_components()})
    for item in view.children:
        if getattr(item, "custom_id", None):
            errors, seen = await estate.press(card, item.custom_id, MEMBER)
            assert not errors and seen == "answered", (item.custom_id, seen, errors)


async def test_f08_voice_xp_goes_on_after_a_database_error(estate):
    stop_tasks()
    await estate.settle()
    in_voice(estate, MEMBER, SOLDIER)
    cog, real, calls = estate.bot.get_cog("XPEventsCog"), db.SessionLocal, []

    def once(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database is down")
        return real(*a, **k)
    db.SessionLocal = once
    try:
        await cog.voice_xp_loop.coro(cog)
    finally:
        db.SessionLocal = real
    assert await count(M.MemberXP) == 1, "the second member must still get XP"


async def test_f09_one_failed_birthday_does_not_stop_the_others(estate):
    today = datetime.now(timezone.utc)
    await save(*(M.Birthday(user_id=u, guild_id=GUILD, birth_month=today.month, birth_day=today.day, birth_year=2000) for u in (MEMBER, SOLDIER)))
    fails = iter([(500, 0)])
    estate.discord.fail = lambda m, p: next(fails, None) if m == "POST" else None
    cog = estate.bot.get_cog("BirthdayCog")
    await cog.birthday_check.coro(cog)
    posts = [t for t in texts(estate) if "Birthday" in t]
    assert len(posts) == 2, posts


async def test_f09_birthdays_survive_a_database_error(estate):
    cog = estate.bot.get_cog("BirthdayCog")
    with patch.object(db, "SessionLocal", broken):
        await cog.birthday_check.coro(cog)


async def test_f10_a_reminder_arrives_after_a_restart(estate):
    await estate.command("reminder", MEMBER, {"duration": "1h", "message": "feed the dog"})
    async with await db.get_session() as s:
        (await s.scalar(select(M.UserReminder))).remind_at = datetime.utcnow() - timedelta(minutes=5)
        await s.commit()
    stop_tasks()
    estate.discord.log.clear()
    estate.start()
    await until(lambda: any("feed the dog" in t for t in texts(estate)))
    await until_async(lambda: count(M.UserReminder, M.UserReminder.status == "SENT"))
    await E.REAL_SLEEP(0.3)
    assert len([t for t in texts(estate) if "feed the dog" in t]) == 1


async def test_f10_an_announcement_arrives_after_a_restart(estate):
    await estate.command("schedule create", OWNER, {"title": "Party", "message": "tonight", "delay": "1h"})
    async with await db.get_session() as s:
        (await s.scalar(select(M.ScheduledAnnouncement))).fire_at = datetime.utcnow() - timedelta(minutes=5)
        await s.commit()
    stop_tasks()
    estate.discord.log.clear()
    estate.start()
    await until(lambda: any("Party" in t for t in texts(estate)))
    await E.REAL_SLEEP(0.3)
    assert len([t for t in texts(estate) if "Party" in t]) == 1


async def test_f10_timed_messages_try_again_only_when_it_can_help(estate):
    stop_tasks()
    late = datetime.utcnow() - timedelta(minutes=1)
    for status, left in ((500, "PENDING"), (403, "SENT")):
        async with await db.get_session() as s:
            await s.execute(delete(M.UserReminder))
            await s.execute(delete(M.ScheduledAnnouncement))
            await s.commit()
        await save(M.UserReminder(guild_id=GUILD, user_id=MEMBER, message="a", remind_at=late),
                   M.ScheduledAnnouncement(guild_id=GUILD, channel_id=estate.guild.text_channels[0].id, title="a", message="a", author_name="a", fire_at=late))
        estate.discord.fail = lambda method, path: (status, 0) if method == "POST" and path.endswith("/messages") else None
        for cog, loop in (("UtilityCog", "send_reminders"), ("AnnouncementsCog", "post_due")):
            cog = estate.bot.get_cog(cog)
            await getattr(cog, loop).coro(cog)
        await estate.settle()
        found = [x.status for x in await rows(select(M.UserReminder)) + await rows(select(M.ScheduledAnnouncement))]
        assert found == [left, left], (status, found)


async def test_f10_very_old_ones_are_dropped(estate):
    stop_tasks()
    old = datetime.utcnow() - timedelta(days=40)
    await save(M.UserReminder(guild_id=GUILD, user_id=MEMBER, message="ancient", remind_at=old),
               M.ScheduledAnnouncement(guild_id=GUILD, channel_id=estate.guild.text_channels[0].id, title="ancient", message="a", author_name="a", fire_at=old))
    for cog, loop in (("UtilityCog", "send_reminders"), ("AnnouncementsCog", "post_due")):
        cog = estate.bot.get_cog(cog)
        await getattr(cog, loop).coro(cog)
    assert not [t for t in texts(estate) if "ancient" in t]


async def test_f10_scheduled_list_after_a_restart(estate):
    await estate.command("schedule create", OWNER, {"title": "Party", "message": "tonight", "delay": "1h"})
    stop_tasks()
    estate.start()
    estate.discord.log.clear()
    await estate.command("schedule list", OWNER)
    assert "Party" in str(estate.discord.log), estate.discord.log


async def test_f11_f12_daily_timers_run_at_their_hour(estate):
    from datetime import time as clock
    for cog, loop, hour in (("LevelingCog", "weekly_leaderboard", 12), ("XPEventsCog", "decay_loop", 3)):
        times = getattr(estate.bot.get_cog(cog), loop).time
        assert times and list(times) == [clock(hour, tzinfo=timezone.utc)], (loop, times)


async def test_f11_leaderboard_is_posted_on_sunday_only(estate):
    import cogs.leveling as module
    await save(M.MemberXP(guild_id=GUILD, user_id=MEMBER, total_xp=5000, current_level=9, messages_sent=9, last_xp_at=datetime(2026, 1, 1), joined_at=datetime(2026, 1, 1)))
    cog = estate.bot.get_cog("LevelingCog")
    for day, posts in ((1, 1), (2, 0)):  # 1 November 2026 is a Sunday
        estate.discord.log.clear()
        with patch.object(module, "datetime", at(2026, 11, day, 12, 0)):
            await cog.weekly_leaderboard.coro(cog)
        found = [t for t in texts(estate) if "Weekly Leaderboard" in t]
        assert len(found) == posts, (day, found)


async def test_f11_f12_daily_timers_survive_a_database_error(estate):
    for name, loop in (("LevelingCog", "weekly_leaderboard"), ("XPEventsCog", "decay_loop")):
        cog = estate.bot.get_cog(name)
        with patch.object(db, "SessionLocal", broken), patch.object(sys.modules[type(cog).__module__], "datetime", at(2026, 11, 1, 12 if name == "LevelingCog" else 3, 0)):
            await getattr(cog, loop).coro(cog)


NORMAL = ("I am number 1\ufe0f\u20e3", "my family \U0001f468\u200d\U0001f469\u200d\U0001f467", "love it \u2764\ufe0f\u200d\U0001f525", "\u0915\u094d\u200d\u092f\u093e \u0939\u093e\u0932",
          "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "\U0001f3f3\ufe0f\u200d\U0001f308", "caf\u0065\u0301 na\u0069\u0308ve", "Ti\u0065\u0302\u0301ng Vi\u0065\u0323\u0302t",
          "- milk\n- eggs", "-5 degrees today", "- [ ] a task", "hello", "\u200fשלום", "עִבְרִית")


async def test_f13_f14_normal_messages_stay(estate):
    import cogs.moderation as moderation
    for text in NORMAL:
        estate.discord.log.clear()
        moderation._spam_tracker.clear()
        await estate.say(MEMBER, text)
        assert not [x for x in did(estate, "/messages/") if x.startswith("DELETE")], ascii(text)


async def test_f13_real_zalgo_and_hidden_text_are_removed(estate):
    import cogs.moderation as moderation
    for text in ("h\u0337\u0322\u031b\u0353e\u0338\u031b\u0354l\u0336\u0347\u0308l\u0334\u0330\u030eo", "fr\u200bee ni\u200btro", "a\u202eb"):
        estate.discord.log.clear()
        moderation._spam_tracker.clear()
        await estate.say(MEMBER, text)
        assert [x for x in did(estate, "/messages/") if x.startswith("DELETE")], ascii(text)


async def test_f14_other_bots_commands_are_still_guarded(estate):
    import cogs.moderation as moderation
    for text in ("-pokemon", "-catch pikachu", "p!catch", "owo hunt"):
        estate.discord.log.clear()
        moderation._spam_tracker.clear()
        await estate.say(MEMBER, text)
        assert [x for x in did(estate, "/messages/") if x.startswith("DELETE")], text


async def test_f15_unlockdown_keeps_read_only_channels_read_only(estate):
    rules, chat = estate.guild.text_channels[:2]
    set_everyone(estate, rules, deny=SEND)
    set_everyone(estate, chat, allow=SEND)
    await estate.command("lockdown", OWNER)
    assert everyone(estate, chat.id) == (0, SEND)
    stop_tasks()
    estate.start()  # the locks must also survive a restart
    import utils.locks
    utils.locks._locked.clear()
    set_everyone(estate, estate.guild.get_channel(rules.id), deny=SEND)
    set_everyone(estate, estate.guild.get_channel(chat.id), deny=SEND)
    estate.discord.log.clear()
    await estate.command("unlockdown", OWNER)
    assert everyone(estate, rules.id) is None and everyone(estate, chat.id) == (SEND, 0), (everyone(estate, rules.id), everyone(estate, chat.id))


async def test_f16_nobody_punishes_a_higher_rank(estate):
    for who, command, options in ((SOLDIER, "warn", {"reason": "x"}), (SOLDIER, "setnick", {"nickname": "x"}), (LAWYER, "tempban", {"duration": "1h", "reason": "x"}),
                                  (LAWYER, "warn", {"reason": "x"})):
        estate.discord.log.clear()
        await estate.command(command, who, {"member": GODFATHER} | options)
        assert not did(estate, f"/members/{GODFATHER}", "/bans/", "/users/@me") and await count(M.Warning) == 0, (command, did(estate))


async def test_f16_tempban_not_on_yourself(estate):
    await estate.command("tempban", LAWYER, {"member": LAWYER, "duration": "1h", "reason": "x"})
    assert not did(estate, "/bans/", "/users/@me"), did(estate)


async def test_f16_lower_ranks_can_still_be_punished(estate):
    await estate.command("warn", SOLDIER, {"member": MEMBER, "reason": "x"})
    assert await count(M.Warning) == 1
    for who, command, options, where in ((SOLDIER, "setnick", {"nickname": "x"}, f"/members/{MEMBER}"), (LAWYER, "tempban", {"duration": "1h", "reason": "x"}, "/bans/"),
                                         (OWNER, "setnick", {"nickname": "x"}, f"/members/{MEMBER}")):
        estate.discord.log.clear()
        errors, _ = await estate.command(command, who, {"member": MEMBER} | options)
        assert not errors and [x for x in estate.discord.log if where in x[1] and x[0] != "GET"], (command, errors)
    estate.discord.log.clear()
    await estate.command("setnick", SOLDIER, {"member": SOLDIER, "nickname": "me"})
    assert [x for x in estate.discord.log if f"/members/{SOLDIER}" in x[1] and x[0] == "PATCH"], "staff may rename themselves"


async def test_f17_news_is_posted_after_a_failure(estate):
    cog = estate.bot.get_cog("NewsCog")
    raw, public = [int(c["id"]) for c in E.CHANNELS if c["type"] == 0][:2]
    with patch.object(config.Channels, "FREE_LOOT_RAW", raw), patch.object(config.Channels, "FREE_LOOT_PUBLIC", public):
        data = estate.discord.message(raw, {"content": "Free game this week"}, OTHER)
        message = discord.Message(state=estate.bot._connection, channel=estate.guild.get_channel(raw), data=data)
        estate.discord.fail = lambda method, path: (500, 0) if method == "POST" and str(public) in path else None
        assert not await cog._process_mirror_message(message)
        estate.discord.fail = None
        assert await cog._process_mirror_message(message), "it must be tried again"
        assert not await cog._process_mirror_message(message), "but not posted twice"


async def test_f18_a_video_is_posted_after_a_failure(estate):
    import cogs.youtube as y
    cog, place = estate.bot.get_cog("YouTubeCog"), estate.guild.text_channels[0].id

    async def videos(*a):
        return [{"yt_videoid": "abcdefghijk", "title": "New", "link": "https://www.youtube.com/watch?v=abcdefghijk", "media_group": {}}]

    async def kind(*a):
        return "video"
    with patch.object(cog, "_fetch_latest_videos", videos), patch.object(y, "detect_video_type", kind):
        estate.discord.fail = lambda method, path: (500, 0) if method == "POST" else None
        assert not await cog._check_and_post(None, "UCx", "Manket", place)
        estate.discord.fail = None
        assert await cog._check_and_post(None, "UCx", "Manket", place), "it must be tried again"
        assert not await cog._check_and_post(None, "UCx", "Manket", place), "but not posted twice"


async def test_f19_two_hosts_never_lead_together(estate):
    import contextvars
    from database import failover
    host = contextvars.ContextVar("host")

    def on(name):
        def start():
            host.set(name)
            return asyncio.create_task(failover.wait_for_leadership())
        return contextvars.copy_context().run(start)
    with patch.object(failover, "get_instance_info", lambda: (host.get(), failover.HOST_PRIORITIES[host.get()])), patch.object(asyncio, "sleep", E.REAL_SLEEP):
        for old in (None, 60):
            for _ in range(8):
                async with await db.get_session() as s:
                    await s.execute(delete(M.BotLeaderLock))
                    if old:
                        s.add(M.BotLeaderLock(id=1, leader_name="homedroid", priority=1, last_heartbeat=datetime.utcnow() - timedelta(seconds=old)))
                    await s.commit()
                tasks = [on("homedroid"), on("local")]
                await asyncio.wait(tasks, timeout=0.6)
                leaders = [t.done() for t in tasks]
                [t.cancel() for t in tasks]
                await asyncio.gather(*tasks, return_exceptions=True)
                assert sum(leaders) == 1, (old, leaders)


# ── Medium ────────────────────────────────────────────────────

def said(estate):
    """Everything Franklin sent anywhere, as one text."""
    return str([p for m, _, p, _ in estate.discord.log if m != "GET"])


async def test_f20_escalation_can_be_switched_off(estate):
    from cogs.moderation import apply_escalation
    guild = estate.guild
    await save(M.AutoModConfig(guild_id=GUILD, warn_escalation_enabled=False))
    for strike in (3, 5, 7, 10):
        await apply_escalation(guild.get_member(MEMBER), guild.get_member(OWNER), strike, "x", guild)
    assert not did(estate, "/members/", "/bans/"), did(estate)


async def test_f21_the_lawyer_can_shadowmute(estate):
    errors, _ = await estate.command("shadowmute", LAWYER, {"member": MEMBER, "reason": "x"})
    assert not errors and "ISOLATION ACTIVATED" in said(estate), (errors, said(estate)[:300])
    estate.discord.log.clear()
    await estate.command("shadowmute", LAWYER, {"member": GODFATHER, "reason": "x"})
    assert "ISOLATION ACTIVATED" not in said(estate), "not on a higher rank"


async def test_f73_shadowmute_really_times_the_member_out(estate):
    await estate.command("shadowmute", OWNER, {"member": MEMBER, "reason": "x"})
    sent = [p for m, path, p, _ in estate.discord.log if m == "PATCH" and path.endswith(f"/members/{MEMBER}")]
    assert sent and sent[0].get("communication_disabled_until"), sent


async def test_f57_unshadowmute_checks_the_role(estate):
    await estate.command("unshadowmute", MEMBER, {"member": OTHER})
    assert not did(estate, "/members/"), did(estate)


async def test_f22_one_burst_of_spam_is_one_warning(estate):
    import cogs.moderation as moderation
    moderation._spam_tracker.clear()
    for i in range(6):
        await estate.say(MEMBER, f"message {i}")
    assert await count(M.Warning) == 1, await count(M.Warning)


async def test_f23_voice_xp_gives_the_level(estate):
    stop_tasks()
    await estate.settle()
    in_voice(estate, MEMBER)
    await save(M.MemberXP(guild_id=GUILD, user_id=MEMBER, total_xp=5000, current_level=0, messages_sent=0, last_xp_at=datetime.utcnow(), joined_at=datetime.utcnow()))
    cog = estate.bot.get_cog("XPEventsCog")
    await cog.voice_xp_loop.coro(cog)
    record = (await rows(select(M.MemberXP)))[0]
    assert record.current_level > 0 and [x for x in did(estate, "/roles/") if x.startswith("PUT")], (record.current_level, did(estate))


async def test_f24_trivia_frees_the_channel(estate):
    import cogs.trivia as t

    class Nothing:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def json(self):
            return {"response_code": 5, "results": []}

        def get(self, *a, **k):
            return self
    with patch.object(t.aiohttp, "ClientSession", Nothing):
        errors, _ = await estate.command("trivia play", MEMBER)
    assert not errors and not estate.bot.get_cog("TriviaCog")._active_channels, errors


async def test_f25_the_member_who_asked_can_mark_it_solved(estate):
    from cogs.setups import SetupAdviceSolvedView
    estate.bot.add_view(SetupAdviceSolvedView())
    d = estate.discord
    parent = estate.guild.text_channels[0]
    data = E.thread("🔴 [HELP] member: which chair", parent.id, 11)
    thread = discord.Thread(guild=estate.guild, state=estate.bot._connection, data=data)
    estate.guild._add_thread(thread)
    card = d.message(data["id"], {"content": "", "embeds": [{"title": "Help", "description": f"**Member:** <@{MEMBER}>\n**Question:** hi <@{OTHER}>"}], "components": SetupAdviceSolvedView().to_components()})
    E.CHANNELS.append(data)
    try:
        for who, solved in ((OTHER, False), (MEMBER, True)):
            d.log.clear()
            await estate.press(card, "setup_advice_solve_btn", who)
            assert ("Question Solved" in said(estate)) is solved, (who, said(estate)[:300])
    finally:
        E.CHANNELS.remove(data)


async def test_f26_a_long_wishlist_is_shown(estate):
    await save(*(M.GearWishlist(user_id=MEMBER, guild_id=GUILD, item_name=f"{i} " + "n" * 200, product_url="https://example.com/" + "u" * 200, added_at=datetime.utcnow()) for i in range(20)))
    from cogs.setups import render_wishlist_embed
    embed = render_wishlist_embed(estate.guild.get_member(MEMBER), await rows(select(M.GearWishlist)))
    assert len(embed.description) <= 4096 and "more item" in embed.description, len(embed.description)


async def test_f27_gear_is_posted_once_and_not_after_cancel(estate):
    from cogs.setups import GearPreviewView
    gear = {"product_name": "Chair", "category": "x", "store": "x", "url": "https://example.com"}
    for buttons, posts in ((("Publish to Store", "Publish to Store"), 1), (("Cancel", "Publish to Store"), 0)):
        view = GearPreviewView(estate.bot.get_cog("SetupsCog"), dict(gear))
        ids = {c.label: c.custom_id for c in view.children}
        card = estate.discord.message(E.COMMANDS_CHANNEL, {"content": "x", "components": view.to_components()})
        estate.bot._connection.store_view(view, int(card["id"]))
        async with await db.get_session() as s:
            await s.execute(delete(M.GearProduct))
            await s.commit()
        for label in buttons:
            await estate.press(card, ids[label], MEMBER)
        assert await count(M.GearProduct) == posts, (buttons, await count(M.GearProduct))


async def test_f28_a_very_long_song_is_answered(estate):
    from cogs import music
    from radio import manager
    from unittest.mock import AsyncMock, MagicMock
    for module, name in ((music, "FranklinRecordsPlayer"), (manager, None)):
        cls = getattr(module, name, None) if name else next(c for c in vars(module).values() if isinstance(c, type) and hasattr(c, "handle_play"))
        cls = cls or next(c for c in vars(module).values() if isinstance(c, type) and hasattr(c, "handle_play"))
        ctx, me = MagicMock(), MagicMock(colour=1)
        ctx.respond, ctx.interaction.edit_original_response = AsyncMock(), AsyncMock()
        me.ensure_voice = me._cancel_idle_disconnect = me._start_idle_disconnect = AsyncMock()
        with patch.object(module, "extract_songs", AsyncMock(return_value=([], None))):
            await cls.handle_play(me, ctx, "s" * 5700)
        assert len(ctx.respond.await_args.kwargs["embed"].description) <= 4096, module


async def test_f29_dates_are_the_same_in_every_time_zone(estate):
    from cogs.setups import render_wishlist_embed
    when = datetime(2026, 1, 2, 3, 4)
    right = str(int(when.replace(tzinfo=timezone.utc).timestamp()))
    item = M.GearWishlist(user_id=MEMBER, guild_id=GUILD, item_name="x", added_at=when)
    assert right in render_wishlist_embed(estate.guild.get_member(MEMBER), [item]).description
    for made in (M.Warning(guild_id=GUILD, user_id=MEMBER, moderator_id=OWNER, reason="x", created_at=when),
                 M.ModerationAction(guild_id=GUILD, user_id=MEMBER, moderator_id=OWNER, action="kick", reason="x", created_at=when, active=True)):
        await save(made)
    import cogs.cases as cases
    command = next(c for c in estate.bot.pending_application_commands + estate.bot.application_commands if getattr(c, "callback", None) and c.callback.__module__ == cases.__name__ and "member" in str([o.name for o in c.options]))
    errors, _ = await estate.command(command.qualified_name, OWNER, {"member": MEMBER, "user": MEMBER})
    assert not errors and said(estate).count(f"<t:{right}:d>") == 2, (command.name, errors, said(estate)[:600])


async def test_f29_no_time_zone_guess_is_left(estate):
    import pathlib
    import re
    bad = [f"{f.name}:{n}" for f in pathlib.Path("bot").rglob("*.py") for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
           if re.search(r"utcnow\(\)\.timestamp\(\)", line)]
    assert not bad, bad


async def test_f30_guide_post_answers(estate):
    errors, _ = await estate.command("guide-post", OWNER)
    assert not errors, errors


async def test_f31_odd_times_are_refused(estate):
    for command, name, options in (("timeout", "duration", {"member": MEMBER, "reason": "x"}), ("tempban", "duration", {"member": MEMBER, "reason": "x"}),
                                   ("reminder", "duration", {"message": "x"}), ("schedule create", "delay", {"title": "x", "message": "x"})):
        for value in ("-5m", "-1h", "0m", "0h", "99999999999d", "400d", "h", "5", "abc", "1.5h", "\u0663h"):
            estate.discord.log.clear()
            errors, _ = await estate.command(command, OWNER, options | {name: value})
            assert not errors, (command, value, errors)
            assert "❌" in said(estate), (command, value, said(estate)[:200])
            assert not did(estate, f"/members/{MEMBER}", "/bans/", "/users/@me"), (command, value, did(estate))
    assert not await count(M.UserReminder) and not await count(M.ScheduledAnnouncement)


async def test_f31_normal_times_still_work(estate):
    for command, options, where in (("timeout", {"member": MEMBER, "reason": "x", "duration": "28d"}, "/members/"), ("tempban", {"member": MEMBER, "reason": "x", "duration": "7D"}, "/bans/")):
        estate.discord.log.clear()
        errors, _ = await estate.command(command, OWNER, options)
        assert not errors and did(estate, where), (command, errors)
    await estate.command("reminder", MEMBER, {"duration": "7d", "message": "x"})
    await estate.command("schedule create", OWNER, {"delay": "30m", "title": "x", "message": "x"})
    assert await count(M.UserReminder) == 1 and await count(M.ScheduledAnnouncement) == 1


async def test_f73_automod_timeouts_work(estate):
    import cogs.moderation as moderation
    await save(M.AutoModConfig(guild_id=GUILD, mention_limit=2))
    cog = estate.bot.get_cog("AutoModCog")

    def timed_out():
        return [p for m, path, p, _ in estate.discord.log if m == "PATCH" and p.get("communication_disabled_until")]
    m = estate.discord.message(E.COMMANDS_CHANNEL, {"content": f"<@{OTHER}> <@{SOLDIER}>"}, MEMBER)
    m["mentions"] = [E.user(OTHER), E.user(SOLDIER)]
    message = discord.Message(state=estate.bot._connection, channel=estate.guild.get_channel(E.COMMANDS_CHANNEL), data=m)
    message.author = estate.guild.get_member(MEMBER)
    await cog.on_message(message)
    assert timed_out(), "mention spam"
    estate.discord.log.clear()
    for _ in range(12):
        moderation._spam_tracker.clear()
        m = estate.discord.message(E.COMMANDS_CHANNEL, {"content": "buy my stuff now"}, MEMBER)
        message = discord.Message(state=estate.bot._connection, channel=message.channel, data=m)
        message.author = estate.guild.get_member(MEMBER)
        await cog.on_message(message)
    assert timed_out(), "repeated text"


async def test_f32_the_longest_text_is_accepted(estate):
    from tests.audit.commands import plan
    names = ("8ball", "afk", "dm", "embed", "festival_preview", "heist", "kick", "lock", "lockdown", "poll", "qna", "report", "setnick", "shadowmute", "spotlight add",
             "spotlight remove", "stage", "unlock", "untimeout", "warn", "wordfilter add", "wordfilter remove", "note add", "celebrate_festival", "suggest", "ban", "timeout")
    everything = estate.bot.application_commands + estate.bot.pending_application_commands
    bad = []
    for name in names:
        head, _, sub = name.partition(" ")
        top = next(c for c in everything if c.name == head)
        command = next(c for c in top.subcommands if c.name == sub) if sub else top
        estate.discord.refused.clear()
        errors, seen = await estate.command(name, GODFATHER, plan(command, "long") | ({"duration": "1h"} if name == "timeout" else {}))
        if errors or estate.discord.refused or seen == "refused by Discord":
            bad.append((name, errors, estate.discord.refused[:1]))
    assert not bad, bad


async def test_f32_every_text_option_has_a_limit(estate):
    everything = estate.bot.application_commands + estate.bot.pending_application_commands
    commands = [c for top in everything for c in (top.subcommands if isinstance(top, discord.SlashCommandGroup) else [top])]
    texts = [(c, o) for c in commands if isinstance(c, discord.SlashCommand) for o in c.options if o.input_type.value == 3]
    bad = [f"{c.qualified_name}: {o.name}" for c, o in texts if not (o.max_length or o.choices or o.autocomplete)]
    assert len(texts) > 40 and not bad, (len(texts), bad)


async def test_f32_embed_needs_a_real_picture_address(estate):
    for url in ("my picture", "ftp://x.y/z.png", "https://"):
        estate.discord.log.clear(), estate.discord.refused.clear()
        errors, _ = await estate.command("embed", OWNER, {"title": "x", "description": "y", "image_url": url})
        assert not errors and not estate.discord.refused and "❌" in said(estate), (url, errors, said(estate)[:200])


async def test_f33_spotlight_names_have_a_limit(estate):
    import cogs.youtube as y
    before = list(y.CREATORS)
    try:
        await estate.command("spotlight add", OWNER, {"youtube_channel_id": "UCx", "creator_name": "n" * 300, "discord_channel": estate.guild.text_channels[0].id})
        estate.discord.log.clear()
        errors, _ = await estate.command("spotlight list", OWNER)
        assert not errors, errors
    finally:
        y.CREATORS[:] = before


async def test_f34_huge_xp_is_refused(estate):
    from cogs.xp_events import set_xp_multiplier
    try:
        for command, options in (("xp give", {"member": MEMBER, "amount": 2**60}), ("xp globalmultiplier", {"multiplier": 1e300, "duration_minutes": 5}),
                                 ("xp globalmultiplier", {"multiplier": 2.0, "duration_minutes": 2**60}), ("xp globalmultiplier", {"multiplier": 2.0, "duration_minutes": -5})):
            estate.discord.log.clear()
            errors, seen = await estate.command(command, OWNER, options)
            assert not errors and ("❌" in said(estate) or seen == "refused by Discord"), (command, options, errors, said(estate)[:200])
    finally:
        set_xp_multiplier(1.0, datetime.now(timezone.utc))


def star(estate, message, kind="REACTION_ADD"):
    return discord.RawReactionActionEvent({"user_id": str(OTHER), "channel_id": message["channel_id"], "message_id": message["id"], "guild_id": str(GUILD), "type": 0,
                                           "message_author_id": str(MEMBER), "burst": False}, discord.PartialEmoji(name="⭐"), kind)


async def test_f35_starboard_remembers_after_a_restart(estate):
    m = estate.discord.message(E.COMMANDS_CHANNEL, {"content": "best message"}, MEMBER)
    m["reactions"] = [{"emoji": {"id": None, "name": "⭐"}, "count": 5, "me": False, "count_details": {"burst": 0, "normal": 5}, "burst_colors": [], "me_burst": False}]
    cog = estate.bot.get_cog("StarboardCog")

    def posts():
        return len([t for t in texts(estate) if "best message" in t])
    await asyncio.gather(cog.on_raw_reaction_add(star(estate, m)), cog.on_raw_reaction_add(star(estate, m)))
    assert posts() == 1, posts()
    estate.start()
    cog = estate.bot.get_cog("StarboardCog")
    await cog.on_raw_reaction_add(star(estate, m))
    assert posts() == 1 and await count(M.StarboardEntry) == 1, posts()
    m["reactions"][0]["count"] = 0
    estate.start()
    await estate.bot.get_cog("StarboardCog").on_raw_reaction_remove(star(estate, m, "REACTION_REMOVE"))
    assert await count(M.StarboardEntry) == 0 and [x for x in did(estate, "/messages/") if x.startswith("DELETE")]


async def test_f36_a_double_press_opens_one_ticket(estate):
    await asyncio.gather(estate.command("ticket", MEMBER, {}), estate.command("ticket", MEMBER, {}))
    assert await count(M.TicketRecord) == 1, await count(M.TicketRecord)


async def ticket(estate, lines=0):
    data = E.thread("ticket-member", E.COMMANDS_CHANNEL, 12)
    estate.guild._add_thread(discord.Thread(guild=estate.guild, state=estate.bot._connection, data=data))
    await save(M.TicketRecord(guild_id=GUILD, channel_id=E.COMMANDS_CHANNEL, thread_id=int(data["id"]), user_id=MEMBER, status="OPEN"))
    for i in range(lines):
        estate.discord.message(data["id"], {"content": f"line {i}"}, MEMBER)
    from cogs.tickets import TicketControlView
    estate.bot.add_view(TicketControlView())
    E.CHANNELS.append(data)
    return data, estate.discord.message(data["id"], {"content": "x"})


async def test_f37_a_ticket_closes_without_the_transcript(estate):
    data, panel = await ticket(estate)
    logs = config.Channels.CONCIERGE_LOGS
    try:
        estate.discord.fail = lambda m, p: (403, 50013) if m == "POST" and f"/channels/{logs}/" in p else None
        errors, _ = await estate.press(panel, "close_ticket", SOLDIER)
        assert not errors and await count(M.TicketRecord, M.TicketRecord.status == "CLOSED") == 1, errors
        assert "transcript" in said(estate).lower(), "staff must be told"
    finally:
        E.CHANNELS.remove(data)


async def test_f38_the_owner_runs_tickets(estate):
    data, panel = await ticket(estate)
    try:
        for button, who, allowed in (("claim_ticket", MEMBER, False), ("claim_ticket", OWNER, True), ("close_ticket", MEMBER, False), ("close_ticket", OWNER, True)):
            estate.discord.log.clear()
            await estate.press(panel, button, who)
            assert ("Only staff" in said(estate)) is not allowed, (button, who)
        assert await count(M.TicketRecord, M.TicketRecord.status == "CLOSED") == 1
    finally:
        E.CHANNELS.remove(data)


async def test_f70_the_transcript_is_complete(estate):
    data, panel = await ticket(estate, 230)
    seen = []
    real = discord.File.__init__

    def file(self, fp, filename=None, **k):
        seen.append(fp.getvalue() if hasattr(fp, "getvalue") else "")
        real(self, fp, filename=filename, **k)
    try:
        with patch.object(discord.File, "__init__", file):
            await estate.press(panel, "close_ticket", SOLDIER)
        assert "line 0" in str(seen) and "line 229" in str(seen), len(str(seen))
    finally:
        E.CHANNELS.remove(data)


async def concluded(estate, winner, prize="car"):
    from cogs.giveaway import ConcludedGiveawayView
    view = ConcludedGiveawayView(estate.bot.get_cog("GiveawayCog"), prize, 1)
    m = estate.discord.message(E.COMMANDS_CHANNEL, {"content": "x", "components": view.to_components()})
    await save(M.GiveawayData(guild_id=GUILD, channel_id=E.COMMANDS_CHANNEL, message_id=int(m["id"]), host_id=OWNER, prize=prize, winner_count=1, ends_at=datetime.utcnow(),
                              status="CONCLUDED", winner_ids_json=f"[{winner}]", entrant_ids_json=f"[{MEMBER}, {OTHER}]"))
    return m


async def test_f39_f40_reroll_works_after_a_restart_and_picks_someone_else(estate):
    m = await concluded(estate, MEMBER)
    estate.start()
    await estate.ready()
    winner = MEMBER
    for _ in range(8):
        estate.discord.log.clear()
        errors, seen = await estate.press(m, "gw_reroll_btn", GODFATHER)
        assert not errors and "Reroll Winner" in said(estate) and "**car**" in said(estate), (errors, seen, said(estate)[:300])
        now = (await rows(select(M.GiveawayData.winner_ids_json)))[0]
        assert now != f"[{winner}]", "the same person won again"
        winner = int(now.strip("[]"))


async def test_f39_reroll_without_other_entrants_says_so(estate):
    m = await concluded(estate, MEMBER)
    async with await db.get_session() as s:
        (await s.scalar(select(M.GiveawayData))).entrant_ids_json = f"[{MEMBER}]"
        await s.commit()
    await estate.ready()
    estate.discord.log.clear()
    await estate.press(m, "gw_reroll_btn", GODFATHER)
    assert "❌" in said(estate) and "Congratulations" not in said(estate), said(estate)[:300]


async def test_f40_f58_operations_center_after_a_restart_for_staff_only(estate):
    from cogs.stats import OperationsCenterView
    card = estate.discord.message(E.COMMANDS_CHANNEL, {"content": "x", "components": OperationsCenterView(estate.bot).to_components()})
    estate.start()
    await estate.ready()
    for who, allowed in ((GODFATHER, True), (MEMBER, False)):
        estate.discord.log.clear()
        errors, seen = await estate.press(card, "ops_refresh_btn", who)
        assert not errors and seen, (who, errors, seen)
        assert ("❌" in said(estate)) is not allowed, (who, said(estate)[:300])


async def test_f41_29_february_is_celebrated_every_year(estate):
    import cogs.birthday as b
    stop_tasks()
    cog = estate.bot.get_cog("BirthdayCog")
    await save(M.Birthday(user_id=MEMBER, guild_id=GUILD, birth_month=2, birth_day=29, birth_year=2000))
    for day, posts in (((2027, 2, 28), 1), ((2027, 3, 1), 0), ((2028, 2, 28), 0), ((2028, 2, 29), 1)):
        estate.discord.log.clear()
        with patch.object(b, "datetime", at(*day, 8)):
            await cog.birthday_check.coro(cog)
        assert len([t for t in texts(estate) if "Happy Birthday" in t]) == posts, day


async def test_f41_next_birthdays_start_from_today(estate):
    import cogs.birthday as b
    await save(*(M.Birthday(user_id=u, guild_id=GUILD, birth_month=m, birth_day=d, birth_year=2000) for u, m, d in ((MEMBER, 1, 5), (OTHER, 12, 30), (SOLDIER, 12, 29), (LAWYER, 2, 29))))
    with patch.object(b, "datetime", at(2026, 12, 29, 8)):
        await estate.command("birthday next", MEMBER)
    import re
    shown = re.findall(r"— (\d\d/\d\d) \(Turning (\d+)\)", said(estate))
    assert shown == [("29/12", "26"), ("30/12", "26"), ("05/01", "27"), ("29/02", "27")], shown


async def test_f42_one_reading_task_after_a_move(estate):
    cog, places = estate.bot.get_cog("TTSCog"), estate.guild.voice_channels[:2]

    class Voice(SimpleNamespace):
        async def move_to(self, channel):
            self.channel = channel

        def is_connected(self):
            return True

        def is_playing(self):
            return False
    vc = Voice(channel=places[0])
    with patch.object(type(estate.guild), "voice_client", property(lambda self: vc)):
        for place in places:
            await cog.start_tts_session(place)
            await estate.settle()
        running = [t for t in asyncio.all_tasks() if "_queue_worker" in repr(t) and not t.done()]
        assert len(running) == 1 and cog.sessions[GUILD].worker_task in running, len(running)


async def test_f43_the_word_filter_loads_when_the_database_is_back(estate):
    await save(M.FilteredWord(guild_id=GUILD, word="badword", added_by=OWNER))
    cog, real = estate.bot.get_cog("WordFilterCog"), db.SessionLocal
    db.SessionLocal = broken
    task = asyncio.create_task(cog.on_ready())
    await estate.settle()
    db.SessionLocal = real
    await until(lambda: "badword" in cog._banned_words.get(GUILD, ()))
    await task


async def test_f44_a_discord_failure_does_not_lose_the_rest(estate):
    from cogs.moderation import apply_escalation
    guild = estate.guild
    for strike in (3, 5, 7, 10):
        estate.discord.fail = lambda m, p: (500, 0) if m in ("PATCH", "PUT", "DELETE") or "/users/@me" in p else None
        answer = await apply_escalation(guild.get_member(MEMBER), guild.get_member(OWNER), strike, "x", guild)
        assert "Could not" in answer, (strike, answer)
    estate.discord.fail = lambda m, p: (500, 0) if m != "GET" else None
    for cog, event, args in (("WelcomeCog", "on_member_join", [person(estate, new_id())]), ("ModerationCog", "on_member_join", [person(estate, new_id())]),
                             ("VerificationCog", "on_member_join", [person(estate, new_id())])):
        await getattr(estate.bot.get_cog(cog), event)(*args)
    estate.discord.fail = lambda m, p: (500, 0) if "/invites" in p else None
    for event, args in (("on_ready", []), ("on_member_join", [person(estate, new_id())])):
        await getattr(estate.bot.get_cog("LoggingCog"), event)(*args)


async def test_f47_the_log_never_holds_what_members_write(estate):
    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())
    keep = Keep()
    logging.disable(logging.NOTSET)
    logging.getLogger("architect").addHandler(keep)
    try:
        in_voice(estate, MEMBER)
        await estate.command("music", MEMBER, {"song": "SECRETSONG"})
        for text in ("!play SECRETSONG", ";;play SECRETSONG", "p!SECRETSONG", "-SECRETSONG"):
            await estate.say(MEMBER, text)
    finally:
        logging.getLogger("architect").removeHandler(keep)
        logging.disable(logging.CRITICAL)
    assert lines and not [x for x in lines if "secretsong" in x.lower()], [x for x in lines if "secretsong" in x.lower()]


async def test_f48_a_wrong_clock_does_not_take_over(estate):
    from database import failover
    stop_tasks()
    ahead = timedelta(0)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + ahead
    names = iter(["homedroid", "local"])
    with patch.object(failover, "datetime", Clock), patch.object(failover, "get_instance_info", lambda: (name, failover.HOST_PRIORITIES[name])), patch.object(asyncio, "sleep", E.REAL_SLEEP):
        name = next(names)
        await failover.wait_for_leadership()
        name, ahead = next(names), timedelta(minutes=2)
        task = asyncio.create_task(failover.wait_for_leadership())
        await E.REAL_SLEEP(0.4)
        assert not task.done(), "the backup took over from a healthy host"
        task.cancel()


# ── Low ───────────────────────────────────────────────────────

async def test_f52_news_without_its_attachment_still_arrives(estate):
    cog = estate.bot.get_cog("NewsCog")
    raw, public = [c.id for c in estate.guild.text_channels[:2]]
    data = estate.discord.message(raw, {"content": "Free game this week"}, OTHER)
    data["attachments"] = [{"id": "5", "filename": "a.png", "size": 10, "url": "https://cdn.discordapp.com/a.png", "proxy_url": "https://cdn.discordapp.com/a.png"}]
    message = discord.Message(state=estate.bot._connection, channel=estate.guild.get_channel(raw), data=data)

    async def unreadable(*a, **k):
        raise OSError("no such file")
    with patch.object(config.Channels, "FREE_LOOT_RAW", raw), patch.object(config.Channels, "FREE_LOOT_PUBLIC", public), patch.object(discord.Attachment, "to_file", unreadable):
        assert await cog._process_mirror_message(message)


class Page:
    """An aiohttp session that answers every address with one page."""
    status = 200

    def __init__(self, html):
        self.html = html

    def get(self, *a, **k):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    async def text(self):
        return self.html


async def test_f53_an_ended_stream_is_not_live(estate):
    from cogs.youtube import detect_video_type
    page = Page('ytInitialPlayerResponse = {"microformat": {"playerMicroformatRenderer": {"liveBroadcastDetails": {"endTimestamp": "x"}}}};"isLive":true "isLiveNow":true {"style":"LIVE"} "status":"LIVE_STREAM"')
    seen = []
    import json
    real = json.loads
    with patch.object(json, "loads", lambda *a, **k: seen.append(1) or real(*a, **k)):
        assert await detect_video_type(page, {"title": "x"}, "abcdefghijk") == "video"
    assert seen, "the page's own details were never read"


async def test_f54_a_video_from_while_franklin_was_off_is_announced(estate):
    import cogs.youtube as y
    cog, place = estate.bot.get_cog("YouTubeCog"), estate.guild.text_channels[0].id
    day = timedelta(days=1)

    def video(id, age):
        return {"yt_videoid": id, "title": "New " + id, "link": "https://www.youtube.com/watch?v=" + id, "media_group": {}, "published_parsed": (datetime.utcnow() - age).timetuple()}

    async def kind(*a):
        return "video"
    for known, newest, announced in ((["old"], video("new", day / 2), True), ([], video("new", day / 2), False), (["old"], video("ancient", day * 90), False), (["new"], video("new", day / 2), False)):
        async with await db.get_session() as s:
            await s.execute(delete(M.PublishedNews))
            await s.commit()
        await save(*(M.PublishedNews(game="yt:Manket", article_id=k, published_at=datetime.utcnow()) for k in known))
        fresh = type(cog)(estate.bot)

        async def videos(*a):
            return [newest]
        fresh._fetch_latest_videos = videos
        with patch.object(y, "CREATORS", [("UCx", "Manket", place)]), patch.object(y, "detect_video_type", kind):
            await fresh._seed_feeds()
            assert await fresh._check_and_post(None, "UCx", "Manket", place) is announced, (known, newest["yt_videoid"])
            assert await fresh._check_and_post(None, "UCx", "Manket", place) is False, "once only"


async def test_f55_the_start_and_stop_menus_close(estate):
    for command, choice in (("start", "homedroid"), ("stop", "homedroid"), ("start", None), ("stop", None)):
        with patch.dict(os.environ, {"INSTANCE_NAME": "local"}):
            errors, _ = await estate.command(command, OWNER)
            menu = [m for m in estate.discord.messages.values() if "Select hosting platform" in str(m["components"])][-1]
            parts = [c for row in menu["components"] for c in row["components"]]
            select_id, cancel_id = (next(c["custom_id"] for c in parts if c["type"] == kind) for kind in (3, 2))
            errors, _ = await estate.press(menu, select_id, OWNER, 3, [choice]) if choice else await estate.press(menu, cancel_id, OWNER)
        assert not errors and not menu["components"], (command, choice, errors, menu["components"])


async def fill_in(estate, command, button, values):
    """Use a command, open its form with a button and send the form. Returns the server's answers."""
    await estate.command(command, OWNER)
    panel = [m for m in estate.discord.messages.values() if m and button in str(m["components"])][-1]
    press = next(c["custom_id"] for row in panel["components"] for c in row["components"] if c.get("label") == button)
    await estate.press(panel, press, OWNER)
    form = [p["data"] for _, path, p, _ in estate.discord.log if path.endswith("/callback") and p.get("type") == 9][-1]
    boxes = [row["components"][0] for row in form["components"]]
    estate.discord.log.clear(), estate.discord.refused.clear()
    errors, _ = await estate.submit(form, OWNER, [v[:b.get("max_length") or 4000] for v, b in zip(values, boxes)], panel)
    return errors, list(estate.discord.refused), texts(estate)


async def test_f32_a_long_announcement_title_is_posted(estate):
    errors, refused, posted = await fill_in(estate, "announce", "Publish Announcement", ["T" * 400, "Hello estate", ""])
    assert not errors and not refused and any("Hello estate" in t for t in posted), (errors, refused, posted)


async def test_f32_a_picture_that_is_no_web_address_is_explained(estate):
    for command, button, values in (("giveaway", "Launch Giveaway", ["Nitro", "For everyone", "", "my picture"]),
                                    ("announce", "Publish Announcement", ["News", "For everyone", "my picture"])):
        errors, refused, posted = await fill_in(estate, command, button, values)
        assert not errors and not refused, (command, errors, refused)
        assert not any("For everyone" in t for t in posted), (command, posted)
        assert any("https://" in str(p) for *_, p, _ in estate.discord.log), (command, estate.discord.log)


async def test_f56_purge_needs_a_number_from_1_to_100(estate):
    for amount in (0, -5, 101):
        await estate.command("purge", OWNER, {"amount": amount})
        assert not [x for x in did(estate, "/messages") if "bulk" in x or x.startswith("DELETE")], amount


async def test_f59_the_command_list_knows_the_staff_commands(estate):
    from utils.command_indexer import collect_all_commands, determine_permission_level
    everything = estate.bot.application_commands + estate.bot.pending_application_commands
    limited = [c for c in everything if getattr(c, "default_member_permissions", None)]
    bad = [c.name for c in limited if not isinstance(c, discord.SlashCommandGroup) and determine_permission_level(c).startswith("Everyone")]
    assert len(limited) > 15 and not bad, bad
    assert determine_permission_level(next(c for c in everything if c.name == "8ball")).startswith("Everyone")


async def test_f60_the_database_copier_never_empties_a_used_database(estate):
    import tempfile
    from database import migrate_db
    folder = tempfile.mkdtemp()
    a, b, empty = (f"sqlite+aiosqlite:///{folder}/{n}.db".replace("\\", "/") for n in ("a", "b", "empty"))

    async def write(url, *values):
        engine = migrate_db._make_engine(url)
        async with engine.begin() as c:
            await c.run_sync(M.Base.metadata.create_all)
            for value in values:
                await c.execute(M.FilteredWord.__table__.insert(), {"guild_id": 1, "word": value, "added_by": 1})
        await engine.dispose()

    async def words(url):
        engine = migrate_db._make_engine(url)
        async with engine.connect() as c:
            found = [r.word for r in await c.execute(select(M.FilteredWord.__table__))]
        await engine.dispose()
        return found
    await write(a, "from a"), await write(b, "from b")
    refused, migrate_db.print = None, lambda *a: None  # its progress lines
    try:
        await migrate_db.migrate(a, b)
    except SystemExit as e:
        refused = str(e)
    assert refused and "--replace" in refused and await words(b) == ["from b"], (refused, await words(b))
    await migrate_db.migrate(a, b, replace=True)
    assert await words(b) == ["from a"]
    engine = migrate_db._make_engine(empty)  # a source without tables
    async with engine.begin() as c:
        await c.execute(select(1))
    await engine.dispose()
    refused = None
    try:
        await migrate_db.migrate(empty, b, replace=True)
    except SystemExit as e:
        refused = str(e)
    assert refused and "filtered_words" in refused and await words(b) == ["from a"], refused


async def test_f63_drawing_a_card_does_not_block(estate):
    import threading
    from utils import cards
    where = []
    with patch.object(cards, "create_level_up_image", lambda **k: where.append(threading.current_thread())):
        await cards.generate_level_up_card(estate.guild.get_member(MEMBER), 1, 2, "x")
    assert where and where[0] is not threading.main_thread()


async def main(names):
    global runner
    runner = asyncio.current_task()
    logging.disable(logging.CRITICAL)
    estate = await E.Estate().open()
    assert db.engine.dialect.name == "sqlite", "Refusing to run: this is not the temporary SQLite database."
    members, failed = list(E.MEMBERS), 0
    for name, test in list(globals().items()):
        if not name.startswith("test_") or names and not any(name.startswith(n) for n in names):
            continue
        E.MEMBERS[:] = members
        async with await db.get_session() as s:
            for table in M.Base.metadata.sorted_tables:
                await s.execute(delete(table))
            await s.commit()
        estate.discord.__init__()
        import utils.locks
        utils.locks._locked.clear()
        started = time.time()
        try:
            estate.start()
            await asyncio.wait_for(test(estate), 40)
            print("ok ", name, f"{time.time() - started:.1f}s", flush=True)
        except Exception as err:
            failed += 1
            print("FAILED", name, "|", repr(err)[:400], flush=True)
            if len(names) == 1:
                traceback.print_exc()
        others = asyncio.all_tasks() - {asyncio.current_task()}
        for task in others:
            task.cancel()
        await asyncio.wait(others, timeout=3) if others else None
    sys.stdout.flush()
    import os
    os._exit(bool(failed))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
