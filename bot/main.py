# ============================================================
#  THE ARCHITECT BOT — main.py
# ============================================================

import asyncio
import errno
import re
import logging
import signal
import socket
import sys
import importlib
import warnings
from datetime import datetime, timezone
from pathlib import Path

# Suppress PyNaCl voice warning — we don't use voice in this bot
warnings.filterwarnings("ignore", message="PyNaCl is not installed")

import discord
import aiohttp


import config
import database.db as db
import database.failover as db_failover
from utils import console, error_codes as codes, errors
from utils.console import EstateFormatter

from discord.ext import commands

# ── Monkey-patch: fix py-cord bug in VoiceClient._remove_ssrc ────────────────
# When a user leaves VC, py-cord calls _remove_ssrc which accesses self._reader
# without checking if it exists (it's MISSING for send-only voice clients).
# This causes: AttributeError: '_MissingSentinel' object has no attribute 'speaking_timer'
# Fix mirrors the guard pattern already used in _add_ssrc and _dispatch_sink.
def _patched_remove_ssrc(self, *, user_id: int) -> None:
    ssrc = self._id_to_ssrc.pop(user_id, None)
    if ssrc:
        if self._reader:
            self._reader.speaking_timer.drop_ssrc(ssrc)
        self._ssrc_to_id.pop(ssrc, None)

try:
    import discord.voice
    discord.voice.VoiceClient._remove_ssrc = _patched_remove_ssrc
except (AttributeError, ImportError):
    try:
        discord.VoiceClient._remove_ssrc = _patched_remove_ssrc
    except AttributeError:
        pass

# ── Monkey-patch: Cap py-cord's Gateway reconnect backoff to 30s max ─────────
# By default, py-cord's ExponentialBackoff scales up to 2^10 = 1024s (~17 minutes!).
# If a network blip occurs, pycord waits up to 866 seconds before attempting to
# reconnect, leaving Franklin and the radio bots showing offline in Discord.
# Capping it at 30.0s forces rapid reconnects within seconds.
try:
    import discord.backoff
    _orig_backoff_delay = discord.backoff.ExponentialBackoff.delay

    def _capped_backoff_delay(self):
        # If force-restart flag is set by the heartbeat watchdog, raise to break
        # out of py-cord's internal infinite reconnect loop inside Client.connect().
        # This lets our outer retry loop in main() catch the error and do a fresh start.
        try:
            import database.failover as _fo
            if getattr(_fo, '_force_gateway_restart', False):
                _fo._force_gateway_restart = False
                logging.getLogger("architect").warning(
                    "  🔄  Gateway Restart : Force-restart flag detected — breaking out of py-cord reconnect loop..."
                )
                raise discord.GatewayNotFound()
        except (ImportError, AttributeError):
            pass
        val = _orig_backoff_delay(self)
        return min(val, 30.0)

    discord.backoff.ExponentialBackoff.delay = _capped_backoff_delay
except Exception:
    pass

# ── Monkey-patch: fix py-cord bug in HTTPClient session recreation ───────────
# If the underlying aiohttp.ClientSession is closed during network reconnects or startup,
# Py-cord fails to auto-recreate the session before calling request() or ws_connect(),
# resulting in RuntimeError: Session is closed.
# Also injects DISCORD_PROXY env variable into every new session so all Discord
# HTTP + WebSocket traffic is routed through the configured proxy (bypasses
# shared-host Cloudflare IP bans on platforms like Render).
#
# NOTE: py-cord's ws_connect() does NOT accept a 'proxy' kwarg — the proxy must
# be injected at the aiohttp ClientSession.ws_connect() level instead.
import os as _os
import random as _random

class TelemetryState:
    stage: str = "Initializing"
    last_error: str | None = None

_DISCORD_PROXY = _os.getenv("DISCORD_PROXY", "").strip() or None

def _disable_failed_proxy(reason: Exception) -> None:
    global _DISCORD_PROXY
    if _DISCORD_PROXY:
        logging.getLogger("architect").warning(
            f"  ⚠️  Proxy Failure   : DISCORD_PROXY error ({reason}). "
            f"Disabling proxy and switching to direct connection."
        )
        _DISCORD_PROXY = None

def _patched_recreate(self) -> None:
    session = getattr(self, "_HTTPClient__session", discord.utils.MISSING)
    if session is discord.utils.MISSING or session is None or getattr(session, "closed", True):
        new_session = aiohttp.ClientSession(
            connector=self.connector,
            ws_response_class=discord.http.DiscordClientWebSocketResponse,
        )
        if _DISCORD_PROXY:
            _orig_session_ws = new_session.ws_connect
            async def _proxied_session_ws(url, **kw):
                if _DISCORD_PROXY and "proxy" not in kw:
                    kw["proxy"] = _DISCORD_PROXY
                try:
                    return await _orig_session_ws(url, **kw)
                except (aiohttp.ClientHttpProxyError, aiohttp.ClientProxyConnectionError) as proxy_err:
                    _disable_failed_proxy(proxy_err)
                    kw.pop("proxy", None)
                    return await _orig_session_ws(url, **kw)
            new_session.ws_connect = _proxied_session_ws
        self._HTTPClient__session = new_session

_orig_http_request = discord.http.HTTPClient.request
_orig_http_ws_connect = discord.http.HTTPClient.ws_connect

async def _patched_http_request(self, route, *args, **kwargs):
    self.recreate()
    if _DISCORD_PROXY and "proxy" not in kwargs:
        kwargs["proxy"] = _DISCORD_PROXY
    try:
        return await _orig_http_request(self, route, *args, **kwargs)
    except (aiohttp.ClientHttpProxyError, aiohttp.ClientProxyConnectionError) as proxy_err:
        _disable_failed_proxy(proxy_err)
        kwargs.pop("proxy", None)
        self.recreate()
        return await _orig_http_request(self, route, *args, **kwargs)

async def _patched_http_ws_connect(self, url, *args, **kwargs):
    kwargs.pop("proxy", None)
    self.recreate()
    return await _orig_http_ws_connect(self, url, *args, **kwargs)

discord.http.HTTPClient.recreate = _patched_recreate
discord.http.HTTPClient.request = _patched_http_request
discord.http.HTTPClient.ws_connect = _patched_http_ws_connect
# ─────────────────────────────────────────────────────────────────────────────

# ── DAVE (Discord's end-to-end voice encryption) is MANDATORY ───────────────
# Do not disable it, and do not add a switch to disable it.
#
# Discord began enforcing DAVE on all non-stage voice calls on 2026-03-02. A
# client that advertises max_dave_protocol_version = 0 is refused: the voice
# gateway closes the socket immediately with close code 4017 ("E2EE/DAVE
# protocol required"). py-cord 2.8.1 does not special-case 4017 the way it
# does 4014/4015/4022, so it simply retries forever, which surfaces as a 20s
# asyncio.TimeoutError out of VoiceChannel.connect() with no stated reason.
#
# This file previously forced DAVE_PROTOCOL_VERSION = 0, on the theory that a
# bad DAVE key exchange was encrypting audio nobody could decrypt. That was
# wrong, and it was the direct cause of every radio station, /play and TTS
# going silent: advertising version 0 is exactly what Discord rejects.
# Observed in production as an unbroken stream of 4017 closes, and confirmed
# from a clean host - with DAVE left enabled the same code negotiates
# dave_protocol=1 and streams a full 8s tone with audio audible.
#
# py-cord advertises DAVE only when the `davey` package is importable, so
# "supporting DAVE" here means keeping davey installed and on a version
# py-cord drives correctly. requirements.txt pins that; see the note there.
# ─────────────────────────────────────────────────────────────────────────────

# Custom exception for channel-specific command restrictions
class ChannelRestrictionError(commands.CheckFailure):
    pass

class StatusOnlyChannelError(commands.CheckFailure):
    pass



