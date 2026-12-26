"""Run: python -m tests.test_console_format"""
import logging
import sys

from main import EstateFormatter


def make_record(msg: str, level: int = logging.INFO, exc_info=None) -> logging.LogRecord:
    return logging.LogRecord("architect.t", level, "", 0, msg, (), exc_info)


def render(msg: str, color: bool = False) -> str:
    return EstateFormatter(color).format(make_record(msg)).split("  ", 1)[1]  # drop the time


def test_console_format() -> None:
    assert render("  🗄️  Database       : Connected") == "INFO      Database              Connected"
    assert render("  🗣️   TTS Voice System : Loaded 2") == "INFO      TTS Voice System      Loaded 2"
    assert render("✅ [ACTION] Joined") == "INFO      Action                Joined"
    # Plain messages keep their text and are labelled with the logger they came from.
    assert render("Ignoring exception: boom") == "INFO      T                     Ignoring exception: boom"
    source = EstateFormatter()._source
    assert [source(n) for n in ("architect", "architect.tts", "discord.voice.state")] == ["Bot", "TTS", "Discord"]
    assert "\033" not in render("  ✅  Database : ok")
    assert "\033" in render("  ✅  Database : ok", color=True)


def test_errors_are_short_on_console_and_full_in_file() -> None:
    try:
        raise ValueError("bad value")
    except ValueError:
        record = make_record("  ❌  News Feed : Failed", logging.ERROR, sys.exc_info())
    # Same order as the real handlers: the console must not shorten the file's traceback.
    console = EstateFormatter().format(record)
    full = EstateFormatter(for_file=True).format(record)
    assert "ValueError: bad value" in console
    assert "at tests/test_console_format.py, line" in console
    assert "Traceback" not in console
    assert "Traceback (most recent call last)" in full and "[architect.t]" in full


if __name__ == "__main__":
    test_console_format()
    test_errors_are_short_on_console_and_full_in_file()
    print("ok")
