"""Run: python -m tests.audit.scenarios [name ...]   Plays through situations and prints what really happened."""
import asyncio
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta, timezone

from tests.audit import estate as E
from tests.audit.estate import BOT, GODFATHER, GUILD, LAWYER, MEMBER, OTHER, OWNER, SOLDIER, Estate

import config
import discord
from database import db, models as M
from sqlalchemy import func, select

SCENARIOS = {}


def scenario(f):
    SCENARIOS[f.__name__] = f
    return f


def did(estate, *words):
    return [f"{m} {re.sub(r'[0-9]{15,}', '#', p)}" for m, p, *_ in estate.discord.log if m != "GET" and (not words or any(w in p for w in words))]


def texts(estate, since=0):
    return [((p.get("content") or "") + " ".join((e.get("title") or "") + " / " + (e.get("description") or "") for e in p.get("embeds") or [])).replace("\n", " ")
            for m, path, p, _ in estate.discord.log[since:] if m == "POST" and "/messages" in path]


async def rows(query):
    async with await db.get_session() as s:
        return (await s.scalars(query)).all()


async def count(model, *where):
    async with await db.get_session() as s:
        return await s.scalar(select(func.count()).select_from(model).where(*where))


async def save(*things):
    async with await db.get_session() as s:
        s.add_all(things)
        await s.commit()


def person(estate, id, roles=(), guild=None):
    data = {"user": E.user(id), "roles": [str(r) for r in roles], "joined_at": E.stamp(), "deaf": False, "mute": False, "nick": None, "avatar": None,
            "flags": 0, "premium_since": None, "communication_disabled_until": None}
    if not any(m["user"]["id"] == str(id) for m in E.MEMBERS):
        E.MEMBERS.append(data)
    member = discord.Member(data=data, guild=guild or estate.guild, state=estate.bot._connection)
    (guild or estate.guild)._add_member(member)
    return member


def new_id(age=timedelta(days=400)):
    new_id.n = getattr(new_id, "n", 0) + 1
    return discord.utils.time_snowflake(datetime.now(timezone.utc) - age) + new_id.n


def broken(*a, **k):
    raise RuntimeError("database is down")


@scenario
async def raid(estate):
    cog = estate.bot.get_cog("ServerToolsCog")
    async with await db.get_session() as s:
        cfg = await s.scalar(select(M.ServerAntiRaidConfig)) or M.ServerAntiRaidConfig(guild_id=GUILD)
        cfg.enabled, cfg.join_threshold, cfg.time_window, cfg.raid_action, cfg.min_account_age_days, cfg.age_action = True, 5, 30, "BAN", 7, "BAN"
        s.add(cfg)
        await s.commit()
    estate.discord.log.clear()
    await cog.on_member_join(person(estate, new_id(timedelta(days=1))))
    print("  a 1-day-old account, rule is BAN under 7 days: bans sent", len(did(estate, "/bans/")), "| staff were told:", texts(estate)[-1:][0][-60:])
    estate.discord.log.clear()
    for _ in range(12):
        await cog.on_member_join(person(estate, new_id()))
    print("  12 accounts join, rule is BAN from 5: bans sent", len(did(estate, "/bans/")), "|", [t[:200] for t in texts(estate) if "RAID" in t])


@scenario
async def raid_kick(estate):
    cog = estate.bot.get_cog("ServerToolsCog")
    async with await db.get_session() as s:
        s.add(M.ServerAntiRaidConfig(guild_id=GUILD, enabled=True, join_threshold=5, time_window=30, raid_action="KICK", min_account_age_days=0, age_action="FLAG"))
        await s.commit()
    for _ in range(12):
        await cog.on_member_join(person(estate, new_id()))
    kicked = [x for x in did(estate, "/members/") if x.startswith("DELETE")]
    print("  12 raiders, rule is KICK from 5: kicked", len(kicked))


@scenario
async def other_server(estate):
    other = estate.bot._connection._add_guild_from_data({**estate.data, "id": "900000000000000099", "channels": [], "members": estate.data["members"][:1]})
    other = estate.bot.get_guild(900000000000000099)
    cog = estate.bot.get_cog("ServerToolsCog")
    for _ in range(12):
        await cog.on_member_join(person(estate, new_id(), guild=other))
    lone = person(estate, new_id())
    await cog.on_member_join(lone)
    print("  12 people joined ANOTHER server: servers with a raid:", len(cog._raids), "| the main server is counted as raided already:", GUILD in cog._raids)