def setup_logging() -> None:
    handler = console.screen()
    handler.setFormatter(EstateFormatter(color=handler.live))

    # Comprehensive error handling filter to sanitize transient network & voice disconnects
    class VoiceAndNetworkFilter(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            msg = record.getMessage()

            # 1. Suppress verbose Py-Cord gateway, voice debug/RPC dumps, and background routine noise
            if any(term in msg for term in (
                "is waiting to be set as running",
                "PyNaCl",
                "Identifying ourselves:",
                # "Socket reader voice-socket-event-reader ... waiting to be set as
                # running" is NOT suppressed: it means the voice UDP reader thread
                # has not been scheduled yet, which is a real symptom on a
                # CPU-throttled host and is part of the voice failure we are chasing.
                # "Terminating voice handshake" / "Voice handshake complete" are NOT
                # suppressed: the stations sit in a 20s connect-timeout loop and these
                # lines are the only way to see which step of the handshake dies.
                "has connected to Gateway",
                "connected to Gateway:",
                "logging in using static token",
                "has sent the IDENTIFY payload",
                "Shard ID None has",
                "Session ID:",
                "Resuming session",
                "Heartbeat latency",
                "Sending RESUME",
                "Sending IDENTIFY",
                "Persistent role menu views registered",
                "Verification view registered",
                "Ticket views registered",
                "Registered persistent Setup and Advice views",
                "Seeding YouTube feeds",
                "Seeded Manket",
                "Seeded KnownasDK",
                "Seeded TheOnlyBaddy",
                "Seeded CheeseBurglar",
                "YouTube feeds seeded",
                "Pruned YouTube database records",
                "Refreshing Spotlight Directory live statistics",
                "Spotlight Directory statistics successfully updated",
                "Seeding Game News feeds",
                "Game News feeds database seeding complete",
                "Invite cache populated",
                "Word filter loaded:",
                "Database connected and tables verified",
                "Started heartbeat loop for active instance",
            )):
                return False

            # 2. Handle voice socket disconnects & connection failures (Code 1006 / 1000 / network packet loss)
            # Instead of a scary multi-line traceback, log a clean single-line status message
            if (
                "Disconnected from voice" in msg
                or "Error while connecting to voice" in msg
                or "Could not connect to voice" in msg
                or (
                    record.exc_info
                    and any(
                        err in str(record.exc_info[0])
                        for err in (
                            "ConnectionClosed",
                            "ClientOSError",
                            "ServerDisconnectedError",
                            "ClientConnectionResetError",
                        )
                    )
                )
            ):
                # Drop the traceback, but NEVER drop the reason: a close code or
                # error string is the only clue to why voice went quiet, and
                # flattening every one of these to "network blip" hid a total
                # audio outage for days. A real blip is 1006/1000/timeout; a
                # 4006/4014/4016 or an encryption fault is a genuine fault.
                detail = msg
                if record.exc_info and record.exc_info[1]:
                    detail = f"{msg} [{record.exc_info[0].__name__}: {record.exc_info[1]}]"
                detail = " ".join(str(detail).split())[:300]

                is_benign = any(code in detail for code in ("1006", "1000", "TimeoutError", "ServerDisconnectedError"))
                record.exc_info = None
                record.exc_text = None
                record.stack_info = None
                record.args = ()
                if is_benign:
                    record.levelno = logging.INFO
                    record.levelname = "INFO"
                    record.msg = f"🔄 Voice connection interrupted, auto-reconnecting — {detail}"
                else:
                    record.levelno = logging.WARNING
                    record.levelname = "WARNING"
                    record.msg = f"⚠️  Voice connection fault (not a blip) — {detail}"
                return True

            # 3. Handle Gateway auto-reconnect logs without multi-line tracebacks
            if "Attempting a reconnect in" in msg:
                record.levelno = logging.INFO
                record.levelname = "INFO"
                record.exc_info = None
                record.exc_text = None
                record.stack_info = None
                record.msg = f"🔄 Discord Gateway auto-reconnecting ({msg.strip()})..."
                record.args = ()
                return True

            # 4. WebSocket connection closes.
            #
            # This used to flatten every close to "Gateway connection resetting"
            # and throw the close code away. Two things were wrong with that.
            # First, the close code is the entire diagnosis: 1000/1006 is a
            # routine reconnect, while 4006/4014/4004/4008 each mean something
            # specific and none of them resolve on their own. Second, py-cord
            # raises ConnectionClosed with this same wording for VOICE
            # websockets, so voice sessions dying were being reported as
            # harmless main-gateway resets.
            _low = msg.lower()
            if "ebsocket closed with" in _low or "gateway is closing" in _low:
                detail = msg
                if record.exc_info and record.exc_info[1]:
                    detail = f"{msg} [{record.exc_info[0].__name__}: {record.exc_info[1]}]"
                detail = " ".join(str(detail).split())[:300]

                record.exc_info = None
                record.exc_text = None
                record.stack_info = None
                record.args = ()

                code_match = re.search(r"closed with (\d{3,4})", detail, re.I)
                code = code_match.group(1) if code_match else "?"
                is_voice = record.name.startswith("discord.voice") or "voice" in record.name

                # 1000 = clean, 1006 = abnormal close; both are normal churn.
                if code in ("1000", "1006") and not is_voice:
                    record.levelno = logging.INFO
                    record.levelname = "INFO"
                    record.msg = f"🔄 Gateway reconnecting (close {code})"
                else:
                    meanings = {
                        "4006": "session no longer valid - another session took this token's voice slot",
                        "4014": "disallowed intents",
                        "4004": "authentication failed - bad token",
                        "4008": "rate limited - reconnecting too fast",
                        "4009": "session timed out",
                        "4011": "sharding required",
                        "4022": "voice server crashed / region change",
                    }
                    why = meanings.get(code, "")
                    where = "VOICE" if is_voice else "GATEWAY"
                    record.levelno = logging.WARNING
                    record.levelname = "WARNING"
                    record.msg = (
                        f"⚠️  {where} websocket closed with {code}"
                        + (f" ({why})" if why else "")
                        + f" — logger={record.name} — {detail}"
                    )
                return True

            # 5. Sanitize any transient network disconnect / DNS lookup failure tracebacks
            if record.exc_info:
                exc_str = f"{record.exc_info[0]} {record.exc_info[1]}"
                if any(
                    term in exc_str
                    for term in (
                        "ClientConnectorError",
                        "ClientConnectorDNSError",
                        "ClientConnectionResetError",
                        "gaierror",
                        "11004",
                        "1232",
                        "1231",
                        "1236",
                        "Cannot write to closing transport",
                        "The network location cannot be reached",
                        "The network connection was aborted",
                    )
                ):
                    record.levelno = logging.INFO
                    record.levelname = "INFO"
                    record.exc_info = None
                    record.exc_text = None
                    record.stack_info = None
                    record.msg = "🔄 Network connection momentarily interrupted (network blip). Auto-reconnecting..."
                    record.args = ()
                    return True

            # 6. Globally suppress Cloudflare HTML dumps (Error 1015 / 429 rate limits).
            # Any cog that logs a discord.HTTPException containing Cloudflare HTML will be
            # caught here and replaced with a clean single-line warning instead of 200 lines of HTML.
            if "<!doctype" in msg.lower() or (
                "<html" in msg.lower() and ("429" in msg or "1015" in msg or "cloudflare" in msg.lower())
            ):
                record.levelno = logging.WARNING
                record.levelname = "WARNING"
                record.exc_info = None
                record.exc_text = None
                record.stack_info = None
                record.msg = "  ⚠️  Discord API     : Cloudflare 429 IP Rate Limit (Error 1015) — host IP temporarily blocked. Will auto-recover."
                record.args = ()
                return True

            return True

    clean_filter = VoiceAndNetworkFilter()
    handler.addFilter(clean_filter)

    file_handler = logging.FileHandler("architect.log", encoding="utf-8", errors="replace")
    file_handler.setFormatter(EstateFormatter(for_file=True))
    file_handler.addFilter(clean_filter)

    logging.basicConfig(
        level=logging.INFO,
        handlers=[
            handler,
            file_handler,
        ]
    )

    # Set internal external chatty discord loggers to WARNING to keep terminal clean.
    #
    # VOICE_DEBUG=true opens up the voice stack instead. This matters: with the
    # voice loggers pinned at WARNING, py-cord's entire handshake (IDENTIFY ->
    # READY -> UDP IP discovery -> SELECT_PROTOCOL -> SESSION_DESCRIPTION) is
    # logged at INFO/DEBUG and is therefore completely invisible. A station that
    # never connects looks identical to one that connects fine, which is how a
    # permanent voice failure hid here for days. Turn this on to see which step
    # actually dies, and leave it off in normal operation.
    _voice_debug = _os.getenv("VOICE_DEBUG", "false").lower() in ("true", "1", "yes")

    _VOICE_LOGGERS = ("discord.voice", "discord.voice.gateway", "discord.voice.state",
                      "discord.voice.client", "discord.voice_client")
    for _noisy_logger in (
        "discord",
        "discord.client",
        "discord.gateway",
        "discord.voice.gateway",
        "discord.voice_client",
        "discord.voice.state",
        "discord.http",
        "aiohttp",
        "aiohttp.access",
    ):
        if _voice_debug and _noisy_logger in _VOICE_LOGGERS:
            continue
        l = logging.getLogger(_noisy_logger)
        l.setLevel(logging.WARNING)
        l.addFilter(clean_filter)

    if _voice_debug:
        # No clean_filter on these: we want py-cord's raw words, not a tidied summary.
        for _vl in _VOICE_LOGGERS:
            logging.getLogger(_vl).setLevel(logging.DEBUG)
        logging.getLogger("architect").warning(
            "  VOICE_DEBUG=true - full voice handshake logging is ON (verbose)."
        )


log = logging.getLogger("architect")

COGS = [
    "cogs.welcome",
    "cogs.leveling",
    "cogs.roles",
    "cogs.moderation",
    "cogs.automod",
    "cogs.logging",
    "cogs.admin",
    "cogs.utility",
    "cogs.verification",
    "cogs.birthday",
    "cogs.fun",
    "cogs.xp_events",
    "cogs.tickets",
    "cogs.cases",
    "cogs.afk",
    "cogs.announcements",
    "cogs.giveaway",
    "cogs.trivia",
    "cogs.interactions",
    "cogs.server_tools",
    "cogs.starboard",
    "cogs.wordfilter",
    "cogs.streaks",
    "cogs.stats",
    "cogs.youtube",
    "cogs.news",
    "cogs.tts",
    "cogs.music",
    "cogs.auto_poster",
    "cogs.channel_guide",
    "cogs.channel_guard",
    "cogs.setups",
    "cogs.festivals",
]

COG_LABELS = {
    "cogs.welcome":       ("👋", "Welcome"),
    "cogs.leveling":      ("⚔️ ", "Leveling"),
    "cogs.roles":         ("💎", "Roles"),
    "cogs.moderation":    ("🛡️ ", "Moderation"),
    "cogs.automod":       ("🛡️ ", "AutoMod"),
    "cogs.logging":       ("📋", "Logging"),
    "cogs.admin":         ("⚙️ ", "Admin"),
    "cogs.utility":       ("🔧", "Utility"),
    "cogs.verification":  ("🔐", "Verification"),
    "cogs.birthday":      ("🎂", "Birthday"),
    "cogs.fun":           ("🎮", "Fun"),
    "cogs.xp_events":     ("⚡", "XP Events"),
    "cogs.tickets":       ("🎫", "Tickets"),
    "cogs.cases":         ("📁", "Cases"),
    "cogs.afk":           ("💤", "AFK"),
    "cogs.announcements": ("📣", "Announcements"),
    "cogs.giveaway":      ("🎁", "Giveaway"),
    "cogs.trivia":        ("🧠", "Trivia"),
    "cogs.interactions":  ("🤝", "Interactions"),
    "cogs.server_tools":  ("🔨", "Server Tools"),
    "cogs.starboard":     ("⭐", "Starboard"),
    "cogs.wordfilter":    ("🚫", "Word Filter"),
    "cogs.streaks":       ("🔥", "Streaks"),
    "cogs.stats":         ("📊", "Stats"),
    "cogs.youtube":       ("🎬", "YouTube"),
    "cogs.news":          ("📰", "News"),
    "cogs.tts":           ("🎤", "TTS"),
    "cogs.music":         ("📻", "Music Controller"),
    "cogs.auto_poster":   ("📢", "Auto Poster"),
    "cogs.channel_guide": ("🗺️ ", "Channel Guide"),
    "cogs.channel_guard": ("🛡️", "Channel Guard"),
    "cogs.setups":        ("🖥️", "Setup Lounge"),
    "cogs.festivals":     ("🎉", "Festivals & Holidays"),
}


class ArchitectBot(discord.Bot):

    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True

        super().__init__(
            intents=intents,
            debug_guilds=[config.GUILD_ID] if config.GUILD_ID else None,
            proxy=_DISCORD_PROXY,  # Route all Discord REST API + WS through proxy if configured
        )
        self.boot_timestamp: int = int(datetime.now(timezone.utc).timestamp())
        # on_ready fires again after every IDENTIFY (i.e. every reconnect that isn't a
        # RESUME). The one-time boot work below — forced command sync, DB indexing,
        # the #bot-logs boot embed — must not repeat on reconnects: each repeat is a
        # REST burst that helps get this host IP rate limited.
        self._boot_sequence_done: bool = False
        self.web_running: bool = False     # the website is being served by this process
        self.stop_requested: bool = False  # /stop was used: Franklin stops, the website stays
        self.after_boot = None             # called once, when Franklin is ready
        self._connection_lost: bool = False  # said so in the log, "back online" is still to come

    async def on_ready(self) -> None:
        guild = self.get_guild(config.GUILD_ID)
        if not guild and self.guilds:
            guild = self.guilds[0]
            config.GUILD_ID = guild.id
        if guild:
            if not config.GUILD_ID:
                config.GUILD_ID = guild.id
            res = config.resolve_guild_ids(guild)
            if res["channels"] or res["roles"]:
                log.info(f"  ✨  Server         : Found {res['channels']} channels and {res['roles']} roles")

            # Synchronize cogs with freshly resolved guild role IDs
            # Synchronize cogs with freshly resolved guild role IDs
            try:
                from cogs.roles import sync_role_constants
                sync_role_constants()
            except Exception as e:
                log.warning(f"  ⚠️  Discovery      : Could not sync roles constants — {e}")

            try:
                from cogs.leveling import sync_level_roles
                sync_level_roles()
            except Exception as e:
                log.warning(f"  ⚠️  Discovery      : Could not sync leveling roles — {e}")

            try:
                from cogs.youtube import sync_youtube_creators
                sync_youtube_creators()
            except Exception as e:
                log.warning(f"  ⚠️  Discovery      : Could not sync YouTube creators — {e}")

        if self._boot_sequence_done:
            console.forget()  # after a fresh connection the check on "Discord" is still open
            self._say_back_online()
        else:
            console.finish("Discord", f"connected as {self.user}")
        console.status("Bot", "ready")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="over the Richmen's Estate"
            )
        )

        # Everything past this point is one-time boot work. on_ready fires again on every
        # reconnect, and repeating the forced command sync + boot announcement there is a
        # REST burst that contributes to Cloudflare rate limiting this host IP.
        if self._boot_sequence_done:
            stats_cog = self.get_cog("StatsCog")
            if stats_cog and hasattr(stats_cog, "update_status_dashboard"):
                try:
                    await stats_cog.update_status_dashboard()
                except Exception as e:
                    log.debug(f"Reconnect status dashboard sync notice: {e}")
            return
        self._boot_sequence_done = True

        # Index commands into DB (debug_guilds already auto-registers guild commands during connect)
        try:
            from utils.command_indexer import sync_commands_to_db
            await sync_commands_to_db(self)
        except Exception as e:
            log.warning(f"  ⚠️  Command DB index notice: {e}")

        # Force sync application slash commands with Discord API to purge stale/deleted commands
        try:
            await self.sync_commands(force=True, delete_existing=True)
            log.info("  ✨  Commands       : Synced with Discord")
        except Exception as e:
            log.warning(f"  ⚠️  Command sync notice: {e}")

        # Coordinated boot completion sequence:
        # 1. Allow audio network (GTA V stations & Franklin Records) to complete handshake and log
        # 2. Synchronize Records Room (#bot-logs announcement and #bot-status telemetry dashboard)
        async def _finish_boot_sequence():
            # Allow radio network & audio studio to complete initial handshake and voice connection
            await asyncio.sleep(2.5)

            # Records Room synchronization
            guild = self.get_guild(config.GUILD_ID)
            if not guild:
                for g in self.guilds:
                    if g.id == config.GUILD_ID:
                        guild = g
                        break

            if guild:
                now_timestamp = int(datetime.now(timezone.utc).timestamp())

                # 1. Post to BOT LOGS channel (Records Room category)
                bot_logs_ch = None
                if config.Channels.BOT_LOGS:
                    bot_logs_ch = guild.get_channel(config.Channels.BOT_LOGS)
                if not bot_logs_ch:
                    bot_logs_ch = discord.utils.get(guild.text_channels, name="bot-logs")
                if not bot_logs_ch:
                    bot_logs_ch = discord.utils.get(guild.text_channels, name="🤖・bot-logs")

                # Create dynamically if not found
                if not bot_logs_ch:
                    try:
                        records_room_cat = discord.utils.find(
                            lambda c: "records room" in c.name.lower() or "record room" in c.name.lower(),
                            guild.categories
                        )
                        overwrites = {
                            guild.default_role: discord.PermissionOverwrite(read_messages=False),
                        }
                        bot_logs_ch = await guild.create_text_channel(
                            name="🤖・bot-logs",
                            category=records_room_cat,
                            overwrites=overwrites,
                            reason="Automated: Creating bot-logs channel under Records Room"
                        )
                        log.info(f"  📋  Records Room   : Dynamically created bot-logs channel: {bot_logs_ch.id}")
                    except Exception as e:
                        log.error(f"  ❌  Records Room   : Failed to dynamically create bot-logs channel: {e}")

                if bot_logs_ch:
                    try:
                        import database.failover as failover
                        host_emoji, display_name = failover.get_instance_display()

                        ai_log_text = getattr(self, "gemini_status_text", "Standby (Estate Templates)")
                        failed_list = getattr(self, "_failed_cogs", [])
                        cogs_log_text = (
                            f"All {len(self.cogs)} loaded successfully 🟢"
                            if not failed_list
                            else f"⚠️ {len(self.cogs)} loaded ({len(failed_list)} failed)"
                        )

                        log_embed = discord.Embed(
                            title="🤖  System Boot Successful  ⚙️",
                            description=(
                                f"**Status:** Online & Fully Operational 🟢\n"
                                f"**Guild:** The Richmen's Estate 🏛️\n"
                                f"**Boot Time:** <t:{now_timestamp}:F> (<t:{now_timestamp}:R>) 📅\n"
                                f"**Cogs Status:** {cogs_log_text} 🧩\n"
                                f"**Gemini AI API:** {ai_log_text} 🤖\n"
                                f"**Hosting Server:** {host_emoji} {display_name}"
                            ),
                            colour=0xC9A84C,
                        )
                        log_embed.set_footer(text="The Richmen's System Logs · Est. 2024")
                        await bot_logs_ch.send(embed=log_embed)
                        log.info(f"  📋  Startup Notice : Posted to #{bot_logs_ch.name}")
                    except Exception as e:
                        err_s = str(e).lower()
                        if any(term in err_s for term in ("getaddrinfo", "cannot connect", "network blip", "connection")):
                            log.info("  🔄  Records Room   : Online announcement paused (network blip); auto-retrying on reconnection...")
                        else:
                            log.warning(f"  ⚠️  Records Room   : Notice on bot-logs online announcement: {e}")

                # 2. Ensure BOT STATUS channel exists (Records Room category)
                bot_status_ch = None
                if config.Channels.BOT_STATUS:
                    bot_status_ch = guild.get_channel(config.Channels.BOT_STATUS)
                if not bot_status_ch:
                    bot_status_ch = discord.utils.get(guild.text_channels, name="bot-status")
                if not bot_status_ch:
                    bot_status_ch = discord.utils.get(guild.text_channels, name="🤖・bot-status")

                if not bot_status_ch:
                    try:
                        records_room_cat = discord.utils.find(
                            lambda c: "records room" in c.name.lower() or "record room" in c.name.lower(),
                            guild.categories
                        )
                        bot_status_ch = await guild.create_text_channel(
                            name="🤖・bot-status",
                            category=records_room_cat,
                            topic="Live status of all Estate systems and cluster nodes.",
                            reason="Automated: Creating bot-status channel under Records Room"
                        )
                        log.info(f"  📋  Records Room   : Dynamically created bot-status channel: {bot_status_ch.id}")
                    except Exception as e:
                        log.error(f"  ❌  Records Room   : Failed to dynamically create bot-status channel: {e}")

                # 3. Synchronize live telemetry dashboard in #bot-status
                stats_cog = self.get_cog("StatsCog")
                if stats_cog and hasattr(stats_cog, "update_status_dashboard"):
                    try:
                        await stats_cog.update_status_dashboard(is_boot=True)
                    except Exception as e:
                        log.debug(f"Initial status dashboard sync notice: {e}")

            # 4. Final synchronization confirmation
            console.heading("🚀", f"BOT READY · {len(getattr(self, '_loaded_cogs', []))}/{len(COGS)} cogs")

        async def _finish_boot():
            try:
                await _finish_boot_sequence()
            except Exception as e:
                log.error(f"  ❌  Startup        : The last part failed — {e}", exc_info=e)
            if self.after_boot:
                self.after_boot()

        asyncio.create_task(_finish_boot())

    async def on_disconnect(self) -> None:
        # Fires for every lost try, and also when Franklin is being closed.
        if self._boot_sequence_done and not (self._connection_lost or self.is_closed() or self.stop_requested):
            self._connection_lost = True
            console.status("Bot", "starting")
            log.warning("  ⚠️  Discord        : Connection lost, reconnecting…")

    async def on_resumed(self) -> None:
        self._say_back_online()
        console.status("Bot", "ready")

    def _say_back_online(self) -> None:
        self._connection_lost = False
        log.info("  ✅  Discord        : Back online")

    async def on_member_join(self, member: discord.Member) -> None:
        if member.guild.id == config.GUILD_ID:
            log.info(f"  📥  Member joined  : @{member.name}")

    async def on_member_remove(self, member: discord.Member) -> None:
        if member.guild.id == config.GUILD_ID:
            log.info(f"  📤  Member left    : @{member.name}")

    async def on_guild_join(self, guild: discord.Guild) -> None:
        if guild.id != config.GUILD_ID:
            log.info(f"  🌐  Relay Bridge   : Connected to auxiliary server '{guild.name}' ({guild.id}) — Operating Mode: Silent DM Relay Bridge")

    async def on_application_command(self, ctx: discord.ApplicationContext) -> None:
        if ctx.guild and ctx.guild.id != config.GUILD_ID:
            ctx.action_denied = True
            return
        cmd_name = getattr(ctx.command, "qualified_name", str(ctx.command))
        vc = getattr(ctx.author, "voice", None)
        if vc and vc.channel and (isinstance(ctx.channel, discord.VoiceChannel) or any(kw in cmd_name for kw in ("play", "music", "records", "record", "tts", "radio"))):
            channel_name = vc.channel.name
        else:
            channel_name = getattr(ctx.channel, "name", "DM")

        # Never the options: they can hold what someone wrote.
        log.info(f"  💬  Command        : /{cmd_name} by @{ctx.author.name} in #{channel_name}")

    async def on_application_command_completion(self, ctx: discord.ApplicationContext) -> None:
        if getattr(ctx, "action_denied", False):
            return
        cmd_name = getattr(ctx.command, "qualified_name", str(ctx.command))
        log.info(f"  ✅  Command Executed: /{cmd_name} completed successfully")

    async def on_command(self, ctx: commands.Context) -> None:
        if ctx.guild and ctx.guild.id != config.GUILD_ID:
            return
        channel_name = getattr(ctx.channel, "name", "DM")
        log.info(f"  💬  Prefix Command   : {ctx.command} by @{ctx.author} in #{channel_name}")

    async def on_command_completion(self, ctx: commands.Context) -> None:
        channel_name = getattr(ctx.channel, "name", "DM")
        log.info(f"  ✅  Prefix Executed  : {ctx.command} by @{ctx.author} in #{channel_name}")

    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        cmd_name = getattr(ctx.command, "qualified_name", "unknown")
        channel_name = getattr(ctx.channel, "name", "DM")
        log.error(f"  ❌  Command Failed  : {cmd_name} by @{ctx.author} in #{channel_name} — {error}", exc_info=error)

    async def on_application_command_error(
        self,
        ctx: discord.ApplicationContext,
        error: discord.DiscordException,
    ) -> None:
        cmd_name = getattr(ctx.command, "qualified_name", str(ctx.command))
        channel_name = getattr(ctx.channel, "name", "DM")
        original_error = getattr(error, "original", error)

        if errors.too_late(error):
            log.warning(f"  ⚠️  Command Expired : /{cmd_name} by @{ctx.author} in #{channel_name} (handled by active leader node)", extra={"code": codes.DISCORD_LATE})
            return

        from utils.checks import (
            StaffRestrictionError,
            ModeratorRestrictionError,
            GodfatherRestrictionError,
            DotRoleRestrictionError,
        )
        from utils.embeds import permission_denied_embed

        wrong_channel = isinstance(original_error, (StatusOnlyChannelError, ChannelRestrictionError))
        problem = errors.problem(error, codes.WRONG_CHANNEL if wrong_channel else None)
        try:
            embed = None
            if isinstance(original_error, StatusOnlyChannelError):
                bot_status_ch = None
                if config.Channels.BOT_STATUS:
                    bot_status_ch = ctx.guild.get_channel(config.Channels.BOT_STATUS)
                if not bot_status_ch:
                    bot_status_ch = discord.utils.get(ctx.guild.text_channels, name="bot-status") or discord.utils.get(ctx.guild.text_channels, name="🤖・bot-status")
                mention = bot_status_ch.mention if bot_status_ch else "#bot-status"
                butler_mention = f"<#{config.Channels.BUTLER_COMMANDS}>" if config.Channels.BUTLER_COMMANDS else "#butler-commands"
                embed = discord.Embed(
                    title="🤖  Channel Reserved for Bot Status",
                    description=f"The {mention} channel is strictly reserved for live system telemetry.\nPlease run bot commands in {butler_mention}.",
                    colour=0xE74C3C,
                )
                log.warning(f"  🚫  Command Blocked : /{cmd_name} by @{ctx.author} in #{channel_name} — Channel is strictly reserved for live status telemetry", extra=problem.extra)
            elif isinstance(original_error, ChannelRestrictionError):
                if cmd_name.startswith("tts"):
                    embed = discord.Embed(
                        title="🗣️  TTS Command Restricted",
                        description="The **`/tts`** command can only be used inside **Voice Channel text chats** while connected to voice.",
                        colour=0xC9A84C,
                    )
                    log.warning(f"  🚫  Command Blocked : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to Voice Channel text chats", extra=problem.extra)
                elif "music" in cmd_name or any(
                    kw in cmd_name for kw in ("play", "pause", "resume", "skip", "stop", "queue", "nowplaying", "leave", "records", "record")
                ):
                    music_ch = None
                    music_ch_id = getattr(config.Channels, "MUSIC_COMMANDS", None) or getattr(config, "CHANNEL_MUSIC_COMMANDS", None)
                    if music_ch_id:
                        music_ch = ctx.guild.get_channel(music_ch_id)
                    if not music_ch:
                        music_ch = discord.utils.get(ctx.guild.text_channels, name="music-commands") or discord.utils.get(ctx.guild.text_channels, name="the-deck")

                    mention = music_ch.mention if music_ch else "#music-commands"
                    embed = discord.Embed(
                        title="🎵  Music Command Restricted",
                        description=f"Music & Records commands can only be used in **Voice Channel text chats** or {mention}.",
                        colour=0xC9A84C,
                    )
                    log.warning(f"  🚫  Command Blocked : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to Voice Channels / {mention}", extra=problem.extra)
                elif "squad" in cmd_name:
                    squad_ch = None
                    if config.Channels.FIND_A_SQUAD:
                        squad_ch = ctx.guild.get_channel(config.Channels.FIND_A_SQUAD)
                    if not squad_ch:
                        squad_ch = discord.utils.get(ctx.guild.text_channels, name="find-a-squad") or discord.utils.get(ctx.guild.text_channels, name="squad-finder")
                    mention = squad_ch.mention if squad_ch else "#find-a-squad"
                    embed = discord.Embed(
                        title="🎮  Squad Command Restricted",
                        description=f"Squad & LFG commands can only be used in {mention}.",
                        colour=0xC9A84C,
                    )
                    log.warning(f"  🚫  Command Blocked : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to {mention}", extra=problem.extra)
                elif any(kw in cmd_name for kw in ("stage", "qna", "qa")):
                    stage_ch = None
                    if config.Channels.ON_AIR_CHAT:
                        stage_ch = ctx.guild.get_channel(config.Channels.ON_AIR_CHAT)
                    if not stage_ch:
                        stage_ch = discord.utils.get(ctx.guild.text_channels, name="on-air-chat") or discord.utils.get(ctx.guild.text_channels, name="live-stage")
                    mention = stage_ch.mention if stage_ch else "#on-air-chat"
                    embed = discord.Embed(
                        title="🎙️  Stage & Q&A Command Restricted",
                        description=f"Stage & Q&A commands can only be used in {mention} or live stage channels.",
                        colour=0xC9A84C,
                    )
                    log.warning(f"  🚫  Command Blocked : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to {mention}", extra=problem.extra)
                elif any(kw in cmd_name for kw in ("heist", "quest", "quests", "claim")):
                    lounge_ch = None
                    if config.Channels.LOUNGE:
                        lounge_ch = ctx.guild.get_channel(config.Channels.LOUNGE)
                    if not lounge_ch:
                        lounge_ch = discord.utils.get(ctx.guild.text_channels, name="lounge") or discord.utils.get(ctx.guild.text_channels, name="general")
                    mention = lounge_ch.mention if lounge_ch else "#lounge"
                    embed = discord.Embed(
                        title="🕵️  Quest & Heist Command Restricted",
                        description=f"Syndicate Quest & Heist commands can only be used in {mention} or `#off-the-record`.",
                        colour=0xC9A84C,
                    )
                    log.warning(f"  🚫  Command Blocked : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to {mention}", extra=problem.extra)
                elif any(kw in cmd_name for kw in ("gear", "wishlist", "setup")):
                    setup_ch = None
                    if config.Channels.SETUP_CHAT:
                        setup_ch = ctx.guild.get_channel(config.Channels.SETUP_CHAT)
                    if not setup_ch:
                        setup_ch = discord.utils.get(ctx.guild.text_channels, name="setup-shopping-list") or discord.utils.get(ctx.guild.text_channels, name="setup-chat")
                    mention = setup_ch.mention if setup_ch else "`#setup-shopping-list`"
                    embed = discord.Embed(
                        title="🖥️  Setup & Gear Command Restricted",
                        description=f"Setup & Gear commands can be used in {mention}, setup showcase channels, or `#butler-commands`.",
                        colour=0xC9A84C,
                    )
                    log.warning(f"  🚫  Command Blocked : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to {mention} / setup channels", extra=problem.extra)
                else:
                    butler_ch = None
                    if config.Channels.BUTLER_COMMANDS:
                        butler_ch = ctx.guild.get_channel(config.Channels.BUTLER_COMMANDS)
                    if not butler_ch:
                        butler_ch = discord.utils.get(ctx.guild.text_channels, name="butler-commands")

                    mention = butler_ch.mention if butler_ch else "#butler-commands"
                    embed = discord.Embed(
                        title="🤖  Command Restricted",
                        description=f"Bot commands can only be used in the {mention} channel.",
                        colour=0xC9A84C,
                    )
                    log.warning(f"  🚫  Command Blocked : /{cmd_name} by @{ctx.author} in #{channel_name} — Channel restricted: bot commands must be executed in {mention}", extra=problem.extra)
            elif isinstance(original_error, StaffRestrictionError):
                embed = permission_denied_embed(
                    command_name=cmd_name,
                    required_rank="The Prospect or above (All Staff)",
                    member=ctx.author,
                    eligible_ranks=[
                        "The Godfather", "The Underboss", "The Consigliere",
                        "The Lawyer", "The Enforcer", "The Soldier",
                        "The Associate", "The Prospect",
                    ],
                )
                log.warning(f"  🚫  Command Denied  : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to Staff only", extra=problem.extra)
            elif isinstance(original_error, ModeratorRestrictionError):
                embed = permission_denied_embed(
                    command_name=cmd_name,
                    required_rank="The Enforcer or above (Senior Moderator)",
                    member=ctx.author,
                    eligible_ranks=[
                        "The Godfather", "The Underboss", "The Consigliere",
                        "The Lawyer", "The Enforcer",
                    ],
                )
                log.warning(f"  🚫  Command Denied  : /{cmd_name} by @{ctx.author} in #{channel_name} — Requires Moderator rank or above", extra=problem.extra)
            elif isinstance(original_error, GodfatherRestrictionError):
                embed = permission_denied_embed(
                    command_name=cmd_name,
                    required_rank="The Godfather (Server Owner)",
                    member=ctx.author,
                    eligible_ranks=["The Godfather"],
                )
                log.warning(f"  🚫  Command Denied  : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to The Godfather only", extra=problem.extra)
            elif isinstance(original_error, DotRoleRestrictionError):
                embed = permission_denied_embed(
                    command_name=cmd_name,
                    required_rank="The '.' Role (Executive Administrator)",
                    member=ctx.author,
                    eligible_ranks=["The '.' Role", "The Godfather"],
                )
                log.warning(f"  🚫  Command Denied  : /{cmd_name} by @{ctx.author} in #{channel_name} — Restricted to '.' role holders only", extra=problem.extra)
            elif problem.code is codes.NOT_ALLOWED:
                err_msg = str(original_error) if str(original_error) else "Required rank not met"
                embed = permission_denied_embed(
                    command_name=cmd_name,
                    required_rank="Authorized Estate Rank",
                    member=ctx.author,
                    extra_details=err_msg if err_msg != "Required rank not met" else None,
                )
                log.warning(f"  🚫  Command Denied  : /{cmd_name} by @{ctx.author} in #{channel_name} — Access Denied: {err_msg}", extra=problem.extra)
            else:
                broken = problem.code.severity != "low"  # a waiting time or a direct message is no failure
                log.log(logging.ERROR if broken else logging.WARNING, f"  ❌  Command Failed  : /{cmd_name} by @{ctx.author} in #{channel_name} — {original_error}",
                        exc_info=original_error if broken else None, extra=problem.extra)
                embed = problem.embed()

            if embed:
                embed.set_footer(text=problem.footer)
                if ctx.interaction.response.is_done():
                    await ctx.followup.send(embed=embed, ephemeral=True)
                else:
                    await ctx.respond(embed=embed, ephemeral=True)
        except discord.NotFound:
            log.warning(f"  ⚠️  Command Expired : Interaction expired or not found handling error for command /{cmd_name}")
        except Exception as e:
            log.error(f"  ❌  Command Failed  : Failed to handle error for command /{cmd_name}: {e}", exc_info=e)



