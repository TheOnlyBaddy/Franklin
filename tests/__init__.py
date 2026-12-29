"""Puts bot/ on the path, as the root main.py does, so tests can import `config`, `cogs` and the rest."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bot"))
