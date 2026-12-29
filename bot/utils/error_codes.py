"""Every error code of the bot, the backend and the pages. The only place where codes are defined.

A code is never reused or renumbered: people and old logs still mention it. Add new ones, and keep retired ones.
After a change run `python bot/utils/error_codes.py`. It writes ERROR_CODES.md and web/frontend/js/error_codes.js.
"""
import json
from dataclasses import dataclass
from pathlib import Path

SEVERITIES = {
    "critical": "Franklin or the website can't run",
    "high": "something people use doesn't work until it is fixed",
    "medium": "one action failed, the rest goes on",
    "low": "nothing is broken, the person can solve it",
}
ALL: dict[str, "Code"] = {}


@dataclass(frozen=True)
class Code:
    id: str
    area: str
    message: str   # shown to people, so no details
    cause: str
    action: str
    severity: str
    unknown: bool  # the area's code for anything unexpected


def _code(id: str, area: str, message: str, cause: str, action: str, severity: str) -> Code:
    if id in ALL:
        raise ValueError(f"{id} is already used")
    ALL[id] = Code(id, area, message, cause, action, severity, unknown=id.endswith("0"))
    return ALL[id]


_LOOK = "Search architect.log for the reference. The lines below it hold the details"

# ── BOT: Franklin ─────────────────────────────────────────────

UNKNOWN = _code("BOT-100", "General", "Something unexpected went wrong.", "An error that no other code covers, often a mistake in the code", _LOOK, "medium")
STILL_BUSY = _code("BOT-101", "General", "Some work did not stop in time.", "A background task ignored the stop signal", "Nothing, if Franklin stopped anyway. Otherwise end the process by hand", "low")

DB_UNKNOWN = _code("BOT-110", "Database", "The database gave an unexpected error.", "The database refused or could not run a request", _LOOK, "high")
DB_DOWN = _code("BOT-111", "Database", "The database can't be reached right now. Please try again in a few minutes.", "The database is off, too busy, or the network between the host and it is down", "Check the database provider's status page and DATABASE_URL on the host", "high")
DB_NOT_READY = _code("BOT-112", "Database", "The database isn't connected yet. Please try again in a minute.", "Franklin is still starting, or could not connect when it started", "Wait a minute. If it stays, look for BOT-111 near the start of the log and restart", "high")
DB_REFUSED = _code("BOT-113", "Database", "This could not be saved.", "The value is too large, already exists, or breaks a rule of the table", _LOOK, "medium")

DISCORD_UNKNOWN = _code("BOT-120", "Discord", "Discord gave an unexpected error.", "Discord answered with an error that has no code of its own here", _LOOK, "medium")
DISCORD_FORBIDDEN = _code("BOT-121", "Discord", "Discord did not allow this. Franklin may miss a permission, or his role is too low.", "A missing permission, a role above Franklin's, or a member who has direct messages closed", "Check Franklin's permissions in that channel and move his role up in Server Settings, Roles", "medium")
DISCORD_GONE = _code("BOT-122", "Discord", "This no longer exists on Discord.", "The message, channel, role or member was deleted or left", "Nothing. If it is a channel or role from the settings, update its ID", "low")
DISCORD_DOWN = _code("BOT-123", "Discord", "Discord is having trouble. Please try again in a few minutes.", "Discord itself failed", "Check discordstatus.com and wait", "medium")
DISCORD_BUSY = _code("BOT-124", "Discord", "Discord asked Franklin to slow down. Please try again in a few minutes.", "Too many requests in a short time, or a shared address that Discord limits", "Wait. If it keeps happening, look for something that repeats in the log", "medium")
DISCORD_INVALID = _code("BOT-125", "Discord", "Discord refused this because a part is too long or not valid.", "Text over a limit, a picture that isn't a web address, or an empty message", "Use shorter text or another picture. " + _LOOK, "medium")
DISCORD_LOST = _code("BOT-126", "Discord", "The connection to Discord was lost.", "The network or Discord dropped the connection", "Nothing, Franklin connects again by himself", "medium")
DISCORD_LATE = _code("BOT-127", "Discord", "This took too long to answer. Please try again.", "Discord waits 3 seconds for an answer, or the other host already gave it", "Try again. If it happens often, the host is overloaded", "low")

