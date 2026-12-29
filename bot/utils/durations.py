# ============================================================
#  THE ARCHITECT BOT — utils/durations.py
#  Reads times that members type, such as 10m, 2h or 7d
# ============================================================

import re
from datetime import timedelta

UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


def parse_duration(text: str | None, units: str = "smhd", longest: timedelta = timedelta(days=365)) -> timedelta | None:
    """None: not a time, zero, or longer than allowed."""
    match = re.fullmatch(rf"([0-9]{{1,6}})\s*([{units}])", (text or "").strip().lower())
    if not match:
        return None
    delta = timedelta(**{UNITS[match[2]]: int(match[1])})
    return delta if timedelta(0) < delta <= longest else None
