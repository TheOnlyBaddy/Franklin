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
from discord.ext import commands
import config
from utils.checks import is_staff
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
    post_giveaway_info_embeds,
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
        "aliases": ["music-commands-info", "music-info"],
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
        "key": "GIVEAWAY_INFO",
        "channel_id": config.Channels.GIVEAWAY_INFO,
        "aliases": ["giveaway-info", "giveawayinfo"],
        "label": "📋 Giveaway Codex",
        "poster": post_giveaway_info_embeds,
    },
]


def resolve_channel(guild: discord.Guild, entry: dict) -> discord.TextChannel | None:
    """Find a managed channel by configured ID or normalized name aliases."""
    ch_id = entry.get("channel_id")
    if ch_id:
        ch = guild.get_channel(ch_id)
        if ch and isinstance(ch, discord.TextChannel):
            return ch

    aliases = entry.get("aliases", [])
    for ch in guild.text_channels:
        clean_name = "".join(c for c in ch.name if c.isalnum() or c in ("-", "_")).lower()
        for alias in aliases:
            clean_alias = "".join(c for c in alias if c.isalnum() or c in ("-", "_")).lower()
            if clean_alias in clean_name:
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
            log.warning(f"Failed to check history for #{channel.name} ({channel.id}): {e}")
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

            log.info(f"⚡ Auto-posting official content to empty channel #{channel.name} ({channel.id})...")
            poster_fn = matched_entry["poster"]
            await poster_fn(channel, guild)
            log.info(f"✅ Successfully auto-posted content to #{channel.name} ({channel.id})")
            return True
        except Exception as err:
            log.error(f"❌ Failed auto-posting to #{channel.name} ({channel.id}): {err}", exc_info=True)
            return False
        finally:
            self._in_progress.discard(channel.id)

    async def ensure_all_channels(self, guild: discord.Guild, force: bool = False) -> dict[str, bool]:
        """Scan all managed channels and populate any that are empty."""
        async with self._loop_lock:
            results: dict[str, bool] = {}
            for entry in MANAGED_CHANNELS:
                channel = resolve_channel(guild, entry)
                if not channel:
                    log.warning(f"Could not resolve managed channel for {entry['label']}")
                    continue

                posted = await self.check_and_post_channel(channel, guild, force=force)
                results[entry["label"]] = posted
                if posted:
                    await asyncio.sleep(1.2)  # Generous rate-limit buffer
            return results

    # ── Slash Commands (Manual Staff Control Only) ────────────────────

    autopost = discord.SlashCommandGroup(
        name="autopost",
        description="Estate official panels & guides posting commands",
    )

    @autopost.command(name="all", description="Post official content to all estate channels. Staff only.")
    @is_staff()
    async def autopost_all(
        self,
        ctx: discord.ApplicationContext,
        force: discord.Option(bool, "Force post even if channel already has messages?", default=False, required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        results = await self.ensure_all_channels(ctx.guild, force=force)

        posted_list = [label for label, posted in results.items() if posted]
        skipped_list = [label for label, posted in results.items() if not posted]

        embed = discord.Embed(
            title="📢  Estate Panels Posting Complete",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(
            name=f"✨ Posted ({len(posted_list)})",
            value="\n".join(f"• {lbl}" for lbl in posted_list) if posted_list else "*None were empty (use force:True to overwrite).* ",
            inline=False,
        )
        if skipped_list:
            embed.add_field(
                name=f"🛡️ Already Populated ({len(skipped_list)})",
                value="\n".join(f"• {lbl}" for lbl in skipped_list),
                inline=False,
            )
        embed.set_footer(text="The Richmen's · Estate Command")
        await ctx.respond(embed=embed, ephemeral=True)

    @autopost.command(name="run", description="Scan and post all empty estate channels. Staff only.")
    @is_staff()
    async def autopost_run(
        self,
        ctx: discord.ApplicationContext,
        force: discord.Option(bool, "Force post even if channel already has messages?", default=False, required=False),
    ) -> None:
        await self.autopost_all(ctx, force=force)

    @autopost.command(name="channel", description="Post official content to a specific managed channel. Staff only.")
    @is_staff()
    async def autopost_channel(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Target estate channel to populate", required=True),
        force: discord.Option(bool, "Force post even if channel already has messages?", default=False, required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        guild = ctx.guild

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

        posted = await self.check_and_post_channel(channel, guild, force=force)
        if posted:
            await ctx.respond(f"✅ Official panel successfully posted in {channel.mention} ({matched_entry['label']})!", ephemeral=True)
        else:
            await ctx.respond(f"ℹ️ {channel.mention} already has messages. Use `/autopost channel channel:{channel.mention} force:True` or `/autopost refresh channel:{channel.mention}` to overwrite.", ephemeral=True)

    @autopost.command(name="refresh", description="Clear and republish official embeds for a managed channel. Staff only.")
    @is_staff()
    async def autopost_refresh(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Target channel to clear and re-populate", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        guild = ctx.guild

        matched_entry = None
        for entry in MANAGED_CHANNELS:
            ch = resolve_channel(guild, entry)
            if ch and ch.id == channel.id:
                matched_entry = entry
                break

        if not matched_entry:
            await ctx.respond(
                f"❌ {channel.mention} is not a registered managed channel.",
                ephemeral=True,
            )
            return

        try:
            await channel.purge(limit=100)
            await asyncio.sleep(1.0)
            await self.check_and_post_channel(channel, guild, force=True)
            await ctx.respond(
                f"✅ Successfully refreshed official embeds in {channel.mention} ({matched_entry['label']})!",
                ephemeral=True,
            )
        except Exception as e:
            await ctx.respond(f"❌ Error refreshing channel {channel.mention}: {e}", ephemeral=True)

    @autopost.command(name="status", description="Inspect message status across all managed channels. Staff only.")
    @is_staff()
    async def autopost_status(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        guild = ctx.guild

        lines = []
        for entry in MANAGED_CHANNELS:
            ch = resolve_channel(guild, entry)
            if not ch:
                lines.append(f"❌ **{entry['label']}**: Channel Not Found")
                continue

            try:
                hist = await ch.history(limit=5).flatten()
                count = len(hist)
                if count == 0:
                    status_str = "⚠️ **EMPTY**"
                else:
                    status_str = f"🟢 **ACTIVE** ({count}+ messages)"
                lines.append(f"• {entry['label']} ({ch.mention}): {status_str}")
            except Exception as e:
                lines.append(f"• {entry['label']} ({ch.mention}): ❓ Error ({e})")

        embed = discord.Embed(
            title="📊  Estate Managed Channels Status",
            description="\n".join(lines),
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        embed.set_footer(text="The Richmen's · Estate Command")
        await ctx.respond(embed=embed, ephemeral=True)


def setup(bot: discord.Bot) -> None:
    bot.add_cog(AutoPosterCog(bot))