PERMISSION_UNKNOWN = _code("BOT-130", "Permissions", "This command was refused.", "A rule of the command said no, without a code of its own", _LOOK, "low")
NOT_ALLOWED = _code("BOT-131", "Permissions", "Your rank is not high enough for this.", "The command is limited to certain staff ranks", "Ask someone with the rank that the message names", "low")
WRONG_CHANNEL = _code("BOT-132", "Permissions", "This command does not work in this channel.", "The command is limited to certain channels", "Use the channel that the message names", "low")
COOLDOWN = _code("BOT-133", "Permissions", "This was used too often. Please wait a moment.", "The command has a waiting time", "Wait and try again", "low")
BOT_MISSING_PERMISSION = _code("BOT-134", "Permissions", "Franklin does not have the permission for this.", "A permission is switched off for Franklin's role", "Switch it on in Server Settings, Roles", "medium")
SERVER_ONLY = _code("BOT-135", "Permissions", "This only works inside the server.", "The command was used in a direct message", "Use it in the server", "low")
ROLE_TOO_LOW = _code("BOT-136", "Permissions", "Franklin's role is too low for this.", "The role to give or take is above Franklin's own role", "Move Franklin's role up in Server Settings, Roles", "medium")

MUSIC_UNKNOWN = _code("BOT-140", "Music and voice", "Something went wrong with the sound.", "An unexpected error while playing or speaking", _LOOK, "medium")
SONG_NOT_FOUND = _code("BOT-141", "Music and voice", "This song could not be found or played. Try another name or link.", "The song is private, blocked or gone, or the music site refused the host", "Try another link. If all songs fail, update yt-dlp or cookies.txt on the host", "medium")
VOICE_FAILED = _code("BOT-142", "Music and voice", "Franklin could not join the voice channel.", "A missing Connect or Speak permission, a full channel, or a network that blocks voice", "Check the channel's permissions, then the voice line near the start of the log", "medium")
NO_SOUND = _code("BOT-143", "Music and voice", "The sound could not be played.", "The song's address could not be reached from the host, or ffmpeg made no sound", "Try again. If all songs are silent, check ffmpeg and the host's network", "medium")
SPEECH_FAILED = _code("BOT-144", "Music and voice", "The text could not be read out.", "The speech service did not answer", "Try again later, or choose another voice", "medium")
VOICE_PARTS_MISSING = _code("BOT-145", "Music and voice", "Voice can't work on this host.", "A library that voice needs is missing", "Install requirements.txt again on the host", "high")
NOT_IN_VOICE = _code("BOT-146", "Music and voice", "The player is not connected to a voice channel.", "It was stopped, or lost its connection", "Start a song again", "low")

FILE_UNKNOWN = _code("BOT-150", "Files", "A file could not be used.", "The disk is full or damaged, or the file is broken", _LOOK, "medium")
FILE_MISSING = _code("BOT-151", "Files", "A file is missing.", "It was moved or deleted, or a program such as ffmpeg isn't installed", "The log names the file. Get it back from the repository", "high")
FILE_DENIED = _code("BOT-152", "Files", "A file can't be opened.", "The host does not allow it, or another program is using it", "Check the file's rights on the host", "high")

NETWORK_UNKNOWN = _code("BOT-160", "Network", "Another website gave an unexpected error.", "The answer could not be used", _LOOK, "medium")
NETWORK_DOWN = _code("BOT-161", "Network", "Another website can't be reached right now.", "The other website is down, or the host has no internet", "Try again later. If everything fails, check the host's internet", "medium")
NETWORK_SLOW = _code("BOT-162", "Network", "This took too long. Please try again.", "The other side did not answer in time", "Try again later", "medium")
NO_ANSWER = _code("BOT-163", "Network", "The service gave no useful answer. Please try again later.", "The service is overloaded, or limits how often it can be asked", "Wait a few minutes", "low")

START_UNKNOWN = _code("BOT-170", "Start", "Franklin could not start or crashed.", "An unexpected error in the main program", _LOOK, "critical")
NO_TOKEN = _code("BOT-171", "Start", "Franklin has no Discord token.", "DISCORD_TOKEN is empty in .env", "Fill it in and restart", "critical")
BAD_TOKEN = _code("BOT-172", "Start", "Discord refused Franklin's token.", "The token was reset, or copied incompletely", "Copy a new token from the Discord Developer Portal to .env and restart", "critical")
NO_SERVER = _code("BOT-173", "Start", "Franklin does not know his server.", "GUILD_ID is empty in .env", "Fill it in and restart", "critical")
PORT_BUSY = _code("BOT-174", "Start", "The website's port is already in use.", "Franklin is already running on this host", "End the other process, then start again", "critical")
PART_NOT_LOADED = _code("BOT-175", "Start", "A part of Franklin could not be loaded.", "A mistake in that part, or a missing package", "The log names the part. Install requirements.txt again, then restart", "high")
WEBSITE_NOT_STARTED = _code("BOT-176", "Start", "The website could not start.", "The port can't be used, or a page file is missing", _LOOK, "high")
NOT_READY = _code("BOT-177", "Start", "Franklin was not ready in time.", "Discord is slow or can't be reached", "Wait: he keeps trying. Check discordstatus.com", "medium")

