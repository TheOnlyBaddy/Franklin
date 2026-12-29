"""Run: python -m tests.test_console_format"""
import io
import logging
import os
import re
import sys
import types
from datetime import datetime
from unittest.mock import patch

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"  # tests must never touch the real database

import main as program
from main import EstateFormatter
from utils import console

FAKE_TOKEN = "MTIzNDU2Nzg5MDEyMzQ1Njc4.GabcDE.fake-part_with-dashes_and-letters0"
TIME = re.compile(r"\d\d (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d\d:\d\d:\d\d  ")


def make_record(msg: str, level: int = logging.INFO, exc_info=None) -> logging.LogRecord:
    return logging.LogRecord("architect.t", level, "", 0, msg, (), exc_info)


def render(msg: str, level: int = logging.INFO, color: bool = False) -> str:
    return EstateFormatter(color).format(make_record(msg, level)).split("  ", 1)[1]  # drop the time


REF = re.compile(r" · ref [0-9A-F]{6}")  # different each time


class Output:
    """Collects what the console and architect.log would get."""

    def __enter__(self):
        self.console, self.file = io.StringIO(), io.StringIO()
        self.log = logging.getLogger("architect")
        self.handlers = [logging.StreamHandler(self.console), logging.StreamHandler(self.file)]
        for handler, formatter in zip(self.handlers, (EstateFormatter(), EstateFormatter(for_file=True))):
            handler.setFormatter(formatter)
            self.log.addHandler(handler)
        self.before = self.log.level, self.log.propagate
        self.log.setLevel(logging.INFO)
        self.log.propagate = False
        return self

    def __exit__(self, *_):
        for handler in self.handlers:
            self.log.removeHandler(handler)
        self.log.setLevel(self.before[0])
        self.log.propagate = self.before[1]
        console.forget()

    def lines(self) -> list[str]:
        """The console lines without their time."""
        return [REF.sub("", TIME.sub("", line)) for line in self.console.getvalue().splitlines()]


def test_console_format() -> None:
    assert render("  🗄️  Database       : Connected") == "🗄️  Database              Connected"
    assert render("  🗣️   TTS Voice System : Loaded 2") == "🗣️  TTS Voice System      Loaded 2"
    assert render("🔨 [MODERATION] x warned y") == "🔨  Moderation            x warned y"
    # Plain messages keep their text and are labelled with the logger they came from.
    assert render("Ignoring exception: boom") == "·   T                     Ignoring exception: boom"
    assert render("  🌐  Website : slow", logging.WARNING).startswith("⚠️")
    assert REF.sub("", render("  🌐  Command Failed : /x by @y — no reply", logging.ERROR)).splitlines() == ["❌  BOT-100 Command Failed        /x by @y", " " * 17 + "↳ no reply"]
    source = EstateFormatter()._source
    assert [source(n) for n in ("architect", "architect.tts", "discord.voice.state")] == ["Bot", "TTS", "Discord"]
    assert "\033" not in render("  ✅  Database : ok")
    assert "\033" in render("  ✅  Database : ok", color=True) + EstateFormatter(True).format(make_record("x"))


def test_errors_are_short_on_console_and_full_in_file() -> None:
    try:
        raise ValueError("bad value")
    except ValueError:
        record = make_record("  ❌  News Feed : Failed", logging.ERROR, sys.exc_info())
    # Same order as the real handlers: the console must not shorten the file's traceback.
    short = EstateFormatter().format(record)
    full = EstateFormatter(for_file=True).format(record)
    assert "ValueError: bad value" in short
    assert "at tests/test_console_format.py, line" in short
    assert "Traceback" not in short
    assert "Traceback (most recent call last)" in full and "[architect.t]" in full
    assert "Traceback (most recent call last)" in EstateFormatter(has_file=False).format(record)  # website only has no file


def test_header() -> None:
    at = datetime(2026, 12, 29, 15, 16, 12, tzinfo=console.timezone.utc).timestamp()
    india = console.timezone(console.timedelta(hours=5, minutes=30), "India Standard Time")
    for zone, name in ((india, "IST (UTC+05:30)"), (console.timezone(console.timedelta(0), "GMT Standard Time"), "GMT (UTC+00:00)"),
                       (console.timezone(console.timedelta(hours=1), "BST"), "BST (UTC+01:00)")):
        with Output() as out, patch.object(console, "_read_zone", lambda: (zone, "")), patch.object(console.time, "time", lambda: at):
            console.header("FRANKLIN is waking up…")
        lines = out.lines()
        assert lines[0] == "🐶  FRANKLIN is waking up…" and "Host   " in lines[1]
        assert lines[2].endswith("Date   Tuesday, 29 December 2026") and lines[3] == f"🕒  Times  {name}", lines
    with patch.object(console, "_read_zone", lambda: (india, "")):
        assert console._local(at).strftime(console._LINE_TIME) == "29 Dec 20:46:12"

    # No zone data: UTC, and it says so.
    with Output() as out, patch.dict(os.environ, {"TZ": "No/Such_Zone"}):
        console.header("x")
    assert "UTC (UTC+00:00)" in out.console.getvalue() and "No time zone data for TZ=No/Such_Zone" in out.console.getvalue()