@scenario
async def strikes(estate):
    m = estate.discord
    seen = {}
    for n in range(1, 12):
        m.log.clear()
        errors, _ = await estate.command("warn", GODFATHER, {"member": MEMBER, "reason": "x"})
        seen[n] = (did(estate, "/bans/", "/members/"), [repr(e)[:90] for e in errors])
    for n in (3, 5, 7, 10, 11):
        print(f"  strike {n}:", seen[n])
    print("  the DM told the member at strike 10:", next((t[:80] for t in texts(estate) if "banned" in t), None))


@scenario
async def escalation_switch(estate):
    await estate.bot.get_cog("AutoModCog")._get_automod_config(GUILD)
    async with await db.get_session() as s:
        cfg = await s.scalar(select(M.AutoModConfig))
        cfg.warn_escalation_enabled = False
        await s.commit()
    for _ in range(3):
        estate.discord.log.clear()
        await estate.command("warn", GODFATHER, {"member": MEMBER, "reason": "x"})
    print("  escalation is switched OFF, third warning still did:", did(estate, "/members/"))


@scenario
async def rank_order(estate):
    for who, name in ((SOLDIER, "the Soldier"), (LAWYER, "the Lawyer")):
        for command, options in (("warn", {"member": GODFATHER, "reason": "x"}), ("timeout", {"member": GODFATHER, "duration": "1h", "reason": "x"}),
                                 ("shadowmute", {"member": GODFATHER, "reason": "x"}), ("setnick", {"member": GODFATHER, "nickname": "x"}),
                                 ("kick", {"member": GODFATHER, "reason": "x"}), ("tempban", {"member": GODFATHER, "duration": "1h", "reason": "x"})):
            estate.discord.log.clear()
            before = await count(M.Warning)
            errors, _ = await estate.command(command, who, options)
            reply = [(p.get("content") or (p.get("embeds") or [{}])[0].get("title") or "")[:70] for m, path, p, _ in estate.discord.log if path.startswith("/webhooks")][-1:]
            print(f"  {name} uses /{command} on the Godfather:", did(estate, "/members/", "/bans/") or "no action", "| warning saved" if await count(M.Warning) > before else "", [repr(e)[:80] for e in errors], reply)
    estate.discord.log.clear()
    await estate.command("tempban", LAWYER, {"member": LAWYER, "duration": "1h", "reason": "x"})
    print("  the Lawyer temp-bans themselves:", did(estate, "/users/@me", "/bans/"))


@scenario
async def unlockdown(estate):
    rules = estate.guild.text_channels[0]
    data = next(c for c in E.CHANNELS if c["id"] == str(rules.id))
    data["permission_overwrites"] = [{"id": str(GUILD), "type": 0, "allow": "0", "deny": str(discord.Permissions(send_messages=True).value)}]
    rules._update(estate.guild, data)
    print("  before: members can write in a read-only channel:", rules.permissions_for(estate.guild.get_member(MEMBER)).send_messages)
    for command in ("lockdown", "unlockdown"):
        estate.discord.log.clear()
        await estate.command(command, OWNER)
        last = [(m, p, j) for m, p, j, _ in estate.discord.log if f"/channels/{rules.id}/permissions/" in p]
        for m, p, j in last:
            data["permission_overwrites"] = [] if m == "DELETE" else [{"id": str(GUILD), "type": 0, "allow": j["allow"], "deny": j["deny"]}]
            rules._update(estate.guild, data)
        print(f"  after /{command}: sent {[(m, j) for m, p, j in last]}, members can write:", rules.permissions_for(estate.guild.get_member(MEMBER)).send_messages)