SETUP_UNKNOWN = _code("BOT-180", "Server setup", "Something on the server isn't set up for this.", "A channel, role or message that Franklin needs could not be used", _LOOK, "medium")
ROLE_NOT_FOUND = _code("BOT-181", "Server setup", "The role for this does not exist.", "It was deleted or renamed", "Create the role that the command needs, or update its ID", "medium")
CHANNEL_NOT_FOUND = _code("BOT-182", "Server setup", "The channel for this can't be found or used.", "It was deleted or renamed, or its ID in .env is wrong", "Create the channel or update its ID", "medium")

# ── API: the backend ──────────────────────────────────────────

API_UNKNOWN = _code("API-200", "General", "Something unexpected went wrong on the server.", "An error that no other code covers", _LOOK, "medium")
API_NOT_FOUND = _code("API-201", "General", "This could not be found.", "The member or address does not exist", "Check the address or the ID", "low")
API_BAD_REQUEST = _code("API-202", "General", "The request was not valid.", "A wrong ID, or a method that this address does not take", "Reload the page and try again", "low")
API_TOO_MANY = _code("API-203", "General", "Too many tries. Please wait a minute.", "More sign-ins or reports in one minute than allowed", "Wait a minute", "low")
API_LOCAL_ONLY = _code("API-204", "General", "This address only works on this computer.", "Sign-in is off for local testing, so other addresses are refused", "Open http://localhost:8000", "low")

API_DB_UNKNOWN = _code("API-210", "Database", "The data could not be loaded.", "The database refused or could not run a request", _LOOK, "high")
API_DB_DOWN = _code("API-211", "Database", "The database can't be reached right now. Please try again in a few minutes.", "The database is off, too busy or can't be reached from the host", "Check the database provider's status page and DATABASE_URL on the host", "high")
API_DB_NOT_READY = _code("API-212", "Database", "The database isn't connected yet. Please try again in a minute.", "Franklin is still starting, or could not connect when he started", "Wait a minute, then look for BOT-111 near the start of the log", "high")
API_DB_SLOW = _code("API-213", "Database", "The data took too long to load. Please try again.", "The database or Discord was too slow", "Try again. If it stays, check the database provider's status page", "medium")

API_DISCORD_UNKNOWN = _code("API-220", "Discord", "Discord gave an unexpected error.", "Discord failed or refused while the page was being made", _LOOK, "medium")
API_STANDBY = _code("API-221", "Discord", "Franklin is not connected on this host right now.", "He is stopped, starting, or on standby because the other host is active", "Start Franklin, or open the website of the active host", "medium")

SIGN_IN_UNKNOWN = _code("API-230", "Sign-in", "The sign-in failed.", "An unexpected step in the sign-in", "Try again. " + _LOOK, "medium")
SIGNED_OUT = _code("API-231", "Sign-in", "You are not signed in.", "The session ended or was never there", "Sign in", "low")
NO_STAFF_ROLE = _code("API-232", "Sign-in", "This Discord account has no staff role.", "The account isn't staff, or another account is signed in at Discord", "Switch account in Discord, or ask for the role", "low")
SIGN_IN_EXPIRED = _code("API-233", "Sign-in", "The sign-in took too long or was opened twice. Please start again.", "The sign-in page was open for too long, or cookies are blocked", "Start again from the sign-in page and allow cookies", "low")
SIGN_IN_CANCELLED = _code("API-234", "Sign-in", "The sign-in was cancelled at Discord.", "Cancel was pressed on Discord's page", "Try again and choose Authorise", "low")
SIGN_IN_DISCORD_DOWN = _code("API-235", "Sign-in", "Discord did not answer the sign-in. Please try again.", "Discord is slow or can't be reached from the host", "Check discordstatus.com and try again", "medium")
SIGN_IN_REFUSED = _code("API-236", "Sign-in", "Discord did not confirm the sign-in.", "The sign-in code was old, or DASHBOARD_CLIENT_SECRET is wrong", "Try again. If it always fails, check the DASHBOARD_ settings on the host", "medium")
SIGN_IN_OFF = _code("API-237", "Sign-in", "Staff sign-in is not set up on this host.", "One of the DASHBOARD_ settings is missing or not valid", "The log names the setting when the website starts. Fill it in and restart", "high")
WRONG_ORIGIN = _code("API-238", "Sign-in", "This request came from another website.", "Another site tried to use the dashboard, or DASHBOARD_BASE_URL is wrong", "Open the dashboard itself. If that fails, check DASHBOARD_BASE_URL", "low")

