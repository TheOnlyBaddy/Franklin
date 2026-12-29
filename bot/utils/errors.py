"""Gives every error a code, a reference and one log line. The codes themselves are in error_codes.py."""
import asyncio
import logging
import re
import secrets
import socket
import sys
import traceback
import urllib.error
from dataclasses import dataclass
from pathlib import Path

import aiohttp
import discord
from discord.ext import commands, tasks
from sqlalchemy.exc import DataError, IntegrityError, InterfaceError, OperationalError, SQLAlchemyError, TimeoutError as PoolTimeout

from utils import error_codes as c

# (Franklin's code, the backend's code)
_BOTH = {
    c.UNKNOWN: c.API_UNKNOWN, c.DB_UNKNOWN: c.API_DB_UNKNOWN, c.DB_DOWN: c.API_DB_DOWN, c.DB_NOT_READY: c.API_DB_NOT_READY,
    c.DB_REFUSED: c.API_DB_UNKNOWN, c.NETWORK_SLOW: c.API_DB_SLOW, c.FILE_UNKNOWN: c.API_FILE_UNKNOWN, c.FILE_MISSING: c.API_FILE_UNKNOWN,
    c.FILE_DENIED: c.API_FILE_UNKNOWN,
}
# What an unexpected error counts as, by the logger that reports it.
_AREAS = [(re.compile(pattern), code) for pattern, code in (
    (r"architect\.(tts|music|radio)|voice|player|opus", c.MUSIC_UNKNOWN),
    (r"sqlalchemy|asyncpg|aiosqlite", c.DB_UNKNOWN),
    (r"^discord", c.DISCORD_UNKNOWN),
    (r"^(aiohttp|yt_dlp|urllib3|charset_normalizer)", c.NETWORK_UNKNOWN),
)]
_LATE = (10062, 40060)  # unknown interaction, already answered
_DATABASE_PACKAGES = re.compile(r"[\\/](sqlalchemy|asyncpg|aiosqlite)[\\/]")


def _from_database(error: BaseException) -> bool:
    """A lost connection arrives as a plain OSError or TimeoutError, so look at who raised it."""
    trace = error.__traceback__
    while trace:
        if _DATABASE_PACKAGES.search(trace.tb_frame.f_code.co_filename):
            return True
        trace = trace.tb_next
    return False


def _code_of(error: BaseException) -> c.Code | None:
    from database.db import NotReady
    if isinstance(error, NotReady):
        return c.DB_NOT_READY
    if isinstance(error, SQLAlchemyError):
        if isinstance(error, (OperationalError, InterfaceError, PoolTimeout)) or getattr(error, "connection_invalidated", False):
            return c.DB_DOWN
        return c.DB_REFUSED if isinstance(error, (IntegrityError, DataError)) else c.DB_UNKNOWN
    if _from_database(error):
        return c.DB_DOWN if isinstance(error, (OSError, TimeoutError, asyncio.TimeoutError)) else c.DB_UNKNOWN

    if isinstance(error, discord.LoginFailure):
        return c.BAD_TOKEN
    if isinstance(error, discord.HTTPException):
        if error.code in _LATE:
            return c.DISCORD_LATE
        return {403: c.DISCORD_FORBIDDEN, 404: c.DISCORD_GONE, 429: c.DISCORD_BUSY, 400: c.DISCORD_INVALID}.get(
            error.status, c.DISCORD_DOWN if error.status >= 500 else c.DISCORD_UNKNOWN)
    if isinstance(error, (discord.ConnectionClosed, discord.GatewayNotFound)):
        return c.DISCORD_LOST
    if isinstance(error, commands.CommandOnCooldown):
        return c.COOLDOWN
    if isinstance(error, (commands.BotMissingPermissions, commands.BotMissingRole, commands.BotMissingAnyRole)):
        return c.BOT_MISSING_PERMISSION
    if isinstance(error, commands.NoPrivateMessage):
        return c.SERVER_ONLY
    if isinstance(error, (discord.CheckFailure, commands.CheckFailure)):
        return c.NOT_ALLOWED
    if isinstance(error, discord.DiscordException):
        return c.DISCORD_UNKNOWN

    if type(error).__module__.startswith("yt_dlp"):
        return c.SONG_NOT_FOUND
    if type(error).__module__.startswith("edge_tts"):
        return c.SPEECH_FAILED
    if isinstance(error, (TimeoutError, asyncio.TimeoutError)):
        return c.NETWORK_SLOW
    if isinstance(error, (aiohttp.ClientError, ConnectionError, socket.gaierror, urllib.error.URLError)):
        return c.NETWORK_DOWN
    if isinstance(error, FileNotFoundError):
        return c.FILE_MISSING
    if isinstance(error, PermissionError):
        return c.FILE_DENIED
    if isinstance(error, OSError):
        return c.FILE_UNKNOWN
    return None


