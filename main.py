# ============================================================
#  THE ARCHITECT BOT — main.py
# ============================================================

import asyncio
import logging
import sys
import traceback
import importlib
import warnings
from datetime import datetime, timezone, timedelta

# Suppress PyNaCl voice warning — we don't use voice in this bot
warnings.filterwarnings("ignore", message="PyNaCl is not installed")

import discord
import colorlog

import config
import database.db as db

from discord.ext import commands

# Custom exception for channel-specific command restrictions
class ChannelRestrictionError(commands.CheckFailure):
    pass

class StatusOnlyChannelError(commands.CheckFailure):
    pass

class StatusCommandRestrictedError(commands.CheckFailure):
    pass



def setup_logging() -> None:
    handler = colorlog.StreamHandler()
    handler.setFormatter(colorlog.ColoredFormatter(
        "%(log_color)s[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        log_colors={
            "DEBUG":    "cyan",
            "INFO":     "green",
            "WARNING":  "yellow",
            "ERROR":    "red",
            "CRITICAL": "bold_red",
        }
    ))

    # Filter out transient / noisy Py-Cord warnings
    class VoiceStateFilter(logging.Filter):
        def filter(self, record):
            msg = record.getMessage()
            if "is waiting to be set as running" in msg:
                return False
            if "PyNaCl" in msg:
                return False
            return True

    logging.basicConfig(
        level=logging.INFO,
        handlers=[
            handler,
            logging.FileHandler("architect.log", encoding="utf-8"),
        ]
    )
    for _noisy_logger in (
        "discord.client",
        "discord.voice.state",
        "discord.voice_client",
        "discord.gateway",
    ):
        logging.getLogger(_noisy_logger).addFilter(VoiceStateFilter())


log = logging.getLogger("architect")

COGS = [
    "cogs.welcome",
    "cogs.leveling",
    "cogs.roles",
    "cogs.moderation",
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
    "cogs.setups",
    "cogs.tts",
    "cogs.music",
]

COG_LABELS = {
    "cogs.welcome":       ("👋", "Welcome"),
    "cogs.leveling":      ("⚔️ ", "Leveling"),
    "cogs.roles":         ("💎", "Roles"),
    "cogs.moderation":    ("🛡️ ", "Moderation"),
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
    "cogs.setups":        ("🖥️", "Setups"),
    "cogs.tts":           ("🎤", "TTS"),
    "cogs.music":         ("📻", "Music Controller"),
}