@scenario
async def zalgo(estate):
    for name, text in (("keycap emoji", "I am number 1️⃣"), ("family emoji", "my family 👨‍👩‍👧"), ("burning heart", "love it ❤️‍🔥"), ("Hindi", "क्‍या हाल है"),
                       ("Hindi, plain", "नमस्ते दोस्त"), ("Persian", "می‌خواهم"), ("plain", "hello"), ("rainbow flag", "🏳️‍🌈"), ("list with dashes", "- milk\n- eggs"), ("minus", "-5 degrees today"), ("real zalgo", "h̷̢̛͓e̸̛͔l̶͇̈́l̴̰̎o̵͙̐")):
        estate.discord.log.clear()
        import cogs.moderation as mod
        mod._spam_tracker.clear()
        await estate.say(MEMBER, text)
        print(f"  {name}: {'DELETED' if any(x.startswith('DELETE') for x in did(estate, '/messages/')) else 'kept'} {[t[:90] for t in texts(estate)][:1]}")


@scenario
async def spam(estate):
    _, problems = await estate.say(MEMBER, "warm up")
    estate.discord.log.clear()
    for i in range(6):
        await estate.say(MEMBER, f"message {i}")
    print("  6 quick messages: warnings saved", await count(M.Warning), "| actions:", did(estate, "/members/"), "|", [t[:70] for t in texts(estate)])


@scenario
async def birthdays(estate):
    import cogs.birthday as b
    cog = estate.bot.get_cog("BirthdayCog")
    real = b.datetime

    def at(y, m, d):
        class Fixed(real):
            @classmethod
            def now(cls, tz=None):
                return real(y, m, d, 8, tzinfo=tz)
        b.datetime = Fixed
    await save(M.Birthday(user_id=MEMBER, guild_id=GUILD, birth_month=2, birth_day=29, birth_year=2000),
               M.Birthday(user_id=OTHER, guild_id=GUILD, birth_month=3, birth_day=5, birth_year=2000),
               M.Birthday(user_id=SOLDIER, guild_id=GUILD, birth_month=3, birth_day=5, birth_year=2000))
    try:
        for day in ((2027, 2, 28), (2027, 3, 1), (2028, 2, 29)):
            at(*day)
            estate.discord.log.clear()
            await cog.birthday_check()
            print("  29 February birthday, on", day, "announced:", len(texts(estate)))
        at(2027, 3, 5)
        estate.discord.log.clear()
        fails = iter([(500, 0)])
        estate.discord.fail = lambda m, p: next(fails, None) if m == "POST" else None
        try:
            await cog.birthday_check()
        except Exception as e:
            print("  two birthdays, the first post fails:", type(e).__name__, "raised, posts tried", len(texts(estate)), "of 2")
    finally:
        b.datetime, estate.discord.fail = real, None
    print("  /birthday next, today is", real.now().date(), end=": ")
    estate.discord.log.clear()
    await estate.command("birthday next", MEMBER)
    print([p["embeds"][0].get("description", "")[:300] or [f["value"] for f in p["embeds"][0].get("fields", [])] for _, path, p, _ in estate.discord.log if p.get("embeds")])


@scenario
async def timers_survive(estate):
    import cogs
    loops = {}
    for name, cog in estate.bot.cogs.items():
        for key in dir(type(cog)):
            if isinstance(getattr(type(cog), key, None), discord.ext.tasks.Loop):
                loops[f"{name}.{key}"] = getattr(cog, key)
    vc = estate.guild.get_channel(E.VOICE_CHANNEL)
    vc.guild._voice_states[MEMBER] = discord.VoiceState(data={"self_mute": False, "self_deaf": False, "mute": False, "deaf": False, "suppress": False, "session_id": "x"}, channel=vc)
    real, estate.bot._ready_or_wait = db.SessionLocal, None
    what = os.environ.get("AUDIT_BREAK", "database")
    if what == "database":
        db.SessionLocal = broken
    else:
        estate.discord.fail = lambda m, p: (500, 0)
    estate.bot._ready.set() if hasattr(estate.bot, "_ready") and hasattr(estate.bot._ready, "set") else None
    await E.REAL_SLEEP(4)
    db.SessionLocal, estate.discord.fail = real, None
    for name, loop in loops.items():
        print(f"  {name}: {'STOPPED FOR GOOD: ' + repr(loop.get_task().exception())[:80] if loop.get_task() and loop.get_task().done() else 'still running'}, rounds {loop.current_loop}")


