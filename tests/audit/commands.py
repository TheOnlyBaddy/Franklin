"""Run: python -m tests.audit.commands [part of parts]   Runs every slash command in several ways and prints one line per problem."""
import asyncio
import json
import logging
import re
import sys
import traceback

from tests.audit import estate as E
from tests.audit.estate import GODFATHER, LAWYER, MEMBER, OTHER, OWNER, Estate

import discord
from database import db
from discord.ext import commands as ext

GOOD = {"duration": "1h", "when": "1h", "time": "1h", "user_id": str(OTHER), "url": "https://example.com", "image_url": "https://example.com/a.png",
        "color": "#C9A84C", "colour": "#C9A84C", "hex": "#C9A84C", "year": 2000, "delay": "1h"}


def plan(command, mode):
    out = {}
    for o in command.options:
        if mode == "required" and not o.required:
            continue
        kind, name = o.input_type.value, o.name
        if o.choices:
            value = o.choices[0].value
        elif kind == 3:
            value = GOOD.get(name, "hello estate")
            if mode == "long":
                value = ("@everyone " + "x" * 6000)[:o.max_length or 6000]
            if mode == "odd":
                value = "-5m" if name in ("duration", "when", "time", "delay") else "٣"
            if mode == "blank":
                value = "h" if name in ("duration", "when", "time", "delay") else "​"
        elif kind == 4:
            low, high = o.min_value, o.max_value
            value = {"long": high if high is not None else 2**53 - 1, "odd": low if low is not None else -(2**53 - 1)}.get(mode, GOOD.get(name, max(low or 1, 1)))
        elif kind == 10:
            value = o.min_value or 1.5
        elif kind == 5:
            value = True
        elif kind == 6:
            value = MEMBER
        elif kind == 7:
            value = next(int(c["id"]) for c in E.CHANNELS if c["type"] in ([t.value for t in o.channel_types] or [0]))
        elif kind == 8:
            value = int(E.ROLES[3]["id"])
        elif kind == 11:
            value = 5
        else:
            value = MEMBER
        out[name] = value
    return out


SKIP = {"stop": "ends the process, covered by tests/test_stop.py"}


async def main(part, parts):
    estate = await Estate().open()
    if part == 0:
        for name, why in await estate.ready():
            print(json.dumps({"command": "on_ready " + name, "mode": "start", "problem": why}))
    else:
        await estate.ready()
    names = []
    for c in estate.bot.application_commands + estate.bot.pending_application_commands:
        names += [f"{c.name} {s.name}" for s in c.subcommands] if isinstance(c, discord.SlashCommandGroup) else [c.name]
    names = sorted(set(names))[part::parts]
    real_session = db.SessionLocal
    for name in names:
        head, _, sub = name.partition(" ")
        top = next(c for c in estate.bot.application_commands + estate.bot.pending_application_commands if c.name == head)
        command = next(c for c in top.subcommands if c.name == sub) if sub else top
        runs = [("valid", GODFATHER, "all"), ("required only", GODFATHER, "required"), ("no role", MEMBER, "all"), ("the lawyer", LAWYER, "all"),
                ("owner", OWNER, "all"), ("very long", GODFATHER, "long"), ("odd values", GODFATHER, "odd"), ("blank", GODFATHER, "blank"),
                ("discord 403", GODFATHER, "all"), ("discord 500", GODFATHER, "all"), ("database down", GODFATHER, "all")]
        for label, who, mode in runs:
            d = estate.discord
            d.refused.clear(), d.pings.clear(), d.log.clear()
            d.fail = {"discord 403": lambda m, p: (403, 50013), "discord 500": lambda m, p: (500, 0)}.get(label)
            if label == "database down":
                def broken(*a, **k):
                    raise ConnectionError("database is down")
                db.SessionLocal = broken
            try:
                errors, seen = await estate.command(name, who, plan(command, mode))
            except Exception as err:
                errors, seen = [err], None
                traceback.print_exc()
            finally:
                d.fail, db.SessionLocal = None, real_session
            denied = [e for e in errors if isinstance(e, (ext.CheckFailure, discord.CheckFailure))]
            real = [e for e in errors if e not in denied]
            did = sorted({f"{m} {re.sub(r'[0-9]{15,}', '#', p)}" for m, p, *_ in d.log if not p.startswith(("/interactions", "/webhooks")) and m != "GET"})
            line = {"command": name, "mode": label, "seen": seen}
            if real:
                e = real[0]
                tb = [f for f in traceback.extract_tb(e.__traceback__) if "bot" + "\\" in f.filename or "/bot/" in f.filename]
                line["error"] = f"{type(e).__name__}: {e}"[:260]
                line["at"] = f"{tb[-1].filename.replace(chr(92), '/').split('/bot/')[-1]}:{tb[-1].lineno}" if tb else "?"
            if d.refused:
                line["refused"] = list(dict.fromkeys(d.refused))[:4]
            if d.pings:
                line["pings"] = d.pings[:2]
            if label == "no role":
                line["did"], line["denied"] = did, bool(denied)
            line["private"] = bool((top.default_member_permissions or discord.Permissions()).value)
            print(json.dumps(line, ensure_ascii=False), flush=True)
    print(json.dumps({"unknown routes": sorted(estate.discord.unknown)}))
    import os
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(main(*(int(x) for x in (sys.argv[1:3] or (0, 1)))))
