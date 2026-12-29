import asyncio
import logging
import discord
import config
from config import Channels, Roles
from discord.ext import commands
from sqlalchemy import delete, select
from database.db import get_session
from database.models import StarboardEntry
from utils.checks import is_staff

log = logging.getLogger("architect.starboard")

STAR_THRESHOLD = 3       # Stars needed to get on the board
STAR_EMOJI     = "⭐"


def get_starboard_channel(guild: discord.Guild | None) -> discord.TextChannel | None:
    """Dynamically resolve the starboard channel by ID or slug lookup."""
    if not guild:
        return None
    ch_id = getattr(config.Channels, "STARBOARD", 0)
    if ch_id and ch_id > 0:
        c = guild.get_channel(ch_id)
        if c:
            return c
    return config.get_log_channel(guild, "STARBOARD", "starboard")


class StarboardCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # What the starboard_entries table holds, as far as it was needed: {original_msg_id: starboard_msg_id}
        self._posted: dict[int, int] = {}
        self._lock = asyncio.Lock()  # two stars at the same moment must not post twice

    async def _find_post(self, message_id: int) -> int | None:
        if message_id not in self._posted:
            async with await get_session() as session:
                saved = await session.scalar(select(StarboardEntry.star_message_id).where(StarboardEntry.orig_message_id == message_id))
            if saved:
                self._posted[message_id] = saved
        return self._posted.get(message_id)

    async def _remember(self, message: discord.Message, post_id: int, stars: int) -> None:
        self._posted[message.id] = post_id
        try:
            async with await get_session() as session:
                session.add(StarboardEntry(guild_id=message.guild.id, orig_message_id=message.id, star_message_id=post_id, author_id=message.author.id, star_count=stars))
                await session.commit()
        except Exception as e:
            log.error(f"Could not save the starboard post of message {message.id}: {e}")

    async def _forget(self, message_id: int) -> None:
        self._posted.pop(message_id, None)
        async with await get_session() as session:
            await session.execute(delete(StarboardEntry).where(StarboardEntry.orig_message_id == message_id))
            await session.commit()

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        async with self._lock:
            await self._star_added(payload)

    async def _star_added(self, payload: discord.RawReactionActionEvent) -> None:
        if payload.guild_id != config.GUILD_ID:
            return
        if str(payload.emoji) != STAR_EMOJI:
            return

        guild   = self.bot.get_guild(payload.guild_id)
        if not guild:
            return
        channel = guild.get_channel(payload.channel_id)
        if not channel:
            return

        starboard = get_starboard_channel(guild)
        if not starboard:
            return

        # Don't star bot messages or starboard channel itself
        if channel.id == starboard.id:
            return

        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.HTTPException:
            return

        if message.author.bot:
            return

        # Count stars
        star_count = 0
        for reaction in message.reactions:
            if str(reaction.emoji) == STAR_EMOJI:
                star_count = reaction.count
                break

        if star_count < STAR_THRESHOLD:
            return

        # Already posted — update star count
        if post_id := await self._find_post(message.id):
            try:
                sb_msg = await starboard.fetch_message(post_id)
                await sb_msg.edit(
                    content=f"{STAR_EMOJI} **{star_count}** | {channel.mention}"
                )
            except discord.NotFound:
                await self._forget(message.id)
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
        await self._remember(message, sb_msg.id, star_count)
        log.info(f"Starred message {message.id} by {message.author} ({star_count} stars)")

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent) -> None:
        if payload.guild_id != config.GUILD_ID:
            return
        if str(payload.emoji) != STAR_EMOJI:
            return
        async with self._lock:
            post_id = await self._find_post(payload.message_id)
            if post_id:
                await self._star_removed(payload, post_id)

    async def _star_removed(self, payload: discord.RawReactionActionEvent, post_id: int) -> None:
        guild   = self.bot.get_guild(payload.guild_id)
        if not guild:
            return
        channel = guild.get_channel(payload.channel_id)
        if not channel:
            return

        starboard = get_starboard_channel(guild)
        if not starboard:
            return

        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.HTTPException:
            return

        star_count = 0
        for reaction in message.reactions:
            if str(reaction.emoji) == STAR_EMOJI:
                star_count = reaction.count
                break

        # Remove from starboard if stars drop below threshold
        if star_count < STAR_THRESHOLD:
            try:
                sb_msg = await starboard.fetch_message(post_id)
                await sb_msg.delete()
            except discord.NotFound:
                pass
            await self._forget(message.id)
        else:
            # Update count
            try:
                sb_msg = await starboard.fetch_message(post_id)
                await sb_msg.edit(content=f"{STAR_EMOJI} **{star_count}** | {channel.mention}")
            except discord.NotFound:
                pass

    @discord.slash_command(
        name="starboard-setup",
        description="Configure the starboard threshold and target channel. Staff only.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )
    @is_staff()
    async def starboard_setup(
        self,
        ctx: discord.ApplicationContext,
        threshold: discord.Option(int, "Stars needed to appear on the board", required=False, default=3),
        channel: discord.Option(discord.TextChannel, "Target starboard channel (optional)", required=False, default=None),
    ) -> None:
        await ctx.defer(ephemeral=True)
        global STAR_THRESHOLD
        STAR_THRESHOLD = threshold

        if channel:
            config.Channels.STARBOARD = channel.id

        sb_ch = get_starboard_channel(ctx.guild)
        ch_mention = sb_ch.mention if sb_ch else "`#starboard`"

        await ctx.respond(
            f"✅ **Starboard Configuration Updated!**\n"
            f"• **Threshold:** **{threshold}** ⭐\n"
            f"• **Target Channel:** {ch_mention}",
            ephemeral=True,
        )


def setup(bot: discord.Bot):
    bot.add_cog(StarboardCog(bot))