@scenario
async def weekly(estate):
    import cogs.leveling as l
    import cogs.xp_events as x
    await save(M.MemberXP(guild_id=GUILD, user_id=MEMBER, total_xp=5000, current_level=9, messages_sent=9, last_xp_at=datetime(2026, 1, 1), joined_at=datetime(2026, 1, 1)))
    real = datetime
    posts = {}
    for started in (0, 5, 12, 18):  # the hour the bot was started; the timer then runs every 24 hours
        total = 0
        for day in range(14):
            class Fixed(real):
                @classmethod
                def now(cls, tz=None):
                    return real(2026, 11, 1, started, 30, tzinfo=tz) + timedelta(days=day)
            l.datetime = Fixed
            estate.discord.log.clear()
            await estate.bot.get_cog("LevelingCog").weekly_leaderboard()
            total += len(texts(estate))
        posts[started] = total
    l.datetime = real
    print("  leaderboards posted in two weeks, by the hour the bot started:", posts)
    done = {}
    for started in (0, 3, 12):
        class Fixed(real):
            @classmethod
            def now(cls, tz=None):
                return real(2026, 11, 1, started, 30, tzinfo=tz)
        x.datetime = Fixed
        before = (await rows(select(M.MemberXP.total_xp)))[0]
        await estate.bot.get_cog("XPEventsCog").decay_loop()
        done[started] = before - (await rows(select(M.MemberXP.total_xp)))[0]
    x.datetime = real
    print("  XP removed from an inactive member, by the hour the bot started:", done)


@scenario
async def after_restart(estate):
    """What people were promised before a restart."""
    await estate.command("reminder", MEMBER, {"duration": "1m", "message": "tea"})
    await estate.command("schedule create", GODFATHER, {"title": "Party", "message": "Tonight", "delay": "1m"})
    await estate.command("afk", MEMBER, {"reason": "lunch"})
    async with await db.get_session() as s:
        past = datetime.utcnow() - timedelta(minutes=5)
        (await s.scalar(select(M.UserReminder))).remind_at = past
        (await s.scalar(select(M.ScheduledAnnouncement))).fire_at = past
        await s.commit()
    for name, loop in (("UtilityCog", "send_reminders"), ("AnnouncementsCog", "post_due")):
        getattr(estate.bot.get_cog(name), loop).cancel()
    print("  saved reminders:", [(r.status) for r in await rows(select(M.UserReminder))], "| saved announcements:", await count(M.ScheduledAnnouncement))
    estate.start()
    estate.discord.log.clear()
    await estate.ready()
    await E.REAL_SLEEP(1)
    print("  after the restart, messages about them:", [t for t in texts(estate) if "tea" in t or "Party" in t])


@scenario
async def negative_times(estate):
    for command, options in (("reminder", {"message": "tea", "duration": "-5m"}), ("reminder", {"message": "tea", "duration": "99999999999d"}), ("reminder", {"message": "t", "duration": "m"}),
                             ("schedule create", {"title": "P", "message": "T", "delay": "-5m"}), ("schedule create", {"title": "P", "message": "T", "delay": "99999999999h"}),
                             ("timeout", {"member": MEMBER, "reason": "x", "duration": "40d"}), ("timeout", {"member": MEMBER, "reason": "x", "duration": "-1h"}),
                             ("timeout", {"member": MEMBER, "reason": "x", "duration": "99999999999d"}), ("tempban", {"member": MEMBER, "reason": "x", "duration": "-1d"}),
                             ("tempban", {"member": MEMBER, "reason": "x", "duration": "99999999999d"}), ("ban", {"member": MEMBER, "reason": "x", "delete_days": 30}),
                             ("purge", {"amount": 0}), ("purge", {"amount": 5000}), ("slowmode", {"seconds": 99999})):
        estate.discord.log.clear()
        errors, seen = await estate.command(command, GODFATHER, options)
        reply = [(p.get("content") or (p.get("embeds") or [{}])[0].get("title") or "")[:90] for m, path, p, _ in estate.discord.log if path.startswith("/webhooks")]
        dm = [t[:60] for (m, path, p, _), t in zip([x for x in estate.discord.log if x[0] == "POST" and "/messages" in x[1]], texts(estate))]
        print(f"  /{command} {options}: {seen}, reply {reply[-1:]}, posts {dm[:2]}, errors {[type(e).__name__ + ' ' + str(e)[:60] for e in errors]}")