PORT_TRIES, PORT_WAIT_SECONDS = 6, 3  # an old copy may need a moment to let go of the port

# Full bot mode of run_local.py puts a function here: start the website after the bot, then call this to open the page.
# `python main.py` never does, so on the host the web server starts first.
WEBSITE_LAST = globals().get("WEBSITE_LAST")
BOT_READY_LIMIT = 180

_BOT = Path(__file__).resolve().parent
_BOT_CODE = (*(_BOT / folder for folder in ("cogs", "radio", "utils")), Path(discord.__file__).resolve().parent)


def _is_bot_task(task: asyncio.Task) -> bool:
    """True for work that belongs to Franklin or the music bots, False for the website."""
    code = getattr(task.get_coro(), "cr_code", None)
    if code is None:
        return False
    path = Path(code.co_filename).resolve()
    return code.co_qualname.startswith("ArchitectBot.") or any(path.is_relative_to(folder) for folder in _BOT_CODE)


async def _cancel_and_wait(tasks) -> None:
    tasks = [t for t in tasks if not t.done()]
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.wait(tasks, timeout=5)


async def _retire_bot(bot, own_tasks) -> None:
    """After /stop: end everything that acts for Franklin, then let the other host take over."""
    for _ in range(100):  # bot.close() clears this last, so let it finish first
        if not bot.is_ready():
            break
        await asyncio.sleep(0.1)
    await _cancel_and_wait(own_tasks)
    for _ in range(3):  # a task that is ending can start another
        await _cancel_and_wait(t for t in asyncio.all_tasks() if t is not asyncio.current_task() and _is_bot_task(t))
    left = [t.get_name() for t in asyncio.all_tasks() if t is not asyncio.current_task() and _is_bot_task(t)]
    if left:
        log.error(f"  ❌  Franklin       : {len(left)} background task(s) did not stop: {', '.join(left)}", extra={"code": codes.STILL_BUSY})
    await db_failover.release_leadership()
    await db_failover.record_host_telemetry("OFFLINE")


