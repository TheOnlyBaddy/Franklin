"""Run: python -m tests.audit.events   Every listener and timer of every cog: normally, with Discord failing and with the database down."""
import asyncio
import copy
import itertools
import logging
import os
import re
import traceback

from tests.audit import estate as E
from tests.audit.estate import GODFATHER, GUILD, MEMBER, OTHER, Estate
from tests.audit.scenarios import broken, new_id, person

import config
import discord
from cogs.birthday import BirthdayCog  # noqa: F401
from database import db

C = config.Channels
TEXTS = ["hello", "", "https://youtu.be/dQw4w9WgXcQ", "<@700000000000000007> hi", "x" * 4000, "😀", "@everyone", "[a](b) `c` ```d```", "!play x", "pls beg"]


def where(error):
    frames = [f for f in traceback.extract_tb(error.__traceback__) if re.search(r"[\\/]bot[\\/]", f.filename)]
    return f"{type(error).__name__}: {str(error)[:90]} at {os.path.basename(frames[-1].filename)}:{frames[-1].lineno}" if frames else f"{type(error).__name__}: {str(error)[:90]}"


def cases(estate):
    g, d, state = estate.guild, estate.discord, estate.bot._connection
    member, other = g.get_member(MEMBER), g.get_member(OTHER)
    text = g.get_channel(E.COMMANDS_CHANNEL)

    def message(content, channel=None, who=MEMBER, **extra):
        m = d.message(channel or E.COMMANDS_CHANNEL, {"content": content}, who, extra)
        m["member"] = {k: v for k, v in next(x for x in E.MEMBERS if x["user"]["id"] == str(who)).items() if k != "user"}
        return discord.Message(state=state, channel=g.get_channel(int(m["channel_id"])), data=m)

    picture = {"attachments": [{"id": "1", "filename": "a.png", "size": 9, "url": "https://cdn.discordapp.com/a.png", "proxy_url": "https://cdn.discordapp.com/a.png", "content_type": "image/png"}]}
    places = [C.LOUNGE, C.SETUP_ADVICE, C.SETUP_SHOPPING, C.GAMING_SETUPS, C.GALLERY, C.MUSIC_COMMANDS, C.GTA_WEEKLY, C.VALO_RAW, C.FREE_LOOT_RAW, C.MINECRAFT_RAW, C.DEAL_ALERTS_RAW, C.ESTATE_NEWS]
    raid = person(estate, new_id())
    bot_member = person(estate, new_id())
    bot_member._user.bot = True
    changed = copy.copy(member)
    changed._roles = discord.utils.SnowflakeList([config.Roles.GAMER])
    boosted = copy.copy(member)
    boosted.premium_since = discord.utils.utcnow()
    nick = copy.copy(member)
    nick.nick = "x" * 32
    state_of = lambda vc, **k: discord.VoiceState(data={"self_mute": False, "self_deaf": False, "mute": False, "deaf": False, "suppress": False, "session_id": "x", **k}, channel=vc)
    vc, vc2 = g.voice_channels[0], g.voice_channels[1]
    invite = discord.Invite(state=state, data={"code": "abc", "guild": estate.data, "channel": {"id": str(text.id), "name": "x", "type": 0}, "inviter": E.user(MEMBER), "uses": 1, "max_uses": 0, "max_age": 0, "temporary": False, "created_at": E.stamp()}, guild=g, channel=text)
    a_role = g.get_role(config.Roles.GAMER)
    renamed = copy.copy(a_role)
    renamed.name = "New"
    star = lambda kind: discord.RawReactionActionEvent({"user_id": str(OTHER), "channel_id": str(text.id), "message_id": str(message("best").id), "guild_id": str(GUILD), "type": 0, "message_author_id": str(MEMBER), "burst": False}, discord.PartialEmoji(name="⭐"), kind)
    thread = discord.Thread(guild=g, state=state, data=E.thread("ticket-member", text.id, 12))
    gone = discord.RawThreadDeleteEvent({"id": str(thread.id), "type": 12, "guild_id": str(GUILD), "parent_id": str(text.id)})
    closed = E.thread("ticket-member", text.id, 12, thread.id)
    closed["thread_metadata"]["archived"] = True
    return {
        "on_ready": [()],
        "on_message": [(message(t),) for t in TEXTS] + [(message(t, p),) for p in places for t in ("hello", "https://example.com/a.png news")] + [(message("my desk", C.GAMING_SETUPS, **picture),), (message("clip", C.GALLERY, **picture),), (message("by staff", who=GODFATHER),)],
        "on_message_edit": [(message("a"), message(t)) for t in TEXTS],
        "on_message_delete": [(message(t),) for t in TEXTS],
        "on_member_join": [(member,), (raid,), (bot_member,)],
        "on_member_remove": [(member,), (raid,), (bot_member,)],
        "on_member_update": [(member, changed), (changed, member), (member, boosted), (boosted, member), (member, nick)],
        "on_member_ban": [(g, other), (g, other._user)], "on_member_unban": [(g, other._user)],
        "on_guild_role_create": [(a_role,)], "on_guild_role_delete": [(a_role,)], "on_guild_role_update": [(a_role, renamed), (a_role, a_role)],
        "on_voice_state_update": [(m, a, b) for m in (member, bot_member, g.me) for a, b in ((state_of(None), state_of(vc)), (state_of(vc), state_of(None)), (state_of(vc), state_of(vc2)), (state_of(vc), state_of(vc, self_mute=True)), (state_of(vc), state_of(vc, deaf=True)))],
        "on_invite_create": [(invite,)], "on_invite_delete": [(invite,)],
        "on_raw_reaction_add": [(star("REACTION_ADD"),)], "on_raw_reaction_remove": [(star("REACTION_REMOVE"),)],
        "on_raw_message_delete": [(discord.RawMessageDeleteEvent({"id": "5", "channel_id": str(text.id), "guild_id": str(GUILD)}),)],
        "on_raw_bulk_message_delete": [(discord.RawBulkMessageDeleteEvent({"ids": ["5", "6"], "channel_id": str(text.id), "guild_id": str(GUILD)}),)],
        "on_raw_thread_delete": [(gone,)], "on_raw_thread_update": [(discord.RawThreadUpdateEvent(closed),)],
    }


