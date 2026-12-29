# ============================================================
#  THE ARCHITECT BOT — cogs/auto_poster.py
#  Autonomous Auto-Poster & Self-Healing Channel Manager
#  Monitors permanent estate channels and automatically posts
#  official luxury embeds/panels whenever a channel is empty.
# ============================================================

import logging
import asyncio
from datetime import datetime, timezone
import discord
from utils import errors
from discord.ext import commands
import config
from utils.checks import is_staff, check_is_staff, check_is_dot_role, is_dot_role
from utils.estate_posters import (
    post_grand_entrance_embeds,
    post_constitution_embeds,
    post_announcements_bulletin,
    post_estate_news_bulletin,
    post_estate_guide_embeds,
    post_vault_perks_embeds,
    post_server_boosts_embeds,
    post_verification_panels,
    post_role_selection_panels,
    post_spotlight_directory,
    post_support_concierge,
    post_setup_lounge_guide,
    post_music_commands_guide,
    post_faq_embeds,
    post_giveaway_rules_embeds,
    post_game_briefing_embeds,
    post_house_rules_embeds,
    post_competition_handbook_embeds,
)

log = logging.getLogger("architect.auto_poster")


async def _post_constitution_adapter(channel: discord.TextChannel, guild: discord.Guild) -> None:
    await post_constitution_embeds(channel)


MANAGED_CHANNELS = [
    {
        "key": "GRAND_ENTRANCE",
        "channel_id": config.Channels.GRAND_ENTRANCE,
        "aliases": ["grand-entrance", "grandentrance", "welcome"],
        "label": "👋 Grand Entrance",
        "poster": post_grand_entrance_embeds,
    },
    {
        "key": "CONSTITUTION",
        "channel_id": config.Channels.CONSTITUTION,
        "aliases": ["the-constitution", "constitution", "rules"],
        "label": "📜 The Constitution",
        "poster": _post_constitution_adapter,
    },
    {
        "key": "ANNOUNCEMENTS",
        "channel_id": config.Channels.ANNOUNCEMENTS,
        "aliases": ["announcement", "announcements"],
        "label": "📣 Announcements",
        "poster": post_announcements_bulletin,
    },
    {
        "key": "ESTATE_NEWS",
        "channel_id": config.Channels.ESTATE_NEWS,
        "aliases": ["estate-news", "estatenews", "news"],
        "label": "📰 Estate News",
        "poster": post_estate_news_bulletin,
    },
    {
        "key": "ESTATE_GUIDE",
        "channel_id": config.Channels.ESTATE_GUIDE,
        "aliases": ["estate-guide", "estateguide", "guide"],
        "label": "🗺️ Estate Guide",
        "poster": post_estate_guide_embeds,
    },
    {
        "key": "VERIFY",
        "channel_id": config.Channels.VERIFY,
        "aliases": ["verify", "verification"],
        "label": "🔐 Verification Passageway",
        "poster": post_verification_panels,
    },
    {
        "key": "CLAIM_STATUS",
        "channel_id": config.Channels.CLAIM_STATUS,
        "aliases": ["claim-your-status", "claim-status", "roles"],
        "label": "💎 Resident Registry",
        "poster": post_role_selection_panels,
    },
    {
        "key": "SPOTLIGHT",
        "channel_id": config.Channels.SPOTLIGHT,
        "aliases": ["spotlight-info", "spotlight"],
        "label": "📌 Creator Spotlight",
        "poster": post_spotlight_directory,
    },
    {
        "key": "SUPPORT",
        "channel_id": config.Channels.SUPPORT,
        "aliases": ["open-a-request", "support", "tickets"],
        "label": "🎟️ Support Concierge",
        "poster": post_support_concierge,
    },
    {
        "key": "SETUP_LOUNGE_INFO",
        "channel_id": config.Channels.SETUP_LOUNGE_INFO,
        "aliases": ["setup-directory", "setup-lounge-info", "setup-info"],
        "label": "📐 Setup Directory",
        "poster": post_setup_lounge_guide,
    },
    {
        "key": "MUSIC_COMMANDS_INFO",
        "channel_id": config.Channels.MUSIC_COMMANDS_INFO,
        "aliases": ["the-playbook", "playbook", "music-commands-info", "music-info", "music-playbook"],
        "label": "🎵 Music Commands Guide",
        "poster": post_music_commands_guide,
    },
    {
        "key": "VAULT_PERKS",
        "channel_id": config.Channels.VAULT_PERKS,
        "aliases": ["vault-perks", "vaultperks"],
        "label": "🎁 Vault Perks",
        "poster": post_vault_perks_embeds,
    },
    {
        "key": "SERVER_BOOSTS",
        "channel_id": config.Channels.SERVER_BOOSTS,
        "aliases": ["server-boosts", "serverboosts", "boosts"],
        "label": "🚀 Server Boosts Hub",
        "poster": post_server_boosts_embeds,
    },
    {
        "key": "FAQ",
        "channel_id": config.Channels.FAQ,
        "aliases": ["faq", "frequently-asked-questions"],
        "label": "❓ Frequently Asked Questions",
        "poster": post_faq_embeds,
    },
    {
        "key": "GIVEAWAY_RULES",
        "channel_id": config.Channels.GIVEAWAY_RULES,
        "aliases": [
            "terms-of-entry",
            "term-of-entry",
            "terms-of-entery",
            "term-of-entery",
            "giveaway-rules",
            "giveaway-announcements",
            "prize-room-rules",
            "the-codex",
            "giveaway-codex",
        ],
        "label": "📜 The Prize Room Codex & Terms of Entry",
        "poster": post_giveaway_rules_embeds,
    },
    {
        "key": "GAME_BRIEFING",
        "channel_id": config.Channels.GAME_BRIEFING,
        "aliases": ["the-briefing", "game-briefing", "briefing"],
        "label": "🎮 The Game Floor Briefing",
        "poster": post_game_briefing_embeds,
    },
    {
        "key": "ARCADE_HOUSE_RULES",
        "channel_id": config.Channels.ARCADE_HOUSE_RULES,
        "aliases": ["house-rules", "arcade-house-rules", "rules"],
        "label": "🎲 The Arcade House Rules",
        "poster": post_house_rules_embeds,
    },
    {
        "key": "COMPETITION_HANDBOOK",
        "channel_id": config.Channels.COMPETITION_HANDBOOK,
        "aliases": ["competition-handbook", "handbook", "event-handbook"],
        "label": "🏆 The Grand Hall Competition Handbook",
        "poster": post_competition_handbook_embeds,
    },
]