@scenario
async def starboard(estate):
    channel = estate.guild.get_channel(E.COMMANDS_CHANNEL)
    m = estate.discord.message(channel.id, {"content": "best message"}, MEMBER)
    m["reactions"] = [{"emoji": {"id": None, "name": "⭐"}, "count": 5, "me": False, "count_details": {"burst": 0, "normal": 5}, "burst_colors": [], "me_burst": False}]
    payload = lambda: discord.RawReactionActionEvent({"user_id": str(OTHER), "channel_id": str(channel.id), "message_id": m["id"], "guild_id": str(GUILD), "type": 0, "message_author_id": str(MEMBER), "burst": False},
                                                     discord.PartialEmoji(name="⭐"), "REACTION_ADD")
    cog = estate.bot.get_cog("StarboardCog")
    await asyncio.gather(cog.on_raw_reaction_add(payload()), cog.on_raw_reaction_add(payload()))
    print("  two stars at the same moment: posts", sum("best message" in t for t in texts(estate)))
    estate.start()
    await estate.bot.get_cog("StarboardCog").on_raw_reaction_add(payload())
    print("  one more star after a restart: posts", sum("best message" in t for t in texts(estate)), "| rows in the starboard table:", await count(M.StarboardEntry))


@scenario
async def tickets(estate):
    d = estate.discord
    await asyncio.gather(estate.command("ticket", MEMBER, {}), estate.command("ticket", MEMBER, {}))
    print("  /ticket pressed twice at once: tickets open", await count(M.TicketRecord, M.TicketRecord.status == "OPEN"))
    data = E.thread("ticket-member", E.COMMANDS_CHANNEL, 12)
    thread = discord.Thread(guild=estate.guild, state=estate.bot._connection, data=data)
    estate.guild._add_thread(thread)
    await save(M.TicketRecord(guild_id=GUILD, channel_id=E.COMMANDS_CHANNEL, thread_id=thread.id, user_id=MEMBER, status="OPEN"))
    for i in range(250):
        d.message(thread.id, {"content": f"line {i}"}, MEMBER)
    panel = d.message(thread.id, {"content": "x", "components": []})
    E.CHANNELS.append(data | {"type": 12})
    await estate.ready()
    for who, name in ((MEMBER, "a member"), (OWNER, "the server owner"), (SOLDIER, "a Soldier")):
        for button in ("claim_ticket", "close_ticket"):
            d.log.clear()
            errors, seen = await estate.press(panel, button, who)
            reply = [(p.get("content") or "")[:60] for m, path, p, _ in d.log if path.startswith("/webhooks")]
            print(f"  {name} presses {button}: {reply} {[repr(e)[:100] for e in errors]}")
    print("  still open:", await count(M.TicketRecord, M.TicketRecord.status == "OPEN", M.TicketRecord.thread_id == thread.id))


@scenario
async def ticket_log_fails(estate):
    """The transcript cannot be posted. Can the ticket still be closed?"""
    d = estate.discord
    data = E.thread("ticket-member", E.COMMANDS_CHANNEL, 12)
    estate.guild._add_thread(discord.Thread(guild=estate.guild, state=estate.bot._connection, data=data))
    E.CHANNELS.append(data)
    panel = d.message(data["id"], {"content": "x"})
    await estate.ready()
    logs = config.Channels.CONCIERGE_LOGS
    d.fail = lambda m, p: (403, 50013) if m == "POST" and f"/channels/{logs}/" in p else None
    errors, seen = await estate.press(panel, "close_ticket", SOLDIER)
    print("  transcript refused by Discord:", [repr(e)[:80] for e in errors], "| thread archived:", any(m == "PATCH" and p == f"/channels/{data['id']}" for m, p, *_ in d.log))