API_FILE_UNKNOWN = _code("API-240", "Files", "A file could not be read.", "The disk or the file has a problem", _LOOK, "medium")
LOG_NOT_READ = _code("API-241", "Files", "The log could not be read.", "architect.log is missing or locked", "Check the file on the host", "low")

# ── WEB: the pages and the browser ────────────────────────────

WEB_UNKNOWN = _code("WEB-300", "General", "Something unexpected went wrong on this page.", "A mistake in the page's script, or a browser add-on", "Reload the page. The log has a line with the reference", "medium")
PAGE_NOT_FOUND = _code("WEB-301", "General", "This page does not exist.", "A wrong or old address", "Go to /about", "low")
PAGE_FILES_MISSING = _code("WEB-302", "General", "A file of this page is missing.", "The website was copied incompletely", "Get the files back from the repository and restart", "high")

WEB_NETWORK_UNKNOWN = _code("WEB-310", "Network", "The server gave an answer that this page can't read.", "The tunnel or Vercel answered instead of Franklin", "Try again. Check that the tunnel address in vercel.json is right", "medium")
NO_CONNECTION = _code("WEB-311", "Network", "The server can't be reached. Check your internet and try again.", "No internet, or the tunnel or the host is off", "Try again. If other sites work, check the host and the tunnel", "medium")
SIGN_OUT_FAILED = _code("WEB-312", "Network", "You could not be signed out. Please try again.", "The server did not answer the sign-out", "Try again, or close the browser", "medium")


# ── The two files made from this list ─────────────────────────

def as_markdown() -> str:
    lines = ["# Error codes", "", "Made from `bot/utils/error_codes.py`. Don't edit it here: change that file, then run `python bot/utils/error_codes.py`.", "",
             "When something fails, Franklin and the website show a code, a short message and a reference such as `4F7A2C`.",
             "Search `architect.log` for the reference to see what happened. Codes that end in 0 mean something unexpected.", "",
             "A code is never reused or renumbered.", "", "| Severity | Meaning |", "|---|---|", *(f"| {name} | {text} |" for name, text in SEVERITIES.items())]
    kinds = {"BOT": "Franklin", "API": "the backend", "WEB": "the pages and the browser"}
    group = None
    for code in ALL.values():
        if group != (code.id[:3], code.area):
            if not group or group[0] != code.id[:3]:
                lines += ["", f"## {code.id[:3]}: {kinds[code.id[:3]]}"]
            group = (code.id[:3], code.area)
            lines += ["", f"### {code.area}", "", "| Code | Message | Likely cause | What to do | Severity |", "|---|---|---|---|---|"]
        lines.append(f"| `{code.id}` | {code.message} | {code.cause} | {code.action} | {code.severity} |")
    return "\n".join(lines) + "\n"


def as_javascript() -> str:
    """Only what the pages show: the sign-in page explains API codes, the scripts use the WEB ones by name."""
    messages = {code.id: code.message for code in ALL.values() if not code.id.startswith("BOT")}
    names = {name: code.id for name, code in globals().items() if isinstance(code, Code) and code.id.startswith("WEB")}
    return ("// Made from bot/utils/error_codes.py. Don't edit it here: run `python bot/utils/error_codes.py`.\n"
            f"export const MESSAGES = {json.dumps(messages, indent=2)};\n"
            f"export const CODES = {json.dumps(names, indent=2)};\n")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    (root / "ERROR_CODES.md").write_text(as_markdown(), encoding="utf-8", newline="\n")
    (root / "web/frontend/js/error_codes.js").write_text(as_javascript(), encoding="utf-8", newline="\n")
    print(f"{len(ALL)} codes written to ERROR_CODES.md and web/frontend/js/error_codes.js")