def classify(error: BaseException | None, logger: str = "architect") -> c.Code:
    """The code for an error. The logger tells which part it happened in."""
    if logger == "architect.web":
        return c.WEB_UNKNOWN
    error = getattr(error, "original", None) or error  # py-cord wraps what a command raised
    code = _code_of(error) if error else None
    if code is None:
        code = next((area for pattern, area in _AREAS if pattern.search(logger)), c.UNKNOWN)
    if logger == "architect.api":
        return _BOTH.get(code, c.API_DISCORD_UNKNOWN if code.area == "Discord" else c.API_UNKNOWN)
    return code


def new_reference() -> str:
    return secrets.token_hex(3).upper()


@dataclass(frozen=True)
class Problem:
    """One error that a person sees. The log line has the same code and reference."""
    code: c.Code
    reference: str

    @property
    def text(self) -> str:
        return f"❌ {self.code.message}\n-# Code `{self.code.id}` · Reference `{self.reference}`"

    @property
    def short(self) -> str:
        """For a line in a longer message."""
        return f"{self.code.message} (Code `{self.code.id}` · Reference `{self.reference}`)"

    @property
    def plain(self) -> str:
        return f"{self.code.message}\nCode {self.code.id} · Reference {self.reference}\n"

    @property
    def footer(self) -> str:
        return f"Code {self.code.id} · Reference {self.reference}"

    @property
    def extra(self) -> dict:
        return {"code": self.code, "ref": self.reference}

    def embed(self) -> discord.Embed:
        return discord.Embed(title="Something Went Wrong", description=self.code.message, colour=0xE74C3C).set_footer(text=self.footer)


def problem(error: BaseException | None = None, code: c.Code | None = None, logger: str = "architect") -> Problem:
    return Problem(code or classify(error, logger), new_reference())


def report(what: str, error: BaseException | None = None, code: c.Code | None = None, logger: str = "architect") -> Problem:
    """Write an error to the log, with all its details. Answer the person with the result's .text, which has none of them."""
    found = problem(error, code, logger)
    logging.getLogger(logger).error("%s", f"  ❌  {what}" + (f" — {error}" if error else ""), exc_info=error, extra=found.extra)
    return found


def place(error: BaseException) -> str:
    """What broke and where, for errors whose text could hold a secret."""
    frames = traceback.extract_tb(error.__traceback__)
    ours = [f for f in frames if "site-packages" not in f.filename and re.search(r"[\\/](bot|web)[\\/]", f.filename)]
    at = f" at {Path(ours[-1].filename).name}, line {ours[-1].lineno}" if ours else ""
    return f"({type(error).__name__}{at})"


def mark(record: logging.LogRecord) -> None:
    """Used by the log format: gives a line about an error its code, unless the line was written with one."""
    if not hasattr(record, "code"):
        error = (record.exc_info if isinstance(record.exc_info, tuple) else None) or sys.exc_info()
        needed = record.levelno >= logging.ERROR or record.levelno == logging.WARNING and error[1]
        record.code = classify(error[1], record.name) if needed else None
    if not hasattr(record, "ref"):  # kept on the record, so the console and the file show the same one
        record.ref = new_reference() if record.code and record.code.unknown else None


# ── The handlers for everything that nothing else catches ─────

def too_late(error: BaseException) -> bool:
    """Nobody can be answered any more: Discord waited long enough, or the other host already answered."""
    error = getattr(error, "original", None) or error
    return isinstance(error, discord.HTTPException) and error.code in _LATE


async def answer(interaction, text: str) -> None:
    """Tell only the person who pressed or typed."""
    try:
        send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
        await send(text, ephemeral=True)
    except discord.HTTPException as err:
        logging.getLogger("architect").warning(f"  ⚠️  Reply          : Could not tell someone that it failed — {err}")


async def _pressed(error, interaction, what: str) -> None:
    if too_late(error):
        logging.getLogger("architect").warning(f"  ⚠️  Button Expired  : {what} was answered too late", extra={"code": c.DISCORD_LATE})
        return
    await answer(interaction, report(what, error).text)


async def _view_error(view, error, item, interaction) -> None:
    await _pressed(error, interaction, f"Button Failed  : {type(view).__name__} '{getattr(item, 'custom_id', None)}'")


async def _form_error(form, error, interaction) -> None:
    await _pressed(error, interaction, f"Form Failed    : {type(form).__name__}")


async def _event_error(client, event: str, *args, **kwargs) -> None:
    report(f"Event          : {event} failed", sys.exc_info()[1])


async def _command_error(bot, ctx, error) -> None:
    """For the music bots. Franklin has his own version in main.py, with more to say about refusals."""
    await _pressed(error, ctx.interaction, f"Command Failed : /{getattr(ctx.command, 'qualified_name', '?')}")


async def _timer_error(loop, *args) -> None:
    report(f"Timer          : {loop.coro.__name__} stopped", args[-1])


def install() -> None:
    """Replace py-cord's defaults, which only print to the console."""
    discord.ui.View.on_error = _view_error
    discord.ui.Modal.on_error = _form_error
    discord.Client.on_error = _event_error
    discord.Bot.on_application_command_error = _command_error
    tasks.Loop._error = _timer_error


install()