@scenario
async def reroll(estate):
    """20 rerolls of a giveaway with three entrants. How often does the same person win again?"""
    cog = estate.bot.get_cog("GiveawayCog")
    people = [estate.guild.get_member(x) for x in (MEMBER, OTHER, SOLDIER)]

    async def entrants(message):
        return people
    cog.get_entrants = entrants
    won = []

    class Interaction:
        guild, user, channel, message = estate.guild, people[2], estate.guild.get_channel(E.COMMANDS_CHANNEL), None

        class followup:
            async def send(*a, **k):
                pass
    m = estate.discord.message(E.COMMANDS_CHANNEL, {"content": "x"})
    message = discord.Message(state=estate.bot._connection, channel=Interaction.channel, data=m)
    await save(M.GiveawayData(guild_id=GUILD, channel_id=E.COMMANDS_CHANNEL, message_id=message.id, host_id=OWNER, prize="car", winner_count=1, ends_at=datetime.utcnow(), status="CONCLUDED"))
    for _ in range(20):
        await cog._trigger_reroll_from_ui(Interaction, message, "car", 1)
        won.append((await rows(select(M.GiveawayData.winner_ids_json)))[0])
    print("  the reroll picked the person who had just won:", sum(a == b for a, b in zip(won, won[1:])), "of 19 times")


@scenario
async def voice_level(estate):
    cog = estate.bot.get_cog("XPEventsCog")
    cog.voice_xp_loop.cancel()
    vc = estate.guild.get_channel(E.VOICE_CHANNEL)
    estate.guild._voice_states[MEMBER] = discord.VoiceState(data={"self_mute": False, "self_deaf": False, "mute": False, "deaf": False, "suppress": False, "session_id": "x"}, channel=vc)
    for _ in range(200):
        await cog.voice_xp_loop()
    row = (await rows(select(M.MemberXP)))[0]
    from cogs.leveling import xp_progress
    print("  after 200 rounds in voice: XP", row.total_xp, "| saved level", row.current_level, "| level for that XP", xp_progress(row.total_xp)[0], "| roles given:", did(estate, "/roles/"))


@scenario
async def two_tts_workers(estate):
    """Franklin reads in one voice channel and is asked to move to another."""
    cog = estate.bot.get_cog("TTSCog")
    from types import SimpleNamespace
    places = estate.guild.voice_channels[:2]

    class Voice(SimpleNamespace):
        async def move_to(self, channel):
            self.channel = channel

        def is_connected(self):
            return True

        def is_playing(self):
            return False
    vc = Voice(channel=places[0])
    type(estate.guild).voice_client = property(lambda self: vc)
    await cog.start_tts_session(places[0])
    await cog.start_tts_session(places[1])
    await estate.settle()
    print("  reading tasks after the move:", sum("_queue_worker" in repr(t) and not t.done() for t in asyncio.all_tasks()), "(1 is right)")


@scenario
async def setups(estate):
    d = estate.discord
    ch = config.Channels.GAMING_SETUPS
    await estate.say(MEMBER, "my desk https://example.com/a.png", ch)
    card = next(m for m in reversed(list(d.messages.values())) if m and m["channel_id"] == str(ch) and m.get("components"))
    row = (await rows(select(M.SetupPost)))[0]
    print("  card saved:", row.message_id == int(card["id"]), "| buttons:", [c.get("custom_id") or c.get("url") for r in card["components"] for c in r["components"]])
    for restarted in (False, True):
        if restarted:
            estate.start()
            await estate.ready()
        for button, who in (("fr_setup_select_star_5", OTHER), ("fr_setup_select_star_4", MEMBER), ("setup_action_specs", OTHER), ("setup_action_discuss", OTHER), ("fr_setup_rate_3", OTHER)):
            d.log.clear()
            errors, seen = await estate.press(card, button, who)
            print(f"  {'after a restart, ' if restarted else ''}{button}: {seen}, {[(p.get('content') or (p.get('embeds') or [{}])[0].get('title') or '')[:80] for m, path, p, _ in d.log if path.startswith('/webhooks')]} {[repr(e)[:90] for e in errors]}")


