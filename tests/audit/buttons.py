"""Run: python -m tests.audit.buttons [part of parts]   Presses every button, menu and form that a command leads to."""
import asyncio
import json
import logging
import os
import re
import sys
import traceback

from tests.audit import estate as E
from tests.audit.commands import SKIP, plan
from tests.audit.estate import GODFATHER, MEMBER, Estate

import discord
from database import db

TALK = {"valid": "hello estate", "very long": "x" * 4000, "blank": "", "odd": "٣ -1 0 <script>"}
pressed = set()


def parts_of(message):
    return [c for row in message.get("components") or [] for c in row.get("components", [])]


def choice(c):
    kind = c["type"]
    if kind == 3:
        return [c["options"][0]["value"]] if c.get("options") else []
    if kind in (5, 7):
        return [MEMBER]
    if kind == 6:
        return [E.ROLES[3]["id"]]
    if kind == 8:
        return [next(x["id"] for x in E.CHANNELS if x["type"] in (c.get("channel_types") or [0]))]
    return None


def report(where, what, who, errors, seen, d, extra=""):
    line = {"from": where, "press": what, "who": who, "seen": seen}
    real = [e for e in errors if e is not None]
    if real:
        e = getattr(real[0], "original", real[0])
        tb = [f for f in traceback.extract_tb(e.__traceback__) if "bot" + "\\" in f.filename or "/bot/" in f.filename]
        line["error"] = f"{type(e).__name__}: {e}"[:240]
        line["at"] = f"{tb[-1].filename.replace(chr(92), '/').split('/bot/')[-1]}:{tb[-1].lineno}" if tb else "?"
    if d.refused:
        line["refused"] = list(dict.fromkeys(d.refused))[:3]
    if d.pings:
        line["pings"] = d.pings[:1]
    line["did"] = sorted({f"{m} {re.sub(r'[0-9]{15,}', '#', p)}" for m, p, *_ in d.log if not p.startswith(("/interactions", "/webhooks")) and m != "GET"})[:6]
    print(json.dumps(line, ensure_ascii=False), flush=True)


async def reach(estate, command, path):
    """Run the command and press the given controls. Every test starts here, on a message nobody else has pressed."""
    d, (name, options, place) = estate.discord, command
    seen = set(d.messages)
    await estate.command(name, GODFATHER, options, place)
    message = None
    for step in [None, *path]:
        if step is not None:
            seen = set(d.messages)
            c = parts_of(message)[step]
            await estate.press(message, c["custom_id"], GODFATHER, c["type"], choice(c))
        new = [m for key, m in list(d.messages.items()) if m and key == m["id"] and key not in seen and parts_of(m)]
        message = new[-1] if new else message  # a press can also change the message it is on
        if message is None:
            return None
    return message


async def explore(estate, command, path, where, depth):
    d = estate.discord
    message = await reach(estate, command, path)
    for i, c in enumerate(parts_of(message) if message else []):
        if c["type"] not in (2, 3, 5, 6, 7, 8) or c.get("url") or c.get("disabled"):
            continue
        name = c.get("label") or c.get("placeholder") or (c.get("emoji") or {}).get("name") or c["custom_id"]
        kind = (c["custom_id"] if not re.fullmatch(r"[0-9a-f]{32}", c["custom_id"]) else name, message["embeds"][0].get("title", "")[:30] if message["embeds"] else "")
        if kind in pressed:
            continue
        pressed.add(kind)
        deeper = False
        for label, who, bad in (("another member", MEMBER, None), ("godfather", GODFATHER, None), ("discord 500", GODFATHER, "discord"), ("database down", GODFATHER, "database")):
            fresh = await reach(estate, command, path)
            if not fresh or len(parts_of(fresh)) <= i or (who == MEMBER and (fresh.get("flags") or 0) & 64):
                continue  # only the person who used the command sees a private message
            control = parts_of(fresh)[i]

            async def go(call):
                d.refused.clear(), d.pings.clear(), d.log.clear()
                real = db.SessionLocal
                d.fail = (lambda m, p: (500, 0)) if bad == "discord" else None
                if bad == "database":
                    def broken(*a, **k):
                        raise ConnectionError("database is down")
                    db.SessionLocal = broken
                try:
                    return await call
                finally:
                    d.fail, db.SessionLocal = None, real
            before = json.dumps([m for m in d.messages.values() if m and parts_of(m)][-1]["components"]), len(d.messages)
            result = await go(estate.press(fresh, control["custom_id"], who, control["type"], choice(control)))
            report(where, f"{name} [{c['custom_id'][:40]}]", label, *result, d)
            forms = [p["data"] for _, path_, p, _ in d.log if path_.endswith("/callback") and p.get("type") == 9]
            if label == "godfather":
                deeper = (json.dumps([m for m in d.messages.values() if m and parts_of(m)][-1]["components"]), len(d.messages)) != before
            if not forms or ("form", forms[0]["title"], label) in pressed:
                continue
            pressed.add(("form", forms[0]["title"], label))
            for how, text in TALK.items() if label == "godfather" else [("valid", "hello estate")]:
                fresh = await reach(estate, command, path)
                control = parts_of(fresh)[i]
                d.log.clear()
                await estate.press(fresh, control["custom_id"], who, control["type"], choice(control))
                form = next((p["data"] for _, path_, p, _ in d.log if path_.endswith("/callback") and p.get("type") == 9), None)
                if not form:
                    continue
                values = [text[:r["components"][0].get("max_length") or 4000] for r in form["components"]]
                report(where, f"FORM {form['title']} ({how})", label, *await go(estate.submit(form, who, values, fresh)), d)
        if deeper and depth:
            await explore(estate, command, [*path, i], f"{where} > {name}", depth - 1)


async def main(part, parts):
    estate = await Estate().open()
    await estate.ready()
    everything = estate.bot.application_commands + estate.bot.pending_application_commands
    names = sorted({f"{c.name} {s.name}" for c in everything if isinstance(c, discord.SlashCommandGroup) for s in c.subcommands}
                   | {c.name for c in everything if not isinstance(c, discord.SlashCommandGroup)})
    for name in names[part::parts]:
        if name in SKIP:
            continue
        head, _, sub = name.partition(" ")
        top = next(c for c in everything if c.name == head)
        command = next(c for c in top.subcommands if c.name == sub) if sub else top
        # What a command shows can depend on where it is used.
        for place in (None, E.VOICE_CHANNEL):
            await explore(estate, (name, plan(command, "all"), place), [], "/" + name, 3)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(main(*(int(x) for x in (sys.argv[1:3] or (0, 1)))))
