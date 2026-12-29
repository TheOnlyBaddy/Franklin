"""Run: python -m tests.audit.codes commands|buttons [part of parts]   Makes Discord or the database fail, and lists each answer without a code that is also in the log."""
import asyncio
import json
import logging
import os
import re
import sys

from tests.audit import buttons, estate as E
from tests.audit.commands import SKIP, plan
from tests.audit.estate import GODFATHER, Estate

import discord
from database import db
from sqlalchemy.exc import OperationalError
from utils import error_codes, errors

records = []


class Collect(logging.Handler):
    def emit(self, record):
        errors.mark(record)
        records.append(record)


def check(d, what, how, count):
    """One line for each answer that breaks a rule."""
    replies = [json.dumps(p, ensure_ascii=False) for _, path, p, _ in d.log if p and path.startswith(("/interactions", "/webhooks"))]
    known = {(r.code.id, r.ref) for r in records if r.code}
    broken = [r for r in records if r.levelno >= logging.ERROR]
    count["runs"] += 1
    coded = False
    for text in replies:
        shown = re.search(r"Code `?([A-Z]{3}-\d{3})`? · Reference `?([0-9A-F]{6})", text)
        if shown:
            coded = True
            count["with a code"] += 1
            if shown.groups() not in known:
                print("NOT IN THE LOG", what, how, shown.groups(), flush=True)
            elif error_codes.ALL[shown[1]].unknown:
                print("UNKNOWN CODE", what, how, shown[1], broken[-1].getMessage()[:200] if broken else "", flush=True)
        elif "❌" in text or "went wrong" in text.lower():
            print("NO CODE", what, how, text[:260], flush=True)
    if broken and not coded:
        print("NOT TOLD", what, how, "|", broken[0].getMessage()[:200], "| replies:", [r[:120] for r in replies][:3], flush=True)


def down(*a, **k):
    raise OperationalError("SELECT 1", {}, Exception("down"))


async def commands(estate, names, count):
    d, real = estate.discord, db.SessionLocal
    for name in names:
        head, _, sub = name.partition(" ")
        top = next(c for c in estate.bot.application_commands + estate.bot.pending_application_commands if c.name == head)
        command = next(c for c in top.subcommands if c.name == sub) if sub else top
        for how, answer in (("discord 403", (403, 50013)), ("discord 500", (500, 0)), ("database down", None)):
            d.log.clear(), records.clear()
            # Answers to the person still work, or there would be nothing to see.
            d.fail = (lambda m, p: None if p.startswith(("/interactions", "/webhooks")) else answer) if answer else None
            db.SessionLocal = real if answer else down
            try:
                await estate.command(name, GODFATHER, plan(command, "all"))
            finally:
                d.fail, db.SessionLocal = None, real
            check(d, "/" + name, how, count)


async def main(kind, part, parts):
    estate = await Estate().open()
    await estate.ready()
    logging.disable(logging.NOTSET)
    logging.getLogger("architect").addHandler(Collect(logging.WARNING))
    logging.getLogger("architect").propagate = False
    everything = estate.bot.application_commands + estate.bot.pending_application_commands
    names = sorted({f"{c.name} {s.name}" for c in everything if isinstance(c, discord.SlashCommandGroup) for s in c.subcommands}
                   | {c.name for c in everything if not isinstance(c, discord.SlashCommandGroup)})
    names, count = [n for n in names[part::parts] if n not in SKIP], {"runs": 0, "with a code": 0}
    if kind == "commands":
        await commands(estate, names, count)
    else:
        class Fail:  # what buttons.py switches on, but answers to the person still work
            def __set__(self, d, fail):
                d.__dict__["_fail"] = fail and (lambda m, p: None if p.startswith(("/interactions", "/webhooks")) else fail(m, p))

            def __get__(self, d, owner=None):
                return d.__dict__.get("_fail")
        type(estate.discord).fail = Fail()
        press, submit = estate.press, estate.submit

        def fresh(call):
            async def run(*a, **k):
                records.clear()
                return await call(*a, **k)
            return run
        estate.press, estate.submit = fresh(press), fresh(submit)
        buttons.report = lambda where, what, who, errs, seen, d, extra="": check(d, f"{where}: {what}", who, count)
        for name in names:
            head, _, sub = name.partition(" ")
            top = next(c for c in everything if c.name == head)
            command = next(c for c in top.subcommands if c.name == sub) if sub else top
            for place in (None, E.VOICE_CHANNEL):
                await buttons.explore(estate, (name, plan(command, "all"), place), [], "/" + name, 3)
    print(json.dumps(count), flush=True)
    os._exit(0)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], *(int(x) for x in (sys.argv[2:4] or (0, 1)))))
