"""Starts the bot: the host runs `python main.py` here, and the program itself is bot/main.py."""
import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    BOT = Path(__file__).resolve().parent / "bot"
    sys.path.insert(0, str(BOT))
    runpy.run_path(str(BOT / "main.py"), run_name="__main__")
