"""How every log line looks: Franklin, the website and run_local.py. Nothing else formats logs.

The bot's own lines are written as "🎵  Label : detail". In a real local terminal a check turns on its line until it
is done. Everywhere else (HomeDroid, a pipe, architect.log) there is one plain line per result.
"""
import atexit
import logging
import math
import os
import re
import shutil
import sys
import threading
import time
import traceback
import unicodedata
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

INFO, WARNING, ERROR, CRITICAL = logging.INFO, logging.WARNING, logging.ERROR, logging.CRITICAL
API, WEB = "architect.api", "architect.web"  # logger names of the backend and the frontend
TAGS = {API: "API", WEB: "WEB"}              # everything else is BOT


# ── Time ──────────────────────────────────────────────────────

_WINDOWS_ZONES = {"India Standard Time": "IST", "GMT Standard Time": "GMT", "GMT Daylight Time": "BST"}
_LINE_TIME = "%d %b %H:%M:%S"


def _read_zone() -> tuple[tzinfo | None, str]:
    """(zone, problem). None is this machine's own zone. Read after .env is loaded."""
    name = os.getenv("TZ", "").strip().lstrip(":")
    if not name:
        return None, ""
    try:
        return ZoneInfo(name), ""
    except (KeyError, ValueError, OSError):  # an unknown name, or a machine without zone data
        return timezone.utc, f"no time zone data for TZ={name}, so times are in UTC"


def _local(timestamp: float) -> datetime:
    zone, _ = _read_zone()
    return datetime.fromtimestamp(timestamp, zone or timezone.utc).astimezone(zone)


def zone_name(at: datetime) -> str:
    name = _WINDOWS_ZONES.get(at.tzname(), at.tzname() or "")
    offset = at.strftime("%z")
    offset = f"UTC{offset[:3]}:{offset[3:5]}"
    return f"{name} ({offset})" if any(c.isalpha() for c in name) else offset


def read_time(text: str) -> datetime:
    """The time at the start of a line in architect.log, with its zone. Lines carry no year; older ones did."""
    zone, _ = _read_zone()
    if text[:4].isdigit():
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=zone).astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    for year in range(now.year + 1, now.year - 8, -1):  # 8, so that 29 February always finds its year
        try:
            at = datetime.strptime(f"{year} {text}", f"%Y {_LINE_TIME}").replace(tzinfo=zone).astimezone(timezone.utc)
        except ValueError:
            continue
        if at <= now + timedelta(days=1):
            return at
    raise ValueError(f"not a log time: {text}")


# ── Private values ────────────────────────────────────────────

_PRIVATE_SETTING = re.compile(r"TOKEN|SECRET|PASSWORD|API_?KEY|DATABASE_URL|COOKIE|PROXY|WEBHOOK", re.I)
_PRIVATE = [(re.compile(pattern, re.I), put) for pattern, put in (
    (r"\b(?:postgres\w*|mysql|mariadb|sqlite|redis|mongodb)(?:\+\w+)*://\S+", "[database address]"),
    (r"://[^\s/@]+@", "://"),                                                   # user:password@
    (r"(https?://[^\s?#]+)\?[^\s'\"<>)\]]*", r"\1"),                            # query strings
    (r"(/[\w./%-]*)\?[\w.%~\[\]-]+(?:=[^\s'\"<>)\]]*)", r"\1"),
    (r"\b[\w-]{23,30}\.[\w-]{6,7}\.[\w-]{27,}", "[hidden]"),                    # Discord tokens
    (r"\beyJ[\w-]{10,}(?:\.[\w-]+)*", "[hidden]"),                              # signed cookies
    (r"\b(Bearer|Basic|Bot) [\w.~+/=-]{20,}", r"\1 [hidden]"),
    (r"\b((?:\w*_)?(?:password|passwd|pwd|secret|token|api_?key|authorization|cookie))(['\"]?\s*[=:]\s*['\"]?)[^\s'\",;&]{4,}", r"\1\2[hidden]"),
    (r"\b(code|state)=[^\s'\",;&]{8,}", r"\1=[hidden]"),
    (r"\b(?!127\.0\.0\.1\b|0\.0\.0\.0\b)(?:\d{1,3}\.){3}\d{1,3}\b", "[address]"),
    (r"(?<![\w:])(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}(?![\w:])", "[address]"),
    (r"(?<![\w:])(?:[0-9a-f]{1,4}:){1,6}(?::[0-9a-f]{1,4}){1,6}(?![\w:])", "[address]"),
)]


def _private_values() -> list[str]:
    values = {v.strip() for name, v in os.environ.items() if _PRIVATE_SETTING.search(name) and len(v.strip()) >= 8}
    return sorted(values, key=len, reverse=True)