class ArchitectBot(discord.Bot):

    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True

        super().__init__(
            intents=intents,
            debug_guilds=[config.GUILD_ID] if config.GUILD_ID else None,
        )
        self.boot_timestamp: int = int(datetime.now(timezone.utc).timestamp())

    async def on_ready(self) -> None:
        ist_tz = timezone(timedelta(hours=5, minutes=30))
        now = datetime.now(ist_tz).strftime("%Y-%m-%d %I:%M %p IST")
        log.info("╔════════════════════════════════════════════════╗")
        log.info("║           THE ARCHITECT BOT  ⚙️                ║")
        log.info("║         The Richmen's Estate — Online          ║")
        log.info("╠════════════════════════════════════════════════╣")
        log.info(f"║  🤖  {str(self.user):<42}║")
        log.info(f"║  🆔  {str(self.user.id):<42}║")
        log.info(f"║  🏛️   Guilds Connected : {len(self.guilds):<24}║")
        log.info(f"║  🧩  Cogs Loaded      : {len(self.cogs):<24}║")
        log.info(f"║  🕐  Started          : {now:<24}║")
        log.info("╚════════════════════════════════════════════════╝")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="over the Richmen's Estate"
            )
        )

        # Send boot online announcements
        now_timestamp = int(datetime.now(timezone.utc).timestamp())
        for guild in self.guilds:
            if guild.id != config.GUILD_ID:
                continue

            # 1. Post to GRAND ENTRANCE channel (only if the channel is empty)
            welcome_ch = guild.get_channel(config.Channels.GRAND_ENTRANCE)
            if welcome_ch:
                try:
                    # Check if the welcome channel is completely empty
                    recent_messages = await welcome_ch.history(limit=1).flatten()
                    if not recent_messages:
                        embed = discord.Embed(
                            title="⚡  Franklin is Online  🏛️",
                            description=(
                                "Greetings, esteemed members of The Richmen's Estate! 👑\n\n"
                                "The Master Controller is fully operational, online, and actively watching over the estate. ✨"
                            ),
                            colour=0xC9A84C,
                        )
                        # Gold estate gates welcome GIF
                        embed.set_image(url=config.BOT_ONLINE_GIF)
                        embed.set_footer(text="The Richmen's · Est. 2024")
                        await welcome_ch.send(embed=embed)
                        log.info("Posted welcome online announcement to #grand-entrance (channel was empty)")
                    else:
                        log.info("Skipped welcome online announcement to #grand-entrance (channel is not empty)")
                except Exception as e:
                    log.error(f"Failed to send welcome online announcement: {e}")

            # 2. Post to BOT LOGS channel (Records Room category)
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
                    # Find Records Room category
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
                    log.info(f"Dynamically created bot-logs channel: {bot_logs_ch.id}")
                except Exception as e:
                    log.error(f"Failed to dynamically create bot-logs channel: {e}")

            if bot_logs_ch:
                try:
                    import database.failover as failover
                    host_emoji, display_name = failover.get_instance_display()

                    log_embed = discord.Embed(
                        title="🤖  System Boot Successful  ⚙️",
                        description=(
                            f"**Status:** Online & Fully Operational 🟢\n"
                            f"**Guild:** The Richmen's Estate 🏛️\n"
                            f"**Boot Time:** <t:{now_timestamp}:F> (<t:{now_timestamp}:R>) 📅\n"
                            f"**Cogs Active:** {len(self.cogs)} loaded successfully 🧩\n"
                            f"**Hosting Server:** {host_emoji} {display_name}"
                        ),
                        colour=0xC9A84C,
                    )
                    log_embed.set_footer(text="The Richmen's System Logs · Est. 2024")
                    await bot_logs_ch.send(embed=log_embed)
                    log.info(f"Posted system boot log to #{bot_logs_ch.name}")
                except Exception as e:
                    log.error(f"Failed to send bot-logs online announcement: {e}")

            # 3. Ensure BOT STATUS channel exists (Records Room category)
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
                        topic="Live status of all Estate bots and cluster nodes. Use /status here.",
                        reason="Automated: Creating bot-status channel under Records Room"
                    )
                    log.info(f"Dynamically created bot-status channel: {bot_status_ch.id}")
                except Exception as e:
                    log.error(f"Failed to dynamically create bot-status channel: {e}")

            # 4. Auto-post Music Command Guide if #music-commands-info is empty
            music_info_ch_id = config.Channels.MUSIC_COMMANDS_INFO or 1503441871395881080
            music_info_ch = guild.get_channel(music_info_ch_id)
            if not music_info_ch:
                music_info_ch = discord.utils.get(guild.text_channels, name="music-commands-info")
            if music_info_ch:
                try:
                    hist = await music_info_ch.history(limit=2).flatten()
                    if not hist:
                        from cogs.music import build_music_commands_info_embeds
                        embeds = build_music_commands_info_embeds()
                        await music_info_ch.send(embeds=embeds)
                        log.info(f"Auto-posted Music System Guide to #{music_info_ch.name} ({music_info_ch.id})")
                except Exception as mi_err:
                    log.error(f"Failed to auto-post music guide: {mi_err}")


    async def on_application_command_error(
        self,
        ctx: discord.ApplicationContext,
        error: discord.DiscordException,
    ) -> None:
        original_error = getattr(error, "original", error)

        # Check if the interaction has expired or is already acknowledged/invalid
        is_expired_or_ack = False
        for err in (original_error, error):
            if isinstance(err, (discord.NotFound, discord.HTTPException)):
                if getattr(err, "code", None) in (10062, 40060):
                    is_expired_or_ack = True
                    break

        if is_expired_or_ack:
            log.warning(f"Interaction expired, already acknowledged, or not found for command /{ctx.command}")
            return

        from utils.checks import (
            StaffRestrictionError,
            ModeratorRestrictionError,
            GodfatherRestrictionError,
        )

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
                    description=f"The {mention} channel is strictly reserved for the `/status` command.\nPlease run other bot commands in {butler_mention}.",
                    colour=0xE74C3C,
                )
            elif isinstance(original_error, StatusCommandRestrictedError):
                bot_status_ch = None
                if config.Channels.BOT_STATUS:
                    bot_status_ch = ctx.guild.get_channel(config.Channels.BOT_STATUS)
                if not bot_status_ch:
                    bot_status_ch = discord.utils.get(ctx.guild.text_channels, name="bot-status") or discord.utils.get(ctx.guild.text_channels, name="🤖・bot-status")
                mention = bot_status_ch.mention if bot_status_ch else "#bot-status"
                embed = discord.Embed(
                    title="🤖  Command Restricted to Bot Status Channel",
                    description=f"The `/status` command can **only** be executed in the {mention} channel.",
                    colour=0xC9A84C,
                )
            elif isinstance(original_error, ChannelRestrictionError):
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
            elif isinstance(original_error, StaffRestrictionError):
                embed = discord.Embed(
                    title="🚫  Access Denied",
                    description="This command is for staff only.",
                    colour=0xE74C3C,
                )
            elif isinstance(original_error, ModeratorRestrictionError):
                embed = discord.Embed(
                    title="🚫  Access Denied",
                    description="This command requires Moderator rank or above.",
                    colour=0xE74C3C,
                )
            elif isinstance(original_error, GodfatherRestrictionError):
                embed = discord.Embed(
                    title="🚫  Access Denied",
                    description="This command is restricted to The Godfather only.",
                    colour=0xE74C3C,
                )
            elif isinstance(error, discord.errors.CheckFailure):
                embed = discord.Embed(
                    title="🚫  Access Denied",
                    description="You don't have the required rank to use this command.",
                    colour=0xE74C3C,
                )
            else:
                if hasattr(original_error, "__traceback__") and original_error.__traceback__:
                    log.error(f"Command error in /{ctx.command}: {original_error}", exc_info=original_error)
                elif hasattr(error, "__traceback__") and error.__traceback__:
                    log.error(f"Command error in /{ctx.command}: {error}", exc_info=error)
                else:
                    log.error(f"Command error in /{ctx.command}: {original_error}")
                embed = discord.Embed(
                    title="Something Went Wrong",
                    description="An unexpected error occurred.",
                    colour=0xE74C3C,
                )

            if embed:
                if ctx.interaction.response.is_done():
                    await ctx.followup.send(embed=embed, ephemeral=True)
                else:
                    await ctx.respond(embed=embed, ephemeral=True)
        except discord.NotFound:
            log.warning(f"Interaction expired or not found handling error for command /{ctx.command}")
        except Exception as e:
            log.error(f"Failed to handle error for command /{ctx.command}: {e}", exc_info=e)



