import os
import re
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
    - Enforces Media-Only rules for clip, video, photo, and showcase channels (#vinewood-reels, #radiant-vault, #craft-and-builds, #media-archive).
    - Auto-deletes text-only messages in media channels and prompts members to chat inside clip threads.
    """

    MEDIA_KEYWORDS = (
        "reels", "clips", "media-archive", "media-gallery",
        "game-clips", "craft-and-builds", "radiant-vault",
        "vinewood-reels", "gta-media", "valo-media", "mc-media"
    )

    MEDIA_DOMAINS = (
        "youtube.com", "youtu.be", "medal.tv", "streamable.com", "twitch.tv",
        "tiktok.com", "vimeo.com", "twitter.com", "x.com", "giphy.com",
        "tenor.com", "imgur.com", "cdn.discordapp.com", "media.discordapp.net"
    )

    MEDIA_EXTENSIONS = (
        ".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg", ".jpeg", ".gif", ".webp"
    )

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.blocked_count = 0
        self.media_blocked_count = 0

    def _is_media_channel(self, channel: discord.abc.GuildChannel) -> bool:
        """Return True if channel is a dedicated media/clips channel (and not a thread)."""
        if isinstance(channel, discord.Thread):
            return False
        ch_name = getattr(channel, "name", "").lower()
        return any(kw in ch_name for kw in self.MEDIA_KEYWORDS)

    async def _handle_media_channel(self, message: discord.Message) -> None:
        """Enforce media-only constraint on messages in clip & media channels."""
        has_attachment = bool(message.attachments)
        content_lower = message.content.lower()

        has_media_link = False
        if "http://" in content_lower or "https://" in content_lower:
            urls = re.findall(r'https?://[^\s<>"]+|www\.[^\s<>"]+', content_lower)
            for u in urls:
                if any(domain in u for domain in self.MEDIA_DOMAINS) or any(
                    u.endswith(ext) or (ext + "?") in u for ext in self.MEDIA_EXTENSIONS
                ):
                    has_media_link = True
                    break

        if not (has_attachment or has_media_link):
            self.media_blocked_count += 1
            log.info(
                f"  🚫  Media Guard     : Removed text-only message by @{message.author} in #{message.channel.name}"
            )
            try:
                if message.channel.permissions_for(message.guild.me).manage_messages:
                    await message.delete()
            except Exception as e:
                log.debug(f"Media Guard delete notice: {e}")

            embed = discord.Embed(
                title="🎬  Media & Clips Only Channel",
                description=(
                    f"Hey {message.author.mention}, **#{message.channel.name}** is strictly reserved for **media, clips, and screenshots**!\n\n"
                    "📌 **Rules for this channel:**\n"
                    "• Messages must contain an attached video/photo or a clip link (Medal, YouTube, Streamable, etc.).\n"
                    "• To discuss or comment on a clip, click **Create Thread** or **Reply in Thread** 💬 under the clip message!"
                ),
                colour=0xE74C3C,
            )
            embed.set_footer(text="Franklin Core · Media Channel Enforcement")
            try:
                await message.channel.send(embed=embed, delete_after=8)
            except Exception as e:
                log.debug(f"Media Guard alert notice: {e}")
            return

        # Valid Media Post — Auto Reaction & Thread Creation
        try:
            for emoji in ("🔥", "🎬", "🏆"):
                await message.add_reaction(emoji)
        except Exception:
            pass

        try:
            author_name = message.author.display_name
            clean_text = (message.clean_content or "Clip Discussion").replace("\n", " ")[:30].strip()
            thread_name = f"💬 {author_name}'s Clip — {clean_text}" if clean_text else f"💬 Clip Discussion — {author_name}"
            await message.create_thread(
                name=thread_name[:100],
                auto_archive_duration=1440,
            )
            log.info(f"  🎬  Media Guard     : Auto-created clip thread for @{message.author} in #{message.channel.name}")
        except Exception as e:
            log.debug(f"Notice auto-creating clip thread: {e}")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        # Ignore messages from bots or outside server guild
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return

        # ── 1. Media Channel Guard ─────────────────────────────
        if self._is_media_channel(message.channel):
            await self._handle_media_channel(message)
            return

        # ── 2. Third-Party Bot Command Guard ───────────────────
        content = message.content.strip()
        if not content:
            return

        # Check if message starts with a monitored third-party bot prefix
        matched_prefix = None
        for prefix in GUARD_PREFIXES:
            if content.lower().startswith(prefix):
                matched_prefix = prefix
                break

        # "-" also starts lists and negative numbers; a Pokémon command is one line that starts with a word
        if matched_prefix == "-" and not re.fullmatch(r"-[a-z].*", content, re.IGNORECASE):
            return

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
                f"  🚫  Command Guard   : Misplaced command by @{message.author} in #{message.channel.name} ── Restricted to {display_name}"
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
            description="Active Third-Party Bot & Media Channel Restriction Enforcement",
            colour=0xC9A84C,
        )

        embed.add_field(
            name="🚫 Misplaced Commands Blocked",
            value=f"**{self.blocked_count:,}** redirected",
            inline=True,
        )
        embed.add_field(
            name="🎬 Text-Only Clips Blocked",
            value=f"**{self.media_blocked_count:,}** cleaned",
            inline=True,
        )
        embed.add_field(
            name="🔒 Guard Status",
            value="**ACTIVE** — Auto-cleaning non-media messages & misplaced third-party commands.",
            inline=False,
        )

        embed.set_footer(text="The Richmen's Estate · Channel Guard")
        await ctx.respond(embed=embed, ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(ChannelGuardCog(bot))