@scenario
async def buttons_after_restart(estate):
    """Every message with buttons that stays in a channel, pressed after Franklin restarted."""
    from cogs.giveaway import ConcludedGiveawayView
    from cogs.stats import OperationsCenterView
    from cogs.music import FranklinRecordsControlView
    from radio.manager import RadioControlView
    from cogs import roles, tickets as t, welcome, verification, setups as s
    d, made = estate.discord, {}
    cog = estate.bot.get_cog("GiveawayCog")
    views = {"giveaway, ended (Reroll)": ConcludedGiveawayView(cog, "car", 1), "operations center": OperationsCenterView(estate.bot), "open a ticket": t.OpenTicketButton(), "welcome": welcome.WelcomeEntranceView(),
             "verify": verification.VerifyButton(), "gear card": s.GearCardActionView(), "interest roles": roles.build_interest_view(), "game roles": roles.build_game_roles_view(),
             "platform": roles.build_platform_view(), "region": roles.build_region_view(), "pings": roles.build_ping_view(), "age": roles.build_age_view(), "gender": roles.build_gender_view(),
             "advice solved": s.SetupAdviceSolvedView(), "ticket controls (Close needs a thread, see the tickets scenario)": t.TicketControlView()}
    for name, view in views.items():
        made[name] = d.message(E.COMMANDS_CHANNEL, {"content": "x", "components": view.to_components()})
    for command, what in (("squad", "squad"), ("heist", "heist")):
        pass
    estate.start()
    await estate.ready()
    for name, message in made.items():
        bad, good = [], 0
        for c in [c for r in message["components"] for c in r["components"]]:
            if c.get("url"):
                continue
            d.log.clear()
            errors, seen = await estate.press(message, c["custom_id"], GODFATHER if "ticket c" in name or "operations" in name or "ended" in name else MEMBER)
            if seen != "answered" or errors:
                bad.append((c.get("label") or c["custom_id"], seen, [repr(e)[:90] for e in errors][:1]))
            else:
                good += 1
        print(f"  {name}: {good} work, not working: {bad}")


@scenario
async def welcome_card(estate):
    from cogs.welcome import WelcomeEntranceView
    d = estate.discord
    card = d.message(E.COMMANDS_CHANNEL, {"content": "Welcome MEMBER", "embeds": [{"title": "Welcome member"}], "components": WelcomeEntranceView().to_components()})
    await estate.press(card, "welcome_verify_btn", OTHER)
    print("  another person pressed Verify on this card, it now says:", json.dumps(d.messages[card["id"]]["embeds"], ensure_ascii=False)[:200])
    print("  log messages about the verification:", [t[:60] for t in texts(estate)])


# ── Found by reading the code (Phase 3) ──

@scenario
async def advice_solved(estate):
    """The bot opens the help thread, so Discord names the bot as its owner."""
    from types import SimpleNamespace
    from cogs.setups import SetupAdviceSolvedView
    thread = discord.Thread(guild=estate.guild, state=estate.bot._connection, data=E.thread("help", str(E.CHANNELS[0]["id"]), 11) | {"owner_id": str(BOT)})

    class Pressed:
        channel, user, said = thread, estate.guild.get_member(MEMBER), []
        message = SimpleNamespace(embeds=[discord.Embed(description=f"**Member:** <@{MEMBER}>")])

        class response:
            async def send_message(text=None, **k):
                Pressed.said.append(text or "solved")
    view = SetupAdviceSolvedView()
    try:
        await SetupAdviceSolvedView.mark_solved(view, view.children[0], Pressed)
    except Exception as err:
        Pressed.said.append(repr(err)[:120])
    print("  the member who asked presses Mark as Solved:", Pressed.said)


@scenario
async def wishlist_long(estate):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    await save(*[M.GearWishlist(guild_id=GUILD, user_id=MEMBER, item_name="Mechanical keyboard " * 7, product_url="https://shop.example/" + "p" * 120, added_at=now) for _ in range(20)])
    errors, seen = await estate.command("wishlist", MEMBER)
    print("  20 items with 140-letter names:", seen, [repr(e)[:150] for e in errors])
    from cogs.setups import render_wishlist_embed
    items = await rows(select(M.GearWishlist).limit(1))
    shown = int(re.search(r"<t:(\d+):R>", render_wishlist_embed(estate.guild.get_member(MEMBER), items).description)[1])
    print("  an item added now is shown as added", round((datetime.now().timestamp() - shown) / 3600, 1), "hours ago (this PC is at UTC", datetime.now().astimezone().strftime("%z") + ")")


@scenario
async def gear_publish_twice(estate):
    from cogs.setups import GearPreviewView
    cog = estate.bot.get_cog("SetupsCog")
    view = GearPreviewView(cog, {"product_name": "Mouse", "category": "Mouse", "store": "Shop", "url": "https://shop.example/m"})
    card = estate.discord.message(E.COMMANDS_CHANNEL, {"content": "x", "components": view.to_components()})
    estate.bot._connection.store_view(view, int(card["id"]))
    publish, _, cancel = [c["custom_id"] for r in card["components"] for c in r["components"]]
    await estate.press(card, cancel, MEMBER)
    for _ in range(2):
        await estate.press(card, publish, MEMBER)
    print("  Cancel, then Publish twice: products saved", await count(M.GearProduct))


