# ============================================================
#  THE ARCHITECT BOT — cogs/starboard.py
#  Starboard — when a message gets enough ⭐ reactions
#  it gets reposted to the starboard channel
# ============================================================

import logging
from datetime import datetime
import discord
import config
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff

log = logging.getLogger("architect.starboard")

STARBOARD_CHANNEL   = Channels.STARBOARD    # ← paste your starboard channel ID
STAR_THRESHOLD      = 3       # Stars needed to get on the board
STAR_EMOJI          = "⭐"


class StarboardCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # Track posted messages to avoid duplicates: {original_msg_id: starboard_msg_id}
        self._posted: dict[int, int] = {}

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        if payload.guild_id != config.GUILD_ID:
            return
        if str(payload.emoji) != STAR_EMOJI:
            return

        guild   = self.bot.get_guild(payload.guild_id)
        channel = guild.get_channel(payload.channel_id)

        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.NotFound:
            return

        # Don't star bot messages or starboard channel itself
        if message.author.bot:
            return
        if channel.id == STARBOARD_CHANNEL:
            return

        # Count stars
        star_count = 0
        for reaction in message.reactions:
            if str(reaction.emoji) == STAR_EMOJI:
                star_count = reaction.count
                break

        if star_count < STAR_THRESHOLD:
            return

        starboard = guild.get_channel(STARBOARD_CHANNEL)
        if not starboard:
            return

        # Already posted — update star count
        if message.id in self._posted:
            try:
                sb_msg = await starboard.fetch_message(self._posted[message.id])
                await sb_msg.edit(
                    content=f"{STAR_EMOJI} **{star_count}** | {channel.mention}"
                )
            except discord.NotFound:
                del self._posted[message.id]
            return

        # Build embed
        embed = discord.Embed(
            description=message.content or "",
            colour=0xFFD700,
            timestamp=message.created_at,
        )
        embed.set_author(
            name=message.author.display_name,
            icon_url=message.author.display_avatar.url if message.author.display_avatar else discord.Embed.Empty,
        )
        embed.add_field(name="Source", value=f"[Jump to message]({message.jump_url})", inline=False)

        # Attach image if present
        if message.attachments:
            embed.set_image(url=message.attachments[0].url)

        embed.set_footer(text=f"ID: {message.id} · The Richmen's")

        sb_msg = await starboard.send(
            content=f"{STAR_EMOJI} **{star_count}** | {channel.mention}",
            embed=embed,
        )
        self._posted[message.id] = sb_msg.id
        log.info(f"Starred message {message.id} by {message.author} ({star_count} stars)")

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent) -> None:
        if payload.guild_id != config.GUILD_ID:
            return
        if str(payload.emoji) != STAR_EMOJI:
            return
        if payload.message_id not in self._posted:
            return

        guild   = self.bot.get_guild(payload.guild_id)
        channel = guild.get_channel(payload.channel_id)

        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.NotFound:
            return

        star_count = 0
        for reaction in message.reactions:
            if str(reaction.emoji) == STAR_EMOJI:
                star_count = reaction.count
                break

        starboard = guild.get_channel(STARBOARD_CHANNEL)
        if not starboard:
            return

        # Remove from starboard if stars drop below threshold
        if star_count < STAR_THRESHOLD:
            try:
                sb_msg = await starboard.fetch_message(self._posted[message.id])
                await sb_msg.delete()
                del self._posted[message.id]
            except discord.NotFound:
                pass
        else:
            # Update count
            try:
                sb_msg = await starboard.fetch_message(self._posted[message.id])
                await sb_msg.edit(content=f"{STAR_EMOJI} **{star_count}** | {channel.mention}")
            except discord.NotFound:
                pass

    @discord.slash_command(
        name="starboard-setup",
        description="Configure the starboard. Staff only.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )
    @is_staff()
    async def starboard_setup(
        self,
        ctx: discord.ApplicationContext,
        threshold: discord.Option(int, "Stars needed to appear on the board", required=False, default=3),
    ) -> None:
        await ctx.defer(ephemeral=True)
        global STAR_THRESHOLD
        STAR_THRESHOLD = threshold
        await ctx.respond(
            f"✅ Starboard threshold set to **{threshold}** ⭐\n"
            f"Messages reaching this count will appear in <#{STARBOARD_CHANNEL}>.",
            ephemeral=True,
        )


def setup(bot: discord.Bot):
    bot.add_cog(StarboardCog(bot))