def clean(text: str, values=()) -> str:
    """Hide passwords, tokens, cookies, sign-in codes, query strings, connection strings and IP addresses."""
    for value in values:
        text = text.replace(value, "[hidden]")
    for pattern, put in _PRIVATE:
        text = pattern.sub(put, text)
    return text


# ── Lines ─────────────────────────────────────────────────────

class EstateFormatter(logging.Formatter):
    """`time  mark  label  detail` lines.

    The console gets a short error summary; architect.log (for_file) gets the level,
    the logger name on warnings and errors, and the full traceback.
    """

    EMOJI_PREFIX = re.compile("^[\\s\u200d\ufe0f\u2300-\u23ff\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]+")
    _LABEL = re.compile(r"^([A-Z][\w&/ -]{1,22}?)\s*:\s+(?=\S)")
    _TAG = re.compile(r"^\[([A-Z][A-Z ]+)\]\s+(?=\S)")
    _SOURCES = {"architect": "Bot", "tts": "TTS", "youtube": "YouTube", "automod": "AutoMod", "api": "Backend", "web": "Frontend"}
    _COLORS = {"WARNING": "33", "ERROR": "31", "CRITICAL": "1;31"}
    _ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the repo root, so web/ counts as ours

    def __init__(self, color: bool = False, for_file: bool = False, has_file: bool = True) -> None:
        super().__init__()
        self._color = color
        self._for_file = for_file
        self._has_file = has_file  # without architect.log the console itself needs the full traceback
        self._values = _private_values()

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return _local(record.created).strftime(_LINE_TIME)

    def format(self, record: logging.LogRecord) -> str:
        raw = record.getMessage()
        msg = self.EMOJI_PREFIX.sub("", raw)
        icon = (raw[:len(raw) - len(msg)].split() or [""])[0]
        if mark := getattr(record, "mark", None):  # a finished check or a heading: the text is already complete
            icon, msg = mark, raw
        else:
            # "Label : detail" counts only on the bot's own decorated lines, else "Error: x" would match.
            if msg != raw and (found := self._LABEL.match(msg)):
                label, msg = found[1], msg[found.end():]
            elif found := self._TAG.match(msg):
                label, msg = found[1].title(), msg[found.end():]
            else:
                label = self._source(record.name)
            msg = f"{label:<21} {msg}"
        if record.levelno >= ERROR:
            icon = "❌"
        elif record.levelno >= WARNING and icon != "❌":
            icon = "⚠️"
        from utils import errors  # late, because it needs the database and Discord packages
        errors.mark(record)
        if record.code:  # the code stands between the mark and the label
            msg = f"{record.code.id} {msg}"
        ref = f" · ref {record.ref}" if record.code and record.ref else ""
        icon = icon or "·"
        icon += " " * (3 - _width(icon))
        first, _, rest = msg.partition("\n")
        time = self.formatTime(record)
        # record.exc_text is never written: it is shared, so the short console version would reach the file.
        exc = record.exc_info if record.exc_info and record.exc_info[1] else None

        if self._for_file:
            first += ref
            if record.levelno >= WARNING:
                first += f"  [{record.name}]"
            extra = [rest] if rest else []
            if exc:
                extra.append(self.formatException(exc))
            if record.stack_info:
                extra.append(self.formatStack(record.stack_info))
            return clean("\n".join([f"{time}  {record.levelname:<8}  {icon} {first}", *extra]), self._values)

        extra = []
        if record.levelno >= ERROR:
            first, _, reason = first.partition(" — ")
            extra += [reason] if reason else []
        if exc and self._has_file:
            extra += self._summarize(exc[1], msg)
        full = [self.formatException(exc)] if exc and not self._has_file else []
        if record.levelno < WARNING or rest and not self._has_file:
            first = msg
        elif self._has_file and (rest or exc):
            extra.append("Full details in architect.log")
        head, newline, more = first.partition("\n")
        first = head + ref + newline + more
        tag = f"{TAGS.get(record.name, 'BOT')}  " if _box else ""
        color = self._COLORS.get(record.levelname)
        lines = clean("\n".join([first, *(f"{'':17}{' ' * len(tag)}↳ {line}" for line in extra), *full]), self._values)
        if self._color:
            time = f"\033[36m{time}\033[0m"
            lines = f"\033[{color}m{lines}\033[0m" if color else lines
        return f"{time}  {tag}{icon} {lines}"

    def _source(self, logger_name: str) -> str:
        parts = logger_name.split(".")
        name = parts[1] if parts[0] == "architect" and len(parts) > 1 else parts[0]
        return self._SOURCES.get(name, name.replace("_", " ").title())

    def _summarize(self, err: BaseException, message: str) -> list[str]:
        reason = str(err).partition("\n")[0][:200]
        lines = [type(err).__name__ + (f": {reason}" if reason and reason not in message else "")]
        frames = traceback.extract_tb(err.__traceback__)
        ours = [f for f in frames if f.filename.startswith(self._ROOT) and "site-packages" not in f.filename]
        if frames:
            at = (ours or frames)[-1]
            path = os.path.relpath(at.filename, self._ROOT) if ours else os.path.basename(at.filename)
            lines.append(f"at {path.replace(os.sep, '/')}, line {at.lineno}, in {at.name}")
        return lines