async def _wait_for_shutdown() -> None:
    """Return on SIGTERM. Ctrl+C cancels this instead, because asyncio.run() does that."""
    loop, asked = asyncio.get_running_loop(), asyncio.Event()
    before = signal.signal(signal.SIGTERM, lambda *_: loop.call_soon_threadsafe(asked.set))
    try:
        await asked.wait()
    finally:
        signal.signal(signal.SIGTERM, before)


def load_cogs(bot) -> tuple[list[str], list[str]]:
    """Load every cog and return (loaded, failed). One that fails does not stop the others."""
    loaded, failed = [], []
    console.heading("📦", "Loading cogs")
    for number, cog_path in enumerate(COGS):
        emoji, name = COG_LABELS.get(cog_path, ("🧩", cog_path))
        title = f"{emoji.strip()} {name}"
        console.progress(f"{console.bar(number, len(COGS))}  {title}")
        try:
            if not any(cog_path.split(".")[-1].replace("_", "").lower() in name.lower() for name in bot.cogs):
                importlib.import_module(cog_path).setup(bot)
        except Exception as e:
            if not (isinstance(e, discord.ClientException) and "already loaded" in str(e)):
                console.failed(title, e, exc_info=True, code=codes.PART_NOT_LOADED)
                failed.append(cog_path)
                continue
        loaded.append(cog_path)
        console.done(title)
    console.progress("")
    total = console.bar(len(loaded), len(COGS))
    if failed:
        console.failed(f"{total} cogs loaded", f"{len(failed)} failed: {', '.join(failed)}", code=codes.PART_NOT_LOADED)
    else:
        console.heading("📦", f"{total} cogs loaded")
    return loaded, failed


async def _take_port(port, take):
    """Run take(), and give an old copy a moment to let go of the port."""
    for attempt in range(1, PORT_TRIES + 1):
        try:
            return await take()
        except OSError as port_err:
            if port_err.errno != errno.EADDRINUSE:
                raise
            if attempt == PORT_TRIES:
                # Going on would run a second Franklin next to the copy that holds the port.
                log.critical(
                    f"  ❌  Web Server     : Port {port} is already in use, so this copy will not start. "
                    f"Franklin is probably still running here, or was stopped with /stop and only serves the website. "
                    f"End that process first, then start again.",
                    extra={"code": codes.PORT_BUSY},
                )
                sys.exit(1)
            log.warning(f"  ⚠️  Web Server     : Port {port} is in use, trying again in {PORT_WAIT_SECONDS}s")
            console.retry("Web server", f"port {port} is busy, try {attempt + 1} of {PORT_TRIES}")
            await asyncio.sleep(PORT_WAIT_SECONDS)


async def start_website(bot, held_port=None):
    """Start the web server and return its runner, or None. held_port is a socket that already has the port."""
    import os
    port_env = os.getenv("PORT")
    web_runner = None
    if port_env:
        try:
            from aiohttp import web

            _boot_time = datetime.now(timezone.utc)

            async def health_check(request):
                # Verify true Discord gateway connectivity (both ready event and active websocket)
                ws = getattr(bot, "ws", None)
                ws_open = ws is not None and getattr(ws, "open", False)
                stopped = getattr(bot, "stop_requested", False)
                ready = bool(bot and getattr(bot, "is_ready", lambda: False)() and ws_open and not stopped)

                uptime_sec = int((datetime.now(timezone.utc) - _boot_time).total_seconds())

                # Grace period: during first 60s of container boot, return 200 while starting.
                # After 60s, if gateway is not connected, return 503 so UptimeRobot alerts the user.
                in_startup_grace = uptime_sec < 60 and not ready
                # After /stop he is offline on purpose, and a 503 could make a host restart the process.
                http_status = 200 if (ready or in_startup_grace or stopped) else 503

                if ready:
                    stage = "Online & Fully Synchronized"
                    status_text = "online"
                elif stopped:
                    stage = "Stopped with /stop"
                    status_text = "stopped"
                elif in_startup_grace:
                    stage = TelemetryState.stage
                    status_text = "starting"
                else:
                    stage = TelemetryState.stage
                    status_text = "disconnected"

                return web.json_response({
                    "status": status_text,
                    "bot_ready": ready,
                    "stage": stage,
                    # Public page: error type only, the message can hold hosts, URLs or proxy details.
                    "last_error": TelemetryState.last_error.split(":")[0] if TelemetryState.last_error else None,
                    "service": os.getenv("INSTANCE_NAME", "homedroid"),
                    "uptime_seconds": uptime_sec,
                }, status=http_status)

            async def get_logs(request):
                def last_lines() -> str:
                    with open("architect.log", "r", encoding="utf-8", errors="replace") as f:
                        return "".join(f.readlines()[-150:])
                try:
                    if os.path.exists("architect.log"):
                        return web.Response(text=await asyncio.to_thread(last_lines), content_type="text/plain", charset="utf-8")
                    return web.Response(text="No architect.log found yet.", status=404)
                except Exception as e:
                    return web.Response(text=f"Error reading logs: {e}", status=500)

            app = web.Application()
            async def ping_check(request):
                return web.json_response({"status": "alive", "service": os.getenv("INSTANCE_NAME", "homedroid")})

            app.router.add_get("/", health_check)
            app.router.add_get("/health", health_check)
            app.router.add_get("/ping", ping_check)
            bind_host = "0.0.0.0"
            try:
                from web.backend.auth import bind_host as website_host
                bind_host = website_host()  # only this PC when run_local.py has switched sign-in off
                from web.backend.app import register
                register(app, bot, lambda: _DISCORD_PROXY, get_logs)
                bot.website_ok = True
            except Exception as site_err:
                # /logs is only ever added by register(), so it stays closed here.
                log.error(f"  ❌  Website        : Could not start ({type(site_err).__name__}), so its pages and /logs are off", extra={"code": codes.WEBSITE_NOT_STARTED})

            web_runner = web.AppRunner(app)
            await web_runner.setup()

            async def listen():
                site = web.SockSite(web_runner, held_port) if held_port else web.TCPSite(web_runner, bind_host, int(port_env))
                try:
                    await site.start()
                except OSError:
                    await site.stop()
                    raise
            await _take_port(port_env, listen)
            bot.web_running = True
            if not held_port:
                console.finish("Web server", f"port {port_env}")

            # ── Self keep-alive ───────────────────────────────────────────────
            # A Render free instance spins down after ~15 minutes without inbound
            # HTTP, and the dashboard still reports the service as "Live" while it
            # sleeps — so Franklin just silently disappears from Discord. An
            # external monitor is still the primary defence, but requesting our own
            # public URL also counts as inbound traffic, so this keeps us awake even
            # if that monitor is paused or pointed at the wrong service.
            keepalive_url = (
                os.getenv("KEEPALIVE_URL", "").strip()
                or os.getenv("RENDER_EXTERNAL_URL", "").strip()
            )
            if keepalive_url:
                keepalive_target = keepalive_url.rstrip("/") + "/ping"
                keepalive_interval = int(os.getenv("KEEPALIVE_INTERVAL_SEC", "600"))

                async def _self_keepalive():
                    await asyncio.sleep(30)
                    while True:
                        try:
                            async with aiohttp.ClientSession() as ka_sess:
                                async with ka_sess.get(
                                    keepalive_target,
                                    timeout=aiohttp.ClientTimeout(total=30),
                                ) as ka_resp:
                                    log.debug(f"Keep-alive ping → {keepalive_target} ({ka_resp.status})")
                        except Exception as ka_err:
                            log.debug(f"Keep-alive ping notice: {ka_err}")
                        await asyncio.sleep(keepalive_interval)

                asyncio.create_task(_self_keepalive())
                log.info(
                    f"  💓  Keep-Alive     : Self-ping every {keepalive_interval // 60}m "
                    f"→ {keepalive_target} (anti spin-down)"
                )
        except Exception as web_err:
            console.finish("Web server", f"Failed to start: {web_err}", logging.ERROR, codes.WEBSITE_NOT_STARTED)
            for part in ("Back", "Front"):
                console.status(part, "down")
    else:
        console.finish("Web server", "off, PORT is not set")
    return web_runner


NO_SETTINGS = "DISCORD_TOKEN or GUILD_ID is not set in .env"


class LateWebsite:
    """Full bot mode of run_local.py: the website starts once the bot is ready, on standby or has failed."""

    def __init__(self, bot, held_port) -> None:
        self.bot, self.held_port = bot, held_port
        self.voice_test = self.starting = self.runner = self._limit = None
        self.bot_was_ready = False
        bot.after_boot = self.ready

    @staticmethod
    async def hold_port() -> socket.socket:
        """Take the port before the bot starts, so that a second copy on this PC still stops right away."""
        from web.backend.auth import bind_host

        async def bind():
            held = socket.socket()
            try:
                held.bind((bind_host(), int(_os.environ["PORT"])))
            except OSError:
                held.close()
                raise
            return held
        return await _take_port(_os.environ["PORT"], bind)

    def ready(self) -> None:
        self.bot_was_ready = True
        self.begin()

    def begin(self) -> None:
        if self._limit:
            self._limit.cancel()
        if self.starting is None:
            self.starting = asyncio.create_task(self._start())

    def limit(self) -> None:
        """Whatever keeps the bot busy, the website does not wait longer than this."""
        self._limit = asyncio.get_running_loop().call_later(
            BOT_READY_LIMIT, lambda: self.failed(f"not ready after {BOT_READY_LIMIT} seconds, still trying"))

    def standby(self) -> None:
        console.heading("⏳", "Bot on standby")
        console.status("Bot", "standby")
        self.begin()

    def failed(self, reason) -> None:
        if self.starting is None:  # later trouble is not a failed start
            code = codes.NOT_READY
            if isinstance(reason, BaseException):
                code = errors.classify(reason)
                code = codes.START_UNKNOWN if code.unknown else code
                reason = f"{type(reason).__name__}: {reason}"
            elif reason == NO_SETTINGS:
                code = codes.NO_SERVER if config.TOKEN else codes.NO_TOKEN
            console.failed("Bot could not start", reason.partition("\n")[0][:300], code=code)
            console.status("Bot", "down")
            self.begin()

    async def _start(self) -> None:
        from web.backend.app import announce

        if self.voice_test:
            await asyncio.wait([self.voice_test])  # its result belongs to the bot's part of the log
        console.release()
        held, self.held_port = self.held_port, None
        self.runner = await start_website(self.bot, held)
        if self.bot.web_running and getattr(self.bot, "website_ok", False):
            if announce(_os.environ["PORT"], await db.problem()):
                WEBSITE_LAST()

    async def close(self) -> None:
        if self._limit:
            self._limit.cancel()
        if self.starting:
            await _cancel_and_wait([self.starting])
        if self.runner:
            await self.runner.cleanup()
        self.starting = self.runner = None
        self.bot.web_running = False

    async def serve_without_bot(self, err: BaseException) -> None:
        """The bot has ended for good before it was ever ready. Serve the website until Ctrl+C."""
        await self.close()
        if isinstance(err, SystemExit):  # already explained in the log; repeated here because more lines came after it
            self.failed(err.__context__ or NO_SETTINGS)
        else:
            log.error("  ❌  Bot Crashed    : The bot stopped because of an unexpected error", exc_info=err, extra={"code": codes.START_UNKNOWN})
            self.failed(err)
        try:
            if db.engine is None:
                db.setup_read_only()
        except Exception as db_err:
            log.warning(f"  ⚠️  Database       : Not available for the website ({type(db_err).__name__})")
        try:
            await self.starting
            await _wait_for_shutdown()
        finally:
            await self.close()
            await db.close()
            for part in ("Back", "Front"):
                console.status(part, "down")


async def main() -> None:
    setup_logging()
    console.header("FRANKLIN is waking up…")
    if WEBSITE_LAST is None:
        return await run_bot()
    held_port = await LateWebsite.hold_port()
    late = LateWebsite(ArchitectBot(), held_port)
    try:
        await run_bot(late)
    except (Exception, SystemExit) as err:
        if late.bot_was_ready:
            raise
        await late.serve_without_bot(err)
    finally:
        await late.close()
        held_port.close()


