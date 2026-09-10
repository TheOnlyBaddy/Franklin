# ============================================================
#  FRANKLIN DISCORD BOT — cogs/channel_guard.py
#  Channel Restriction Guard for Third-Party Bots & Games
# ============================================================

import os
import logging
import discord
from discord.ext import commands

import config

log = logging.getLogger("architect.channel_guard")

# Third-Party Bot Prefixes
GUARD_PREFIXES = (
    "pls ", "owo ", "owo", "p!", "w!", "t!", "y!", "m!", "s!", "f!", "e!", ";;", "c!", "g!", "-"
)

# Mapping of prefix/bot to dedicated channel settings
# Format: "prefix_or_trigger": ("env_var", "name_keyword", "display_name")
BOT_CHANNEL_MAP = {
    "pls": ("CHANNEL_DANK_MEMER", "dank-memer", "#dank-memer"),
    "owo": ("CHANNEL_OWO", "owo", "#owo"),
    "p!": ("CHANNEL_POKEMON", "pokemon", "#pokemon"),
    "-": ("CHANNEL_POKEMON", "pokemon", "#pokemon"),
    "t!": ("CHANNEL_TRUTH_OR_DARE", "truth-or-dare", "#truth-or-dare"),
    "tod": ("CHANNEL_TRUTH_OR_DARE", "truth-or-dare", "#truth-or-dare"),
    "y!": ("CHANNEL_SHIP", "ship", "#ship"),
    "c!": ("CHANNEL_CASINO", "casino", "#casino"),
    "g!": ("CHANNEL_CASINO", "casino", "#casino"),
}


class ChannelGuardCog(commands.Cog):
    """
    Franklin Channel Guard:
    - Monitors third-party bot command triggers across channels.
    - If a member uses a third-party command outside its assigned lounge, Franklin auto-cleans the message and alerts them that it will only work in its dedicated channel.
    - Allows commands to pass through cleanly inside assigned channels.
    """

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.blocked_count = 0

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        # Ignore messages from bots or outside server guild
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return

        content = message.content.strip()
        if not content:
            return

        # Check if message starts with a monitored third-party bot prefix
        matched_prefix = None
        for prefix in GUARD_PREFIXES:
            if content.lower().startswith(prefix):
                matched_prefix = prefix
                break

        if not matched_prefix:
            return

        # Identify target bot rule
        rule_key = matched_prefix.strip().lower()
        rule = BOT_CHANNEL_MAP.get(rule_key)

        # Fallback keyword match for triggers like "owo hunt" or "pls beg"
        if not rule:
            first_word = content.lower().split()[0]
            rule = BOT_CHANNEL_MAP.get(first_word)

        if not rule:
            return

        env_key, name_keyword, display_name = rule

        # Determine expected channel ID
        expected_ch_id = getattr(config.Channels, env_key.replace("CHANNEL_", ""), None) or getattr(config, env_key, None)
        if not expected_ch_id:
            try:
                expected_ch_id = int(os.getenv(env_key, 0))
            except (ValueError, TypeError):
                expected_ch_id = 0

        ch_name = getattr(message.channel, "name", "").lower()
        is_correct_channel = False

        if expected_ch_id and message.channel.id == expected_ch_id:
            is_correct_channel = True
        elif name_keyword in ch_name:
            is_correct_channel = True

        # If user ran command in the WRONG channel
        if not is_correct_channel:
            self.blocked_count += 1
            log.warning(
                f"🚫 [CHANNEL GUARD] Misplaced command '{content[:30]}' used by @{message.author} in #{message.channel.name} ── Restricted to {display_name}"
            )

            # Auto-delete misplaced command text from general channel
            try:
                if message.channel.permissions_for(message.guild.me).manage_messages:
                    await message.delete()
            except Exception as e:
                log.debug(f"Channel Guard delete notice: {e}")

            # Notify user that the command will only work in its dedicated channel
            embed = discord.Embed(
                title="🤖  Channel Restriction Notice",
                description=(
                    f"⚠️ **This command will not work in {message.channel.mention}!**\n\n"
                    f"Third-party bot commands are restricted to their assigned lounge.\n"
                    f"👉 Please use **{display_name}** to run this command."
                ),
                colour=0xC9A84C,
            )
            embed.set_footer(text="Franklin Core · Channel Enforcement System")

            try:
                await message.channel.send(embed=embed, delete_after=7)
            except Exception as e:
                log.debug(f"Channel Guard alert notice: {e}")

    # ── /channelguard ─────────────────────────────────────────
    @discord.slash_command(
        name="channelguard",
        description="View Franklin Channel Guard restriction telemetry."
    )
    async def channel_guard_status(self, ctx: discord.ApplicationContext) -> None:
        """View Channel Guard restriction stats."""
        embed = discord.Embed(
            title="🛡️  Franklin Channel Guard Status",
            description="Active Third-Party Bot Channel Restriction Enforcement",
            colour=0xC9A84C,
        )

        embed.add_field(
            name="🚫 Misplaced Commands Blocked",
            value=f"**{self.blocked_count:,}** redirected",
            inline=True,
        )
        embed.add_field(
            name="🔒 Guard Status",
            value="**ACTIVE** — Auto-cleaning misplaced commands in non-dedicated channels.",
            inline=False,
        )

        embed.set_footer(text="The Richmen's Estate · Channel Guard")
        await ctx.respond(embed=embed, ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(ChannelGuardCog(bot))