def _width(text: str) -> int:
    """How many columns a terminal uses for this text."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in re.sub("\033\\[[0-9;]*m", "", text) if c != "\u200d")


# ── The terminal ──────────────────────────────────────────────

def is_live() -> bool:
    # HomeDroid's log viewer prints terminal codes as literal text, so only a real local terminal gets them.
    from database.failover import get_instance_info

    return get_instance_info()[0] == "local" and "NO_COLOR" not in os.environ and sys.stderr.isatty() and sys.stdout.isatty()


_TURNS = "|/-\\"


class Screen(logging.StreamHandler):
    """The console. Keeps the turning line below everything else, and the status box up to date while it is in view."""

    def __init__(self) -> None:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")  # an emoji must never stop the bot
        super().__init__(sys.stderr)
        self.live = is_live()
        self.text = ""           # what the turning line says
        self._drawn = False      # it is on the screen now
        self._mid_line = False   # someone's print() has not ended its line yet
        self._below_box = None   # rows printed since the box, None when its place is not known
        self._size = None
        if self.live:
            if sys.platform == "win32":
                os.system("")  # makes an older Windows console understand terminal codes
            sys.stdout, sys.stderr = _Shared(self, sys.stdout), _Shared(self, sys.stderr)
            atexit.register(self.turn, "")
            threading.Thread(target=self._keep_turning, daemon=True).start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.write(self.format(record) + "\n")
        except Exception:
            self.handleError(record)

    def write(self, text: str) -> None:
        with self.lock:
            self._erase()
            self.stream.write(text)
            if self._below_box is not None:
                columns = shutil.get_terminal_size().columns
                self._below_box += sum(max(1, math.ceil(_width(line) / columns)) for line in text.splitlines())
            self._draw()
            self.stream.flush()

    def turn(self, text: str) -> None:
        """Show this text on the turning line, "" for none. Does nothing outside a live terminal."""
        if self.live:
            with self.lock:
                self.text = text
                self._erase()
                self._draw()
                self.stream.flush()

    def _keep_turning(self) -> None:
        while True:
            time.sleep(0.12)
            if self.text:
                self.turn(self.text)

    def _erase(self) -> None:
        if self._drawn:
            self.stream.write("\r\033[2K")
            self._drawn = False

    def _draw(self) -> None:
        if self.text and not self._mid_line:
            line = f"{_local(time.time()).strftime(_LINE_TIME)}  [{_TURNS[int(time.time() * 8) % 4]}] "
            room = shutil.get_terminal_size().columns - 2
            for char in self.text:
                if _width(line + char) > room:  # a wrapped line could not be erased
                    break
                line += char
            self.stream.write(line)
            self._drawn = True

    def show_box(self) -> None:
        with self.lock:
            rows, size = _box_rows(self.live), shutil.get_terminal_size()
            up = None if self._below_box is None else self._below_box + len(rows)
            if up is not None and up < size.lines and size == self._size:
                self._erase()
                self.stream.write(f"\0337\033[{up}A\r" + "\n".join("\033[2K" + row for row in rows) + "\0338")
                self._draw()
                self.stream.flush()
            elif self.live or self._size is None:  # out of view, so a new one. Outside a live terminal only the first.
                self._below_box = None
                self.write("\n".join(rows) + "\n")
                self._below_box, self._size = 0 if self.live else None, size


class _Shared:
    """Stands in for sys.stdout and sys.stderr, so a print() does not land in the middle of the turning line."""

    def __init__(self, screen: Screen, stream) -> None:
        self._screen, self._stream = screen, stream

    def write(self, text: str) -> int:
        with self._screen.lock:
            self._screen._erase()
            self._screen._mid_line = not text.endswith("\n")
            self._screen._below_box = None
            return self._stream.write(text)

    def __getattr__(self, name: str):
        return getattr(self._stream, name)


_screen: Screen | None = None


def screen() -> Screen:
    """The one console handler of this process."""
    global _screen
    if _screen is None:
        _screen = Screen()
    return _screen


# ── Checks and headings ───────────────────────────────────────

_WAITING = object()
_steps: dict[str, object] = {}   # started checks, in the order their results are shown
_notes: dict[str, str] = {}
_late: set[str] = set()         # still busy at release(), so nothing waits for them any more
_steps_lock = threading.RLock()


def heading(mark: str, text: str, logger: str = "architect") -> None:
    logging.getLogger(logger).info("%s", text, extra={"mark": mark})


def done(text: str, logger: str = "architect") -> None:
    heading("[✔]", text, logger)


def failed(text: str, reason, logger: str = "architect", level: int = ERROR, exc_info=None, code=None) -> None:
    """Without a code the log format chooses one, from the error that is being handled."""
    extra = {"mark": "❌" if level >= ERROR else "⚠️"} | ({"code": code} if code else {})
    logging.getLogger(logger).log(level, "%s — %s", text, reason, exc_info=exc_info, extra=extra)


def start(*names: str) -> None:
    """Begin checks that may end in any order. Their results are shown in this one."""
    with _steps_lock:
        _late.difference_update(names)
        _steps.update(dict.fromkeys(names, _WAITING))
        _turn()


def retry(name: str, note: str) -> None:
    with _steps_lock:
        _notes[name] = note
        _turn()


def finish(name: str, detail: str = "", level: int = INFO, code=None) -> None:
    """End a check. A good result may wait for the checks before it, a problem is shown at once."""
    with _steps_lock:
        _notes.pop(name, None)
        if level >= WARNING:
            _steps.pop(name, None)
            failed(name, detail, level=level, code=code)
        else:
            _steps[name] = f"{name} · {detail}" if detail else name
        _show_finished()


def release() -> None:
    """Show every finished check now, also when one before it is still busy."""
    with _steps_lock:
        _late.update(name for name, result in _steps.items() if result is _WAITING)
        _show_finished()


def forget() -> None:
    with _steps_lock:
        _steps.clear()
        _late.clear()
        _turn()


def _show_finished() -> None:
    for name, result in list(_steps.items()):
        if result is not _WAITING:
            done(_steps.pop(name))
        elif name not in _late:
            break
    _turn()


def _turn() -> None:
    if _screen:
        waiting = [n + (f" ({_notes[n]})" if n in _notes else "") for n, result in _steps.items() if result is _WAITING]
        _screen.turn("   [ ] ".join(waiting))


def progress(text: str) -> None:
    """Put a progress bar on the turning line. "" gives the line back to the checks."""
    if _screen and text:
        _screen.turn(text)
    else:
        _turn()


def bar(count: int, total: int, width: int = 20) -> str:
    full = width * count // total if total else width
    return f"{'█' * full}{'░' * (width - full)} {count}/{total}"


def header(title: str) -> None:
    """The first block of a run: which machine, the full date and the time zone."""
    from database.failover import get_instance_display

    now = _local(time.time())
    heading("🐶", title)
    host_emoji, host = get_instance_display()
    heading(host_emoji.strip(), f"Host   {host}")
    heading("📅", f"Date   {now:%A}, {now.day} {now:%B %Y}")
    heading("🕒", f"Times  {zone_name(now)}")
    if problem := _read_zone()[1]:
        logging.getLogger("architect").warning(f"⚠️ Times : {problem[0].upper()}{problem[1:]}")


# ── Status box (run_local.py) ─────────────────────────────────

_box: dict = {}
_STATES = {"ready": ("●", "32"), "starting": ("○", "33"), "standby": ("○", "33"), "down": ("✖", "31")}


def open_box(bot: str, *notes: str) -> None:
    _box.update(parts={"Bot": bot, "Back": "starting", "Front": "starting"}, notes=notes)
    screen().show_box()


def status(part: str, state: str) -> None:
    """Change one indicator. Without a box this does nothing."""
    if _box and _box["parts"].get(part) not in (None, state):
        _box["parts"][part] = state
        screen().show_box()


def _box_rows(color: bool) -> list[str]:
    rows = [("THE RICHMEN'S ESTATE · local", "1")]
    for part, state in _box["parts"].items():
        sign, shade = _STATES.get(state, ("–", "2"))
        rows.append((f"{part:<6} {sign} {state}", shade))
    rows += [(note, "0") for note in _box["notes"]]
    lines = [f"\033[{shade}m{text:<44}\033[0m" if color else f"{text:<44}" for text, shade in rows]
    return ["╭" + "─" * 46 + "╮", *(f"│ {line} │" for line in lines), "╰" + "─" * 46 + "╯"]
