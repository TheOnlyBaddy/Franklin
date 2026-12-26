"""Run: python -m tests.test_console_format"""
import logging

from main import ConsoleFormatter


def render(msg: str, color: bool = False) -> str:
    record = logging.LogRecord("t", logging.INFO, "", 0, msg, (), None)
    return ConsoleFormatter(color).format(record).split("  ", 1)[1]  # drop the time


def test_console_format() -> None:
    assert render("  🗄️  Database       : Connected") == "INFO      Database              Connected"
    assert render("  🗣️   TTS Voice System : Loaded 2") == "INFO      TTS Voice System      Loaded 2"
    # Undecorated library messages must not be reshaped.
    assert render("Ignoring exception: boom") == "INFO      Ignoring exception: boom"
    assert "\033" not in render("  ✅  Database : ok")
    assert "\033" in render("  ✅  Database : ok", color=True)


if __name__ == "__main__":
    test_console_format()
    print("ok")