@scenario
async def long_song(estate):
    voice = next(v for v in estate.guild.voice_channels)
    estate.guild._voice_states[OWNER] = discord.VoiceState(data={"session_id": "x", "self_mute": False, "self_deaf": False, "self_stream": False, "self_video": False, "suppress": False, "mute": False, "deaf": False, "requested_to_speak_timestamp": None}, channel=voice)
    for name in ("music", "play"):
        errors, seen = await estate.command(name, OWNER, {"song": "la " * 1900}, channel_id=voice.id)
        print(f"  /{name} with 5700 letters:", seen, [repr(e)[:160] for e in errors])


@scenario
async def trivia_stuck(estate):
    """The question service answers, but without a question (its answer when asked too often)."""
    import cogs.trivia as t

    class Reply:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def json(self): return {"response_code": 5, "results": []}
        def get(self, *a, **k): return self
    real, t.aiohttp.ClientSession = t.aiohttp.ClientSession, Reply
    try:
        for n in (1, 2):
            errors, seen = await estate.command("trivia play", MEMBER)
            print(f"  try {n}:", seen, [repr(e)[:80] for e in errors], texts(estate)[-1:])
    finally:
        t.aiohttp.ClientSession = real
    print("  channel still locked:", bool(estate.bot.get_cog("TriviaCog")._active_channels))


@scenario
async def news_lost(estate):
    cog = estate.bot.get_cog("NewsCog")
    print("  the 30-minute Minecraft timer is running after on_ready:", cog.news_poll_loop.is_running())
    raw = next(int(c["id"]) for c in E.CHANNELS if c["type"] == 0)
    public = [int(c["id"]) for c in E.CHANNELS if c["type"] == 0][1]
    config.Channels.FREE_LOOT_RAW, config.Channels.FREE_LOOT_PUBLIC = raw, public
    data = estate.discord.message(raw, {"content": "Free game this week"}, OTHER)
    message = discord.Message(state=estate.bot._connection, channel=estate.guild.get_channel(raw), data=data)
    estate.discord.fail = lambda method, path: (500, 0) if method == "POST" and str(public) in path else None
    print("  Discord fails once, posted:", await cog._process_mirror_message(message))
    estate.discord.fail = None
    cog._processing_messages.clear()
    print("  Discord works again, after a restart, posted:", await cog._process_mirror_message(message))


@scenario
async def video_lost(estate):
    import cogs.youtube as y
    cog = estate.bot.get_cog("YouTubeCog")
    place = next(int(c["id"]) for c in E.CHANNELS if c["type"] == 0)

    async def videos(*a):
        return [{"yt_videoid": "abcdefghijk", "title": "New", "link": "https://www.youtube.com/watch?v=abcdefghijk", "media_group": {}}]

    async def kind(*a):
        return "video"
    cog._fetch_latest_videos, y.detect_video_type = videos, kind
    estate.discord.fail = lambda method, path: (500, 0) if method == "POST" else None
    print("  Discord fails once, posted:", await cog._check_and_post(None, "UCx", "Manket", place))
    estate.discord.fail = None
    print("  next check, posted:", await cog._check_and_post(None, "UCx", "Manket", place))
    fresh = type(cog)(estate.bot)
    fresh._fetch_latest_videos = videos
    await fresh._seed_feeds()
    print("  a video published while Franklin was off is marked as posted at start:", await count(M.PublishedNews, M.PublishedNews.article_id == "abcdefghijk") > 0)


async def main(names):
    logging.disable(logging.CRITICAL)
    for name in names or SCENARIOS:
        print("==", name, flush=True)
        try:
            estate = await Estate().open()
            await asyncio.wait_for(SCENARIOS[name](estate), 60)
        except Exception:
            import traceback
            print("  SCENARIO BROKE", traceback.format_exc()[-900:])
        sys.stdout.flush()
        if len(names) != 1:
            break
    os._exit(0)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