def test_plain_output() -> None:
    """Not a terminal: one line per check, in the fixed order, without terminal codes."""
    with Output() as out:
        console.start("Voice network", "Database", "Web server")
        console.finish("Web server", "port 8000")
        console.retry("Database", "attempt 2 of 5")
        console.finish("Database")
        assert out.lines() == []  # the voice network comes first
        console.finish("Voice network")
        console.start("Discord", "Slow")
        console.finish("Discord", "no reply", logging.ERROR)
        console.release()
        console.start("After")
        console.finish("After")  # "Slow" is still busy, and holds nothing back any more
    assert out.lines() == ["[✔] Voice network", "[✔] Database", "[✔] Web server · port 8000", "❌  BOT-100 Discord", " " * 17 + "↳ no reply", "[✔] After"]
    for text in (out.console.getvalue(), out.file.getvalue()):
        assert "\033" not in text and "\r" not in text
        assert all(TIME.match(line) for line in text.splitlines() if "↳" not in line), text


def test_live_output() -> None:
    class Terminal(io.StringIO):
        def isatty(self):
            return True
    terminal = Terminal()
    with (patch.object(sys, "stderr", terminal), patch.object(sys, "stdout", terminal), patch.object(console, "_screen", None), patch.dict(console._box),
          patch.dict(os.environ, {"INSTANCE_NAME": "local"}), patch.object(console.threading, "Thread"), patch.object(console.atexit, "register"),
          patch.object(console.os, "system"), patch.object(console.shutil, "get_terminal_size", lambda: os.terminal_size((80, 24)))):
        os.environ.pop("NO_COLOR", None)
        screen = console.screen()
        assert screen.live
        screen.turn("Database")
        screen.write("other line\n")
        text = terminal.getvalue()
        # Gone before the other line, and back below it.
        assert text.index("Database") < text.index("\r\033[2Kother line\n") < text.rindex("Database")
        screen.turn("x" * 200)
        assert len(terminal.getvalue().rpartition("\033[2K")[2]) < 80
        screen.turn("")
        assert terminal.getvalue().endswith("\r\033[2K")

        console.open_box("starting", "note")
        screen.write("one\ntwo\n")
        console.status("Bot", "ready")
        rows = len(console._box_rows(False))
        assert f"\0337\033[{rows + 2}A\r" in terminal.getvalue() and terminal.getvalue().endswith("\0338")
        size = len(terminal.getvalue())
        sys.stdout.write("someone else\n")  # the place of the box is no longer certain, so a new one is drawn
        console.status("Bot", "down")
        assert "\0337" not in terminal.getvalue()[size:] and "down" in terminal.getvalue()[size:]
        screen.write("line\n" * 40)
        size = len(terminal.getvalue())
        console.status("Bot", "ready")  # scrolled out of view
        assert "\0337" not in terminal.getvalue()[size:]


def test_nothing_private() -> None:
    private = {
        FAKE_TOKEN: f"login with {FAKE_TOKEN} failed",
        "hunter22": "password=hunter22 and more",
        "s3cret-pw": "cannot reach postgresql+asyncpg://admin:s3cret-pw@db.example:5432/postgres",
        "abc123def456": "GET https://site.example/staff/callback?code=abc123def456&state=xyz",
        "zzz999": "opened /signin?error=zzz999",
        "203.0.113.7": "connection to 203.0.113.7 lost",
        "2001:db8": "connection to 2001:db8::ff00:42:8329 lost",
        "eyJwdXJwb3NlIjoic2Vzc2lvbiJ9": "cookie eyJwdXJwb3NlIjoic2Vzc2lvbiJ9.0123456789abcdef",
        "plain-value-of-a-setting": "it said plain-value-of-a-setting",
    }
    with patch.dict(os.environ, {"DASHBOARD_CLIENT_SECRET": "plain-value-of-a-setting"}):
        for secret, message in private.items():
            try:
                raise RuntimeError(message)
            except RuntimeError:
                record = make_record(message, logging.ERROR, sys.exc_info())
            for formatter in (EstateFormatter(), EstateFormatter(for_file=True), EstateFormatter(has_file=False)):
                assert secret not in formatter.format(record), (secret, formatter.format(record))
    for harmless in ("Shard closed with 4006 at 20:46:12", "Missing Permissions (error code: 50013)", "What is this? Ok", "Running on 127.0.0.1",
                     "DISCORD_TOKEN is not set in .env", "/play by @some_one in #the-deck", "version 2.8.1", "Now playing: AC/DC?"):
        assert console.clean(harmless) == harmless, console.clean(harmless)


def test_failing_cog() -> None:
    def setup(bot):
        bot.cogs["Good"] = 1

    def broken(bot):
        raise RuntimeError("no such table")
    modules = {"cogs.good": types.SimpleNamespace(setup=setup), "cogs.broken": types.SimpleNamespace(setup=broken), "cogs.last": types.SimpleNamespace(setup=lambda bot: None)}
    bot = types.SimpleNamespace(cogs={})
    with (Output() as out, patch.object(program, "COGS", list(modules)), patch.object(program, "COG_LABELS", {"cogs.good": ("⚔️ ", "Good"), "cogs.broken": ("🎵", "Broken")}),
          patch.object(program.importlib, "import_module", modules.__getitem__)):
        assert program.load_cogs(bot) == (["cogs.good", "cogs.last"], ["cogs.broken"])
    lines = out.lines()
    assert lines[:4] == ["📦  Loading cogs", "[✔] ⚔️ Good", "❌  BOT-175 🎵 Broken", " " * 17 + "↳ no such table"], lines
    assert "[✔] 🧩 cogs.last" in lines and lines[-2].endswith("2/3 cogs loaded") and lines[-1].endswith("1 failed: cogs.broken"), lines
    assert "Traceback" in out.file.getvalue()
    with Output() as out, patch.object(program, "COGS", ["cogs.good"] * 33), patch.object(program.importlib, "import_module", modules.__getitem__):
        program.load_cogs(types.SimpleNamespace(cogs={}))
    assert out.lines()[-1].endswith("33/33 cogs loaded")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok ", name)