def resolve_channel(guild: discord.Guild, entry: dict) -> discord.TextChannel | None:
    """Find a managed channel by configured ID or normalized name aliases."""
    key = entry.get("key")
    if key:
        ch_id = getattr(config.Channels, key, 0)
        if ch_id:
            ch = guild.get_channel(ch_id)
            if ch and isinstance(ch, discord.TextChannel):
                return ch

    aliases = entry.get("aliases", [])
    if key:
        ch = config.get_log_channel(guild, key, *aliases)
        if ch:
            return ch

    for ch in guild.text_channels:
        clean_name = config._clean_name(ch.name)
        for alias in aliases:
            clean_alias = config._clean_name(alias)
            if clean_alias in clean_name or clean_name in clean_alias:
                return ch
    return None


class AutoPosterCog(commands.Cog):
    """Autonomous watcher ensuring static server channels are always populated."""

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._in_progress: set[int] = set()
        self._loop_lock = asyncio.Lock()

    async def is_channel_empty(self, channel: discord.TextChannel) -> bool:
        """Check if a text channel has 0 messages."""
        try:
            messages = await channel.history(limit=1).flatten()
            return len(messages) == 0
        except Exception as e:
            log.warning(f"  ⚠️  Auto Poster     : Failed to check history for #{channel.name} ({channel.id}) — {e}")
            return False

    async def check_and_post_channel(
        self,
        channel: discord.TextChannel,
        guild: discord.Guild | None = None,
        force: bool = False,
    ) -> bool:
        """Verify if a managed channel is empty and trigger its auto-poster."""
        if not guild:
            guild = channel.guild
        if not guild:
            return False

        # Find matching entry
        matched_entry = None
        for entry in MANAGED_CHANNELS:
            ch = resolve_channel(guild, entry)
            if ch and ch.id == channel.id:
                matched_entry = entry
                break

        if not matched_entry:
            return False

        if channel.id in self._in_progress:
            log.debug(f"Auto-post for #{channel.name} already in progress. Skipping.")
            return False

        self._in_progress.add(channel.id)
        try:
            if not force:
                empty = await self.is_channel_empty(channel)
                if not empty:
                    return False

            log.info(f"  ✨  Auto Poster     : Auto-posting official content to empty channel #{channel.name} ({channel.id})...")
            poster_fn = matched_entry["poster"]
            await poster_fn(channel, guild)
            log.info(f"  ✅  Auto Poster     : Successfully auto-posted content to #{channel.name} ({channel.id})")
            return True
        except Exception as err:
            log.error(f"  ❌  Auto Poster     : Failed auto-posting to #{channel.name} ({channel.id}) — {err}", exc_info=True)
            return False
        finally:
            self._in_progress.discard(channel.id)

    async def ensure_all_channels(self, guild: discord.Guild, force: bool = False, progress_callback=None) -> dict[str, bool]:
        """Scan all managed channels and populate any that are empty."""
        async with self._loop_lock:
            results: dict[str, bool] = {}
            total = len(MANAGED_CHANNELS)
            for idx, entry in enumerate(MANAGED_CHANNELS, 1):
                channel = resolve_channel(guild, entry)
                ch_name = channel.name if channel else entry["label"]

                if progress_callback:
                    try:
                        await progress_callback(ch_name, idx, total)
                    except Exception:
                        pass

                if not channel:
                    log.warning(f"  ⚠️  Auto Poster     : Could not resolve managed channel for {entry['label']}")
                    continue

                posted = await self.check_and_post_channel(channel, guild, force=force)
                results[entry["label"]] = posted
                if posted:
                    await asyncio.sleep(1.2)  # Generous rate-limit buffer
            return results

    # ── Slash Command (Manual Staff Control Only) ─────────────────────

    @discord.slash_command(
        name="autopost",
        description="Populate or refresh official estate embeds across all channels or a specific channel.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    @is_dot_role()
    async def autopost(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(
            discord.TextChannel,
            "Specific channel to populate (leave empty to autopost ALL managed estate channels)",
            required=False,
            default=None,
        ),
        refresh: discord.Option(
            bool,
            "Purge existing messages (limit 100) and republish official embeds? Staff only.",
            required=False,
            default=False,
        ),
    ) -> None:
        if not check_is_dot_role(ctx.author):
            await ctx.respond("❌ Command restricted: Only members with the '.' role can execute /autopost operations.", ephemeral=True)
            return

        guild = ctx.guild

        # 1. REFRESH Flow (Purge up to 100 messages and republish)
        if refresh:
            await ctx.defer(ephemeral=True)
            target = channel or ctx.channel
            if not isinstance(target, discord.TextChannel):
                await ctx.respond("❌ This command must target a text channel.", ephemeral=True)
                return

            matched_entry = None
            for entry in MANAGED_CHANNELS:
                ch = resolve_channel(guild, entry)
                if ch and ch.id == target.id:
                    matched_entry = entry
                    break

            if not matched_entry:
                await ctx.respond(
                    f"❌ {target.mention} is not a registered managed channel.\n"
                    "*(Managed channels: Grand Entrance, Constitution, Announcements, Estate News, Guide, Verify, Roles, Spotlight, Support, Setup Directory, Music Info, Vault Perks, Server Boosts, FAQ, Giveaway Info)*",
                    ephemeral=True,
                )
                return

            try:
                from utils.reboot_cleaner import purge_channel_threads
                await purge_channel_threads(target)
                await target.purge(limit=100)
                await asyncio.sleep(1.0)
                await self.check_and_post_channel(target, guild, force=True)
                await ctx.respond(
                    f"✅ Successfully refreshed official embeds in {target.mention} ({matched_entry['label']})!",
                    ephemeral=True,
                )
            except Exception as e:
                await ctx.respond(errors.report(f"Auto Poster     : Could not refresh #{target.name}", e).text, ephemeral=True)
            return

        # 2. SPECIFIC CHANNEL Flow (Post to a specific channel)
        if channel is not None:
            await ctx.defer(ephemeral=True)
            matched_entry = None
            for entry in MANAGED_CHANNELS:
                ch = resolve_channel(guild, entry)
                if ch and ch.id == channel.id:
                    matched_entry = entry
                    break

            if not matched_entry:
                await ctx.respond(
                    f"❌ {channel.mention} is not a registered managed channel.\n"
                    "*(Managed channels: Grand Entrance, Constitution, Announcements, Estate News, Guide, Verify, Roles, Spotlight, Support, Setup Directory, Music Info, Vault Perks, Server Boosts, FAQ, Giveaway Info)*",
                    ephemeral=True,
                )
                return

            posted = await self.check_and_post_channel(channel, guild, force=False)
            if posted:
                await ctx.respond(
                    f"✅ Official panel successfully posted in {channel.mention} ({matched_entry['label']})!",
                    ephemeral=True,
                )
            else:
                await ctx.respond(
                    f"ℹ️ {channel.mention} already has messages. Use `/autopost channel:{channel.mention} refresh:True` to overwrite.",
                    ephemeral=True,
                )
            return

        # 3. BARE /autopost Flow (Scan and populate all managed channels with LIVE PROGRESS)
        total_channels = len(MANAGED_CHANNELS)

        init_embed = discord.Embed(
            title="⏳  AUTOPOST IN PROGRESS",
            description=f"Initializing managed channels scan (0/{total_channels})...\n\n`[░░░░░░░░░░]` **0%**\n\n*(Please stay on this page. All channels are being populated safely.)*",
            colour=0xFEE75C,
        )
        init_embed.set_footer(text="The Richmen's Estate · Auto-Poster Engine")
        await ctx.respond(embed=init_embed, ephemeral=True)

        import time
        last_edit_time = [0.0]

        async def progress_update(channel_name: str, current_idx: int, total_count: int):
            now = time.time()
            if now - last_edit_time[0] >= 1.2 or current_idx == total_count:
                last_edit_time[0] = now
                pct = int((current_idx / total_count) * 100)
                filled = pct // 10
                bar = "█" * filled + "░" * (10 - filled)

                prog_embed = discord.Embed(
                    title="⏳  AUTOPOST IN PROGRESS",
                    description=(
                        f"Currently Processing: **#{channel_name}** ({current_idx}/{total_count})\n\n"
                        f"`[{bar}]` **{pct}%**\n\n"
                        f"*(Please stay on this page. All channels are being populated safely.)*"
                    ),
                    colour=0xFEE75C,
                )
                prog_embed.set_footer(text="The Richmen's Estate · Auto-Poster Engine")
                try:
                    await ctx.interaction.edit_original_response(embed=prog_embed)
                except Exception as e:
                    log.debug(f"Failed to edit autopost progress: {e}")

        results = await self.ensure_all_channels(guild, force=False, progress_callback=progress_update)
        posted_count = sum(1 for v in results.values() if v)
        already_populated = total_channels - posted_count

        short_summary = (
            f"• **Newly Published:** `{posted_count}` channels\n"
            f"• **Already Populated:** `{already_populated}` channels\n"
            f"• **Total Managed Channels:** `{total_channels}` channels"
        )

        final_embed = discord.Embed(
            title="✅  AUTOPOST SCAN COMPLETE",
            description=f"Scanned all **{total_channels}** official managed channels across the Estate.\n\n**Scan Summary:**\n{short_summary}",
            colour=0x2ECC71,
        )
        final_embed.set_footer(text="The Richmen's Estate · Auto-Poster Engine", icon_url=guild.icon.url if guild.icon else None)

        try:
            await ctx.interaction.edit_original_response(embed=final_embed)
        except Exception:
            await ctx.respond(embed=final_embed, ephemeral=True)


def setup(bot: discord.Bot) -> None:
    bot.add_cog(AutoPosterCog(bot))