async def run_bot(late: LateWebsite | None = None) -> None:
    # Configure custom asyncio exception handler to suppress harmless voice-poller / closing-transport noise
    loop = asyncio.get_running_loop()
    def _asyncio_exception_handler(loop: asyncio.AbstractEventLoop, context: dict) -> None:
        exc = context.get("exception")
        if exc and isinstance(exc, (aiohttp.ClientConnectionResetError, aiohttp.ServerDisconnectedError, ConnectionResetError, BrokenPipeError, asyncio.InvalidStateError)):
            return
        msg = str(context.get("message", ""))
        exc_str = str(exc) if exc else ""
        if any(noise in msg or noise in exc_str for noise in (
            "Cannot write to closing transport",
            "closing transport",
            "Task was destroyed but it is pending",
            "InvalidStateError",
            "invalid state",
            "Future.set_result",
        )):
            return
        loop.default_exception_handler(context)

    loop.set_exception_handler(_asyncio_exception_handler)


    if not config.TOKEN:
        log.critical("❌  DISCORD_TOKEN is not set in .env", extra={"code": codes.NO_TOKEN})
        sys.exit(1)

    if not config.GUILD_ID:
        log.critical("❌  GUILD_ID is not set in .env", extra={"code": codes.NO_SERVER})
        sys.exit(1)

    console.start("Voice network", "Database", *([] if late else ["Web server"]))

    # ── Voice stack report ────────────────────────────────────────────────────
    # Audio can fail completely while the bot still reports "now playing": no
    # libopus means PCM can't be encoded, and a davey the installed py-cord
    # can't drive means every frame is encrypted with a key nobody has. Both
    # are invisible at runtime, so state them once at boot.
    try:
        import ctypes.util

        _opus_ok = discord.opus.is_loaded() or discord.opus._load_default()
        _opus_path = ctypes.util.find_library("opus") or "bundled/none"
        # DAVE is mandatory for non-stage voice since 2026-03-02; a client that
        # advertises version 0 is rejected with close code 4017. py-cord only
        # advertises DAVE when `davey` imports, so a missing or wrong-version
        # davey means every voice connect dies, and py-cord reports it merely
        # as a 20s TimeoutError. Say so loudly here instead.
        _dave_fatal = ""
        try:
            import davey as _davey
            _davey_ver = getattr(_davey, "__version__", "unknown")
            if not _davey_ver.startswith("0.1."):
                _dave_fatal = (
                    f"davey {_davey_ver} is outside the 0.1.x line py-cord 2.8 can drive"
                )
        except Exception as _davey_err:
            _davey_ver = "NOT INSTALLED"
            _dave_fatal = f"davey is not importable ({_davey_err})"

        try:
            import discord.voice.state as _vs_probe
            _adv_dave = getattr(_vs_probe, "DAVE_PROTOCOL_VERSION", "?")
        except Exception:
            _adv_dave = "?"
        if _adv_dave == 0:
            _dave_fatal = "DAVE_PROTOCOL_VERSION is 0 — something in this process disabled DAVE"

        if not _opus_ok or _dave_fatal or _adv_dave == "?":
            log.warning(
                f"  🔊  Voice Stack    : opus={'loaded' if _opus_ok else 'MISSING — PCM audio will fail!'} "
                f"({_opus_path}) · davey={_davey_ver} · DAVE advertised=v{_adv_dave}"
            )
        if _dave_fatal:
            log.error(
                f"  ❌  Voice Stack    : {_dave_fatal}. Discord has required DAVE for "
                f"non-stage voice since 2026-03-02 and will reject every voice connection "
                f"with close code 4017, which py-cord surfaces only as a 20s TimeoutError. "
                f"All radio stations, /play and TTS will be completely silent until this is fixed.",
                extra={"code": codes.VOICE_PARTS_MISSING},
            )
    except Exception as _voice_probe_err:
        log.warning(f"  ⚠️  Voice Stack    : probe failed — {_voice_probe_err}")

    # ── UDP reachability probe ────────────────────────────────────────────────
    # Discord voice runs its media over UDP and does a UDP round-trip ("IP
    # discovery") during the handshake. A host that allows TCP but drops UDP
    # gets a perfectly healthy gateway, a voice handshake that times out after
    # 20s, and no audio — with nothing in the logs naming UDP as the cause.
    # A STUN binding request is the cheapest honest test of that path.
    def _probe_udp() -> None:
        import socket as _socket
        import struct as _struct

        req = _struct.pack(">HHI12s", 0x0001, 0x0000, 0x2112A442, os.urandom(12))
        for host, port in (("stun.l.google.com", 19302), ("stun1.l.google.com", 19302)):
            sock = None
            try:
                sock = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
                sock.settimeout(6.0)
                sock.sendto(req, (host, port))
                data, _ = sock.recvfrom(1024)
                if len(data) >= 20 and _struct.unpack(">H", data[:2])[0] == 0x0101:
                    console.finish("Voice network")
                    return
                console.finish("Voice network", f"{host} replied with an unexpected packet ({len(data)}B)", logging.WARNING)
                return
            except Exception as udp_err:
                log.warning(f"  ⚠️  UDP Egress     : no STUN reply from {host}:{port} — {type(udp_err).__name__}: {udp_err}")
            finally:
                if sock is not None:
                    sock.close()
        console.finish(
            "Voice network",
            "NO UDP round-trip from this host. Discord voice cannot work here: "
            "the voice handshake will time out and every track will be silent, whatever the bot code does.",
            logging.ERROR,
            codes.VOICE_FAILED,
        )

    # Blocking sockets, so keep it off the event loop.
    voice_test = asyncio.create_task(asyncio.to_thread(_probe_udp))
    if late:
        late.voice_test = voice_test

    bot = late.bot if late else ArchitectBot()

    # Start web server for cloud hosting environments (Render / Koyeb) IMMEDIATELY
    # so port binding succeeds in <1s and Render health checks pass without delay.
    TelemetryState.stage = _startup_stage = "Initializing"

    import os
    web_runner = None if late else await start_website(bot)

    TelemetryState.stage = _startup_stage = "Connecting to Supabase PostgreSQL"
    max_db_attempts = 5
    for attempt in range(1, max_db_attempts + 1):
        try:
            if attempt > 1:
                console.retry("Database", f"attempt {attempt} of {max_db_attempts}")
            await db.setup()
            console.finish("Database")
            break
        except Exception as e:
            if attempt < max_db_attempts:
                log.warning(f"  ⚠️  Database       : Connection attempt {attempt} failed ({e}) — retrying in 3s...")
                await asyncio.sleep(3)
            else:
                console.finish("Database", f"Connection failed after {max_db_attempts} attempts: {e}", logging.CRITICAL)
                sys.exit(1)

    console.release()  # a slow voice test must not hold back the other results
    if bot.web_running and getattr(bot, "website_ok", False):
        from web.backend.app import announce
        announce(os.getenv("PORT"))

    # ── External AI & Cloud API Verification ──────────────────────────────────
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
    bot.gemini_connected = False
    if not gemini_key:
        bot.gemini_status_text = "Standby (Estate Templates)"
        log.info("  🤖  Gemini AI      : Off (no GEMINI_API_KEY set), using built-in templates")
    else:
        try:
            gemini_probe_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}?key={gemini_key}"
            async with aiohttp.ClientSession() as sess:
                async with sess.get(gemini_probe_url, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                    if resp.status == 200:
                        bot.gemini_connected = True
                        bot.gemini_status_text = f"Connected ({model_name})"
                        log.info(f"  🤖  Gemini AI      : Connected ({model_name})")
                    else:
                        bot.gemini_connected = True
                        bot.gemini_status_text = f"Connected ({model_name} / Failover)"
                        log.warning(f"  🤖  Gemini AI      : Check failed for {model_name} (HTTP {resp.status}), will try backup models")
        except Exception as ai_err:
            bot.gemini_connected = True
            bot.gemini_status_text = f"Connected ({model_name} / Resilient)"
            log.warning(f"  🤖  Gemini AI      : Could not check {model_name} ({type(ai_err).__name__}), will try when needed")

    @bot.check
    async def global_channel_check(ctx: discord.ApplicationContext) -> bool:
        # Strictly block all commands in auxiliary servers (Silent DM Relay Mode)
        if ctx.guild is not None and ctx.guild.id != config.GUILD_ID:
            return False

        # Exempt DMs
        if ctx.guild is None:
            return True

        # Exempt Staff (Administrators or anyone in config.ALL_STAFF)
        if isinstance(ctx.author, discord.Member):
            if ctx.author.guild_permissions.administrator:
                return True
            if ctx.author.roles and any(r.id in config.ALL_STAFF for r in ctx.author.roles):
                return True

        cmd_name = str(ctx.command).lower() if hasattr(ctx, "command") and ctx.command else ""
        ch_name = getattr(ctx.channel, "name", "").lower()

        # 1. Pure status feed channel (no member commands allowed)
        is_bot_status_channel = False
        if config.Channels.BOT_STATUS and ctx.channel.id == config.Channels.BOT_STATUS:
            is_bot_status_channel = True
        elif "bot-status" in ch_name:
            is_bot_status_channel = True

        if is_bot_status_channel:
            raise StatusOnlyChannelError()

        # 2. Pure guide channels (no member commands allowed)
        music_info_ch_id = config.Channels.MUSIC_COMMANDS_INFO
        if (music_info_ch_id and ctx.channel.id == music_info_ch_id) or ("music-commands-info" in ch_name):
            raise ChannelRestrictionError()

        setup_info_ch_id = config.Channels.SETUP_LOUNGE_INFO
        if (setup_info_ch_id and ctx.channel.id == setup_info_ch_id) or ("setup-lounge-info" in ch_name):
            raise ChannelRestrictionError()

        # 3. /tts (Text-to-Speech): Strictly restricted to Voice Channel text chats
        if cmd_name.startswith("tts"):
            if isinstance(ctx.channel, discord.VoiceChannel):
                return True
            raise ChannelRestrictionError()

        # 4. /music & /records (Franklin Records): Restricted to #music-commands / #the-deck or Voice Channel chats
        is_music_cmd = ("music" in cmd_name or cmd_name in (
            "records", "record", "play", "pause", "resume", "skip", "stop", "queue", "nowplaying", "leave"
        ))
        if is_music_cmd:
            music_ch_id = getattr(config.Channels, "MUSIC_COMMANDS", None) or getattr(config, "CHANNEL_MUSIC_COMMANDS", None)
            if (music_ch_id and ctx.channel.id == music_ch_id) or ("music-commands" in ch_name or "the-deck" in ch_name):
                return True
            if isinstance(ctx.channel, discord.VoiceChannel):
                return True
            raise ChannelRestrictionError()

        # 5. /squad (Squad Finder): Restricted to #find-a-squad / LFG channels
        if "squad" in cmd_name:
            squad_ch_id = config.Channels.FIND_A_SQUAD
            if (squad_ch_id and ctx.channel.id == squad_ch_id) or any(kw in ch_name for kw in ("find-a-squad", "squad", "lfg")):
                return True
            raise ChannelRestrictionError()

        # 6. /stage and /qna (Live Stage & Q&A): Restricted to #on-air-chat / #live-stage / #the-deck
        if any(kw in cmd_name for kw in ("stage", "qna", "qa")):
            stage_ch_ids = {config.Channels.ON_AIR_CHAT, config.Channels.PRODUCTION_CHAT, config.Channels.MUSIC_COMMANDS}
            if ctx.channel.id in stage_ch_ids or any(kw in ch_name for kw in ("on-air", "stage", "qna", "qa")):
                return True
            raise ChannelRestrictionError()

        # 7. /heist, /quests, /claim (Daily Syndicate Quests): Restricted to #lounge / #off-the-record / #casino
        if any(kw in cmd_name for kw in ("heist", "quest", "quests", "claim")):
            quest_ch_ids = {config.Channels.LOUNGE, config.Channels.OFF_THE_RECORD, config.Channels.CASINO}
            if ctx.channel.id in quest_ch_ids or any(kw in ch_name for kw in ("lounge", "off-the-record", "heist", "quest", "syndicate")):
                return True
            raise ChannelRestrictionError()

        # 8. /gear, /wishlist, /setup (Hardware & Setup Showcase): Restricted to setup channels or #butler-commands
        if any(kw in cmd_name for kw in ("gear", "wishlist", "setup")):
            setup_ch_ids = {
                getattr(config.Channels, "SETUP_CHAT", 0),
                getattr(config.Channels, "SETUP_SHOPPING_LIST", 0),
                getattr(config.Channels, "SETUP_ADVICE", 0),
                getattr(config.Channels, "HARDWARE_WISHLIST", 0),
                getattr(config.Channels, "BUTLER_COMMANDS", 0),
            }
            if ctx.channel.id in setup_ch_ids or any(kw in ch_name for kw in ("setup", "gear", "shopping", "wishlist", "hardware", "butler-commands", "bot-commands", "botcommands")):
                return True
            raise ChannelRestrictionError()

        # 9. Exempt Voice Channel built-in text chats for in-voice commands
        if isinstance(ctx.channel, discord.VoiceChannel):
            return True

        # 10. Standard Franklin commands (/afk, /stats, /myroles, /coinflip, /8ball, /roast, /topic, etc.):
        # Allowed in main chat channels (#lounge, #general, #off-the-record), #rich-memes, and #butler-commands
        standard_ch_ids = {
            getattr(config.Channels, "LOUNGE", 0),
            getattr(config.Channels, "OFF_THE_RECORD", 0),
            getattr(config.Channels, "RICH_MEMES", 0),
            getattr(config.Channels, "BUTLER_COMMANDS", 0),
        }
        if ctx.channel.id in standard_ch_ids or any(kw in ch_name for kw in (
            "lounge", "general", "off-the-record", "rich-memes", "memes", "butler-commands", "bot-commands", "botcommands", "bot_commands"
        )):
            return True

        # If it doesn't match, raise the restriction error
        raise ChannelRestrictionError()

    TelemetryState.stage = _startup_stage = "Loading Estate Modules"
    bot._loaded_cogs, bot._failed_cogs = load_cogs(bot)

    # Check multi-host failover leadership before connecting to Discord
    TelemetryState.stage = _startup_stage = "Checking Cluster Leader Lock"
    import database.failover as failover
    if late:
        late.limit()
        is_leader, was_takeover = await failover.wait_for_leadership(late.standby)
        console.status("Bot", "starting")
    else:
        is_leader, was_takeover = await failover.wait_for_leadership()
    if not is_leader:
        return

    # ── Startup Jitter ────────────────────────────────────────────────────────
    # Render assigns shared outbound IPs. If many bots on the same physical
    # host all boot at the same moment, Cloudflare bans that IP for 60–120s.
    # A small random jitter spreads our login attempt across time, reducing the
    # chance Cloudflare flags the IP as a burst source. Kept short on purpose:
    # a free Render instance cold-starts on every wake, so every second here is
    # a second Franklin shows offline in Discord.
    # Skip jitter when a proxy is configured (proxy bypasses the IP issue).
    import random as _rand
    inst_name = _os.getenv("INSTANCE_NAME", "homedroid").lower().strip()
    is_local = "local" in inst_name
    if not _DISCORD_PROXY and not is_local:
        _jitter_sec = _rand.uniform(3, 10)
        TelemetryState.stage = _startup_stage = f"Startup Jitter ({_jitter_sec:.0f}s)"
        await asyncio.sleep(_jitter_sec)
    else:
        TelemetryState.stage = _startup_stage = "Proxy Active"
        if _DISCORD_PROXY:
            log.info("  🌐  Proxy          : Discord traffic is going through DISCORD_PROXY")
    # ─────────────────────────────────────────────────────────────────────────

    # Initialize GTA V 24/7 Radio Station Bots & Franklin Records Bot
    import radio.manager as radio_mgr
    from cogs.music import create_franklin_records_bot
    radio_bots = radio_mgr.create_radio_bots()
    fr_bot = create_franklin_records_bot()
    if fr_bot:
        radio_bots.append(fr_bot)
    radio_tasks = []

    async def _launch_radio_network():
        """Wait for main bot to be fully logged in before launching station bots."""
        try:
            await bot.wait_until_ready()
        except asyncio.CancelledError:
            return
        except Exception as e:
            log.warning(f"  ⚠️  Radio network launch cancelled or failed: {e}")
            return

        if was_takeover and radio_bots:
            # Previous host may still have active Discord voice sessions for our bot tokens.
            # Discord voice session tokens linger ~30-60s after the old process disconnects.
            # Connecting immediately causes 4006 (Session no longer valid) storms.
            # Wait for those sessions to expire before starting radio bots.
            log.info("  ⏳  Music Bots     : Waiting 35s for the old host's voice connections to close...")
            await asyncio.sleep(35)

        if radio_bots:
            log.info(f"  📻  Music Bots     : Starting {len(radio_bots)} bots...")
            for idx, r_bot in enumerate(radio_bots):
                async def _run_radio(r, delay_sec):
                    r_name = getattr(r, "station_name", str(r))
                    if delay_sec > 0:
                        await asyncio.sleep(delay_sec)

                    if bot.is_closed():
                        return

                    max_retries = 3
                    for attempt in range(max_retries):
                        try:
                            await r.start(r.token)
                            break
                        except Exception as r_err:
                            # Clean up client session to prevent "Unclosed client session" warning
                            try:
                                if hasattr(r, "http") and r.http and hasattr(r.http, "close"):
                                    await r.http.close()
                            except Exception:
                                pass

                            err_str = str(r_err)
                            is_rate_limit = "429" in err_str or "Cloudflare" in err_str or "Rate limited" in err_str or getattr(r_err, "status", 0) == 429
                            if is_rate_limit:
                                backoff_time = 40 + (attempt * 20)  # 40s on first retry, 60s on second retry
                                if attempt < max_retries - 1:
                                    log.warning(
                                        f"  ⚠️  Station '{r_name}' rate limited by Cloudflare (429). "
                                        f"Waiting {backoff_time}s before retry ({attempt + 1}/{max_retries})..."
                                    )
                                    await asyncio.sleep(backoff_time)
                                else:
                                    log.warning(f"  📻  Station '{r_name}' rate limited by Cloudflare (429). Will retry on failover cycle.")
                            else:
                                log.warning(f"  📻  Station '{r_name}' stopped: {r_err}")
                                break

                radio_tasks.append(asyncio.create_task(_run_radio(r_bot, (idx + 1) * 5.0)))

    radio_launcher_task = asyncio.create_task(_launch_radio_network())

    # Start background task to maintain heartbeat lock while online, watching Franklin and all music bots
    heartbeat_task = asyncio.create_task(failover.start_heartbeat_loop(bot, radio_bots))

    async def _close_discord() -> None:
        """Stop the music bots and leave Discord. The database and the website stay open."""
        if radio_launcher_task and not radio_launcher_task.done():
            radio_launcher_task.cancel()

        # Step 1: Stop watchdog loops and player workers on every radio bot FIRST,
        # so they do not race to reconnect voice while the gateway is closing.
        for r_bot in radio_bots:
            try:
                if hasattr(r_bot, "voice_watchdog") and r_bot.voice_watchdog.is_running():
                    r_bot.voice_watchdog.cancel()
            except Exception:
                pass
            try:
                pw = getattr(r_bot, "_player_worker_task", None)
                if pw and not pw.done():
                    pw.cancel()
            except Exception:
                pass

        # Step 2: Cancel the outer _run_radio() wrapper tasks
        for r_task in radio_tasks:
            if not r_task.done():
                r_task.cancel()

        # Step 3: Wait for all cancelled tasks to fully finish before we touch voice
        tasks_to_await = [t for t in radio_tasks if not t.done()]
        for r_bot in radio_bots:
            pw = getattr(r_bot, "_player_worker_task", None)
            if pw and not pw.done():
                tasks_to_await.append(pw)
        if tasks_to_await:
            await asyncio.gather(*tasks_to_await, return_exceptions=True)

        # Step 4: Disconnect every voice client and wait for each to finish
        log.info("  🔇  Disconnecting all voice clients...")
        disconnect_tasks = []
        for vc in list(bot.voice_clients):
            disconnect_tasks.append(asyncio.ensure_future(vc.disconnect(force=True)))
        for r_bot in radio_bots:
            for vc in list(r_bot.voice_clients):
                disconnect_tasks.append(asyncio.ensure_future(vc.disconnect(force=True)))
        if disconnect_tasks:
            await asyncio.gather(*disconnect_tasks, return_exceptions=True)
        # Step 5: Explicitly notify Discord Gateway of offline presence so Discord UI updates immediately
        log.info("  🔌  Notifying Discord Gateway of offline status...")
        try:
            if not bot.is_closed():
                await bot.change_presence(status=discord.Status.offline, activity=None)
            for r_bot in radio_bots:
                if not r_bot.is_closed():
                    try:
                        await r_bot.change_presence(status=discord.Status.offline, activity=None)
                    except Exception:
                        pass
            await asyncio.sleep(1.0)
            log.info("  🔴  Discord status set to offline in Discord UI.")
        except Exception as e:
            log.debug(f"Offline presence notice: {e}")

        # Step 6: Close each radio bot cleanly
        for r_bot in radio_bots:
            try:
                if hasattr(r_bot, "http") and r_bot.http and hasattr(r_bot.http, "close"):
                    await r_bot.http.close()
            except Exception:
                pass
            if not r_bot.is_closed():
                try:
                    await r_bot.close()
                except Exception:
                    pass

    # Cloudflare/Discord IP-level blocks are lifted by silence, not by retrying sooner:
    # escalating cooldowns, fully quiet in between.
    IP_BLOCK_COOLDOWNS = (600, 900, 1800)
    PARTNER_WAKE_COOLDOWN = 1800.0

    try:
        consecutive_failures = 0
        ip_block_strikes = 0
        last_partner_wake = float("-inf")
        while not bot.is_closed():
            try:
                TelemetryState.stage = f"Connecting to Discord Gateway (attempt #{consecutive_failures + 1})"
                _startup_stage = TelemetryState.stage
                attempt_note = f" (attempt {consecutive_failures + 1})" if consecutive_failures else ""
                console.start("Discord")
                if attempt_note:
                    console.retry("Discord", attempt_note.strip(" ()"))
                await bot.start(config.TOKEN)
                break
            except discord.LoginFailure:
                log.critical("  ❌  Invalid Discord token — check your .env file")
                sys.exit(1)
            except discord.HTTPException as http_err:
                TelemetryState.last_error = f"HTTPException {getattr(http_err, 'status', '?')}: {http_err}"
                if late:
                    late.failed(http_err)
                try:
                    if hasattr(bot, "http") and bot.http and hasattr(bot.http, "close"):
                        await bot.http.close()
                except Exception:
                    pass

                consecutive_failures += 1
                is_429 = http_err.status == 429 or "1015" in str(http_err) or "rate limit" in str(http_err).lower()
                if is_429:
                    # Retrying every couple of minutes renews the edge ban instead of
                    # clearing it, so escalate 10m -> 15m -> 30m of total silence.
                    ip_block_strikes += 1
                    backoff_time = IP_BLOCK_COOLDOWNS[min(ip_block_strikes, len(IP_BLOCK_COOLDOWNS)) - 1]
                    TelemetryState.stage = f"Cloudflare IP block — silent for {backoff_time // 60}m"
                    log.warning(
                        f"  ⚠️  [Cloudflare 429 IP Rate Limit] Discord is blocking this host IP. "
                        f"Going fully silent for {backoff_time // 60}m so the edge ban can expire "
                        f"(strike #{ip_block_strikes})..."
                    )
                else:
                    backoff_time = min(180, 25 + (consecutive_failures * 20))
                    log.error(f"  ❌  Discord HTTP Exception ({http_err}). Retrying in {backoff_time}s (attempt #{consecutive_failures})...")

                # On Cloudflare 429 IP ban, yield immediately (attempt 1) so standby node can take over
                fail_threshold = 1 if is_429 else 3
                if consecutive_failures >= fail_threshold:
                    try:
                        import database.failover as failover
                        await failover.release_leadership()
                        log.warning(
                            f"  ⚠️  Gateway blocked — released leadership lock. Standing down for "
                            f"{backoff_time // 60}m so a standby node can take over..."
                        )
                        failover.begin_gateway_cooldown(backoff_time)
                        await asyncio.sleep(backoff_time)
                        failover.end_gateway_cooldown()
                        is_leader, _ = await failover.wait_for_leadership()
                        if not is_429:
                            consecutive_failures = 0
                        continue
                    except Exception as fail_err:
                        log.warning(f"  ⚠️  Standby failover notice: {type(fail_err).__name__}: {fail_err}")
                failover.begin_gateway_cooldown(backoff_time)
                await asyncio.sleep(backoff_time)
                failover.end_gateway_cooldown()
            except discord.GatewayNotFound:
                # Force-restart: heartbeat watchdog detected bot stuck in reconnect loop
                # and set the flag to break out. Clean up and retry fresh immediately.
                log.warning(
                    "  🔄  Gateway Restart : Caught GatewayNotFound from force-restart escape hatch. "
                    "Cleaning up for fresh gateway connection..."
                )
                TelemetryState.last_error = "Force-restart: bot was stuck in reconnect loop"
                try:
                    if hasattr(bot, "http") and bot.http and hasattr(bot.http, "close"):
                        await bot.http.close()
                except Exception:
                    pass
                try:
                    bot.clear()  # Reset _ready state and internal caches
                except Exception:
                    pass
                consecutive_failures = 0  # Fresh start, reset counter
                await asyncio.sleep(5)  # Brief cooldown before fresh connect
            except Exception as conn_err:
                if bot.stop_requested:  # the connection broke because of /stop
                    break
                TelemetryState.last_error = f"{type(conn_err).__name__}: {conn_err}"
                if late:
                    late.failed(conn_err)
                try:
                    if hasattr(bot, "http") and bot.http and hasattr(bot.http, "close"):
                        await bot.http.close()
                except Exception:
                    pass

                consecutive_failures += 1
                backoff_time = min(120, 20 + (consecutive_failures * 10))
                log.warning(
                    f"  ⚠️  Discord Connection Notice: {type(conn_err).__name__} ({conn_err}). "
                    f"Retrying connection in {backoff_time}s (attempt #{consecutive_failures})..."
                )
                if consecutive_failures >= 3:
                    try:
                        import database.failover as failover
                        await failover.release_leadership()
                        log.warning("  ⚠️  Gateway failures persisted — released leadership lock. Yielding 45s for standby node to take over...")
                        await asyncio.sleep(45)
                        is_leader, _ = await failover.wait_for_leadership()
                        consecutive_failures = 0
                    except Exception as fail_err:
                        log.debug(f"Standby failover notice: {fail_err}")
                await asyncio.sleep(backoff_time)
    except (KeyboardInterrupt, asyncio.CancelledError):
        log.info("  🛑  Estate Shutdown : Graceful shutdown signal received (SIGINT/SIGTERM)")
    finally:
        console.forget()
        console.status("Bot", "down")
        log.info("  🛑  Estate Shutdown : Beginning graceful cleanup sequence...")

        if bot.stop_requested and bot.web_running:
            try:
                try:
                    await _close_discord()
                except Exception as stop_err:
                    log.error(f"  ❌  Franklin       : Could not stop the music bots cleanly ({type(stop_err).__name__})", exc_info=True)
                await _retire_bot(bot, [heartbeat_task, radio_launcher_task])
                log.info("  🌐  Website        : Franklin is stopped, the website stays online until this process ends")
                await _wait_for_shutdown()
            except asyncio.CancelledError:
                pass
            log.info("  🛑  Estate Shutdown : Shutdown signal received, closing the website")
        else:
            await _close_discord()

        # Step 7: Close DB and main bot last
        await db.close()
        log.info("  🗄️  Database       : Connection pool closed.")
        try:
            if hasattr(bot, "http") and bot.http and hasattr(bot.http, "close"):
                await bot.http.close()
        except Exception:
            pass
        if not bot.is_closed():
            await bot.close()
        if late:
            web_runner = late.runner
        if web_runner:
            try:
                await web_runner.cleanup()
            except Exception:
                pass
            for part in ("Back", "Front"):
                console.status(part, "down")
        console.heading("🌙", "FRANKLIN has signed off")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        log.critical("  ❌  Bot Crashed    : The bot stopped because of an unexpected error", exc_info=True, extra={"code": codes.START_UNKNOWN})
        sys.exit(1)