async def main():
    logging.disable(logging.CRITICAL)
    estate = await Estate().open()
    d = estate.discord
    loops = [(n, k, getattr(c, k)) for n, c in estate.bot.cogs.items() for k in dir(type(c)) if isinstance(getattr(type(c), k, None), discord.ext.tasks.Loop)]
    for _, _, loop in loops:
        loop.cancel()
    real = db.SessionLocal
    done = {}
    listeners = [(n, e, f) for n, c in estate.bot.cogs.items() for e, f in c.get_listeners()]
    for mode in ("normal", "discord refuses (403)", "discord is down (500)", "database is down"):
        d.fail = {"d": None}.get(mode[0]) and None
        if "403" in mode:
            d.fail = lambda m, p: (403, 50013)
        elif "500" in mode:
            d.fail = lambda m, p: (500, 0)
        db.SessionLocal = broken if "database" in mode else real
        events = cases(estate)
        for name, event, f in listeners:
            if event not in events:
                done.setdefault((name, event), {})["no case"] = set()
                continue
            for args in events[event]:
                d.refused.clear()
                try:
                    await asyncio.wait_for(f(*args), 10)
                    problem = None
                except Exception as e:
                    problem = where(e)
                bad = done.setdefault((name, event), {}).setdefault(mode, set())
                if problem:
                    bad.add(problem)
                if mode == "normal":
                    bad.update("refused by Discord: " + re.sub(r"[0-9]{15,}", "#", r) for r in d.refused)
        for name, key, loop in loops:
            try:
                await asyncio.wait_for(loop.coro(estate.bot.cogs[name]), 20)
                bad = set()
            except Exception as e:
                bad = {"TIMER ENDS FOR GOOD: " + where(e)}
            done.setdefault((name, key), {})[mode] = bad
        await E.REAL_SLEEP(1)
    for (name, event), modes in done.items():
        print(f"{name}.{event}: ran {len(modes)} ways" + "".join(f"\n    {mode}: {b}" for mode, bad in modes.items() for b in sorted(bad)) + ("\n    NO CASE" if "no case" in modes else ""))
    print("unknown routes:", sorted(d.unknown), "| pings:", d.pings[:5])
    __import__("sys").stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    asyncio.run(main())