async def main() -> None:
    setup_logging()

    if not config.TOKEN:
        log.critical("❌  DISCORD_TOKEN is not set in .env")
        sys.exit(1)

    if not config.GUILD_ID:
        log.critical("❌  GUILD_ID is not set in .env")
        sys.exit(1)

    log.info("╔════════════════════════════════════════════════╗")
    log.info("║                                                ║")
    log.info("║        ⚙️   THE ARCHITECT BOT   ⚙️             ║")
    log.info("║         Master Controller — Booting Up        ║")
    log.info("║                                                ║")
    log.info("╚════════════════════════════════════════════════╝")
    log.info(f"  🏛️   Guild ID  : {config.GUILD_ID}")

    log.info("  🗄️   Connecting to database...")
    try:
        await db.setup()
        log.info("  ✅  Database connected and tables verified")
    except Exception as e:
        log.critical(f"  ❌  Database connection failed: {e}")
        sys.exit(1)

    bot = ArchitectBot()

    @bot.check
    async def global_channel_check(ctx: discord.ApplicationContext) -> bool:
        # Exempt DMs
        if ctx.guild is None:
            return True

        # Exempt Staff (Administrators or anyone in config.ALL_STAFF)
        if isinstance(ctx.author, discord.Member):
            if ctx.author.guild_permissions.administrator:
                return True
            import config
            if ctx.author.roles and any(r.id in config.ALL_STAFF for r in ctx.author.roles):
                return True

        cmd_name = str(ctx.command).lower() if hasattr(ctx, "command") and ctx.command else ""

        # Check if this is the bot-status channel
        is_bot_status_channel = False
        if config.Channels.BOT_STATUS and ctx.channel.id == config.Channels.BOT_STATUS:
            is_bot_status_channel = True
        elif hasattr(ctx.channel, "name") and ctx.channel.name and "bot-status" in ctx.channel.name.lower():
            is_bot_status_channel = True

        # In bot-status channel: ONLY /status is allowed
        if is_bot_status_channel:
            if cmd_name == "status":
                return True
            raise StatusOnlyChannelError()

        # Outside bot-status channel: /status is strictly prohibited
        if cmd_name == "status":
            raise StatusCommandRestrictedError()

        # Exempt Voice Channel built-in text chats (for TTS, GTA V Music Radio, and Franklin Records /music)
        if isinstance(ctx.channel, discord.VoiceChannel):
            return True

        # In #music-commands-info: only setup-music-info is allowed (it's a guide/info channel)
        music_info_ch_id = config.Channels.MUSIC_COMMANDS_INFO or 1503441871395881080
        if ctx.channel.id == music_info_ch_id or ("music-commands-info" in getattr(ctx.channel, "name", "").lower()):
            if cmd_name == "setup-music-info":
                return True
            raise ChannelRestrictionError()

        if cmd_name in [
            "play", "pause", "resume", "skip", "stop", "queue", "nowplaying",
            "leave", "tts", "records", "music", "analytics", "estateanalytics", "setup-music-info"
        ] or "music" in cmd_name:
            return True

        # Check if Butler Commands channel
        butler_ch_id = config.Channels.BUTLER_COMMANDS
        if butler_ch_id and ctx.channel.id == butler_ch_id:
            return True

        if hasattr(ctx.channel, "name") and ctx.channel.name and "butler-commands" in ctx.channel.name.lower():
            return True

        # If it doesn't match, raise the restriction error
        raise ChannelRestrictionError()

    log.info("  🧩  Loading cogs...")
    log.info("  ┌─────────────────────────────────────────────")
    failed = []
    loaded = []

    for cog_path in COGS:
        emoji, label = COG_LABELS.get(cog_path, ("📦", cog_path))
        # Skip if already loaded (handles server_tools double-load)
        if any(cog_path.split(".")[-1].replace("_", "").lower() in
               name.lower() for name in bot.cogs):
            log.info(f"  │  ✅  {emoji}  {label}")
            loaded.append(cog_path)
            continue
        try:
            module = importlib.import_module(cog_path)
            module.setup(bot)
            loaded.append(cog_path)
            log.info(f"  │  ✅  {emoji}  {label}")
        except discord.ClientException as e:
            if "already loaded" in str(e):
                loaded.append(cog_path)
                log.info(f"  │  ✅  {emoji}  {label}")
            else:
                log.error(f"  │  ❌  {emoji}  {label} — {e}")
                failed.append(cog_path)
        except Exception as e:
            log.error(f"  │  ❌  {emoji}  {label} — {e}")
            traceback.print_exc()
            failed.append(cog_path)

    log.info("  └─────────────────────────────────────────────")

    if failed:
        log.warning(f"  ⚠️   {len(failed)} cog(s) failed: {failed}")
    else:
        log.info(f"  🎉  All {len(loaded)} cogs loaded successfully!")

    log.info("  🚀  Connecting to Discord...")

    # Start optional web server for cloud hosting environments (e.g. Render, Koyeb)
    import os
    port_env = os.getenv("PORT")
    if port_env:
        try:
            from aiohttp import web
            
            async def health_check(request):
                return web.json_response({"status": "online"})
            
            app = web.Application()
            app.router.add_get("/", health_check)
            app.router.add_get("/health", health_check)
            
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "0.0.0.0", int(port_env))
            await site.start()
            log.info(f"  🌐  Web server running on port {port_env} (for hosting compatibility)")
        except Exception as web_err:
            log.error(f"  ⚠️  Failed to start web server compatibility layer: {web_err}")

    # Check multi-host failover leadership before connecting to Discord
    import database.failover as failover
    is_leader, was_takeover = await failover.wait_for_leadership()
    if not is_leader:
        return

    # Initialize GTA V 24/7 Radio Station Bots & Franklin Records Bot
    import radio.manager as radio_mgr
    from cogs.music import create_franklin_records_bot
    radio_bots = radio_mgr.create_radio_bots()
    fr_bot = create_franklin_records_bot()
    if fr_bot:
        radio_bots.append(fr_bot)
    radio_tasks = []

    if was_takeover and radio_bots:
        # Previous host may still have active Discord voice sessions for our bot tokens.
        # Discord voice session tokens linger ~30-60s after the old process disconnects.
        # Connecting immediately causes 4006 (Session no longer valid) storms.
        # Wait for those sessions to expire before starting radio bots.
        log.warning(
            "  ⏳  [Takeover] Waiting 35s for previous host's voice sessions to expire "
            "before connecting music bots (prevents 4006 collision)..."
        )
        await asyncio.sleep(35)

    if radio_bots:
        log.info(f"  📻  Starting {len(radio_bots)} music/radio bot(s)...")
        for r_bot in radio_bots:
            async def _run_radio(r):
                try:
                    await r.start(r.token)
                except Exception as r_err:
                    log.warning(f"  📻  Music bot '{getattr(r, 'station_name', r)}' stopped: {r_err}")
            radio_tasks.append(asyncio.create_task(_run_radio(r_bot)))

    # Start background task to maintain heartbeat lock while online, watching Franklin and all music bots
    heartbeat_task = asyncio.create_task(failover.start_heartbeat_loop(bot, radio_bots))

    try:
        await bot.start(config.TOKEN)
    except discord.LoginFailure:
        log.critical("  ❌  Invalid Discord token — check your .env file")
        sys.exit(1)
    except discord.HTTPException as http_err:
        if http_err.status == 429:
            log.warning(
                f"  ⚠️  [Cloudflare 429 IP Rate Limit] Discord temporarily blocked this host's IP ({http_err}). "
                f"Yielding leadership so another host can take over..."
            )
            # Release leader lock so another host takes over
            try:
                import database.failover as failover
                await failover.release_leadership()
            except Exception:
                pass
            await asyncio.sleep(60)
        else:
            log.error(f"  ❌  Discord HTTP Exception: {http_err}")
    except (KeyboardInterrupt, asyncio.CancelledError):
        log.info("  🛑  Shutdown signal received")
    finally:
        log.info("  🛑  Beginning graceful shutdown sequence...")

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
        log.info("  🔇  All voice clients disconnected.")

        # Step 5: Close each radio bot cleanly (their close() cancels any remaining loops)
        for r_bot in radio_bots:
            if not r_bot.is_closed():
                try:
                    await r_bot.close()
                except Exception:
                    pass

        # Step 6: Close DB and main bot last
        await db.close()
        if not bot.is_closed():
            await bot.close()
        log.info("╔════════════════════════════════════════════════╗")
        log.info("║        The Architect Bot has shut down         ║")
        log.info("╚════════════════════════════════════════════════╝")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass