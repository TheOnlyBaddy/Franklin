# ============================================================
#  THE ARCHITECT BOT — cogs/wordfilter.py
#  Word filter — persisted to PostgreSQL
#  Survives bot restarts
# ============================================================

import asyncio
import logging
import re
from datetime import datetime
import discord
import config
from config import Channels, Roles
from discord.ext import commands
from sqlalchemy import select, delete
from database.db import get_session
from database.models import FilteredWord, FilterExemptChannel
from utils.checks import is_staff, is_moderator
from utils.embeds import server_log

log = logging.getLogger("architect.wordfilter")

CH_INCIDENT_LOGS = Channels.INCIDENT_LOGS

STAFF_ROLE_NAMES = {
    "The Godfather", "The Underboss", "The Consigliere",
    "The Lawyer", "The Enforcer", "The Soldier",
    "The Associate", "The Prospect",
}


class WordFilterCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # In-memory cache loaded from DB on startup
        self._banned_words: dict[int, set[str]] = {}      # {guild_id: {words}}
        self._exempt_channels: dict[int, set[int]] = {}   # {guild_id: {channel_ids}}

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Load word filter and exempt channels from DB into memory cache."""
        while True:
            try:
                await self._load()
                return
            except Exception as e:
                log.error(f"Could not load the word filter, trying again in 60s: {e}")
                await asyncio.sleep(60)

    async def _load(self) -> None:
        async with await get_session() as session:
            # Load words
            words_result = await session.execute(select(FilteredWord))
            for row in words_result.scalars().all():
                if row.guild_id not in self._banned_words:
                    self._banned_words[row.guild_id] = set()
                self._banned_words[row.guild_id].add(row.word)

            # Load exempt channels
            exempt_result = await session.execute(select(FilterExemptChannel))
            for row in exempt_result.scalars().all():
                if row.guild_id not in self._exempt_channels:
                    self._exempt_channels[row.guild_id] = set()
                self._exempt_channels[row.guild_id].add(row.channel_id)

        total_words    = sum(len(w) for w in self._banned_words.values())
        total_channels = sum(len(c) for c in self._exempt_channels.values())
        log.info(f"Word filter loaded: {total_words} words, {total_channels} exempt channels")

    def _contains_banned(self, guild_id: int, content: str) -> str | None:
        words = self._banned_words.get(guild_id, set())
        content_lower = content.lower()
        for word in words:
            if re.search(r'\b' + re.escape(word) + r'\b', content_lower):
                return word
        return None

    def _is_exempt(self, guild_id: int, channel_id: int) -> bool:
        return channel_id in self._exempt_channels.get(guild_id, set())

    def _is_staff(self, member: discord.Member) -> bool:
        return any(r.name in STAFF_ROLE_NAMES for r in member.roles)

    async def _handle_violation(self, message: discord.Message, matched: str) -> None:
        try:
            await message.delete()
        except discord.Forbidden:
            pass

        try:
            await message.channel.send(
                embed=discord.Embed(
                    description=f"⚠️ {message.author.mention} — your message was removed for containing a banned word.",
                    colour=0xF39C12,
                ),
                delete_after=5,
            )
        except discord.HTTPException:
            pass

        ch = config.get_incident_log_channel(message.guild)
        if ch:
            embed = server_log(
                "Word Filter Triggered",
                (
                    f"**Member:** {message.author.mention} (`{message.author.id}`)\n"
                    f"**Channel:** {message.channel.mention}\n"
                    f"**Matched:** `{matched}`\n"
                    f"**Message:** {message.content[:200]}"
                ),
                0xF39C12,
            )
            await ch.send(embed=embed)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return
        if self._is_exempt(message.guild.id, message.channel.id):
            return
        if isinstance(message.author, discord.Member) and self._is_staff(message.author):
            return

        matched = self._contains_banned(message.guild.id, message.content)
        if matched:
            await self._handle_violation(message, matched)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.author.bot or not after.guild or after.guild.id != config.GUILD_ID:
            return
        if self._is_exempt(after.guild.id, after.channel.id):
            return
        if isinstance(after.author, discord.Member) and self._is_staff(after.author):
            return

        matched = self._contains_banned(after.guild.id, after.content)
        if matched:
            await self._handle_violation(after, matched)

    wordfilter_group = discord.SlashCommandGroup(
        "wordfilter",
        "Manage the word filter settings.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )

    @wordfilter_group.command(name="add", description="Add a word to the filter. Moderator+ only.")
    @is_moderator()
    async def addword(
        self,
        ctx: discord.ApplicationContext,
        word: discord.Option(str, "Word to ban", required=True, max_length=100),
    ) -> None:
        await ctx.defer(ephemeral=True)
        word_clean = word.lower().strip()

        async with await get_session() as session:
            existing = await session.execute(
                select(FilteredWord).where(
                    FilteredWord.guild_id == ctx.guild.id,
                    FilteredWord.word == word_clean,
                )
            )
            if existing.scalar_one_or_none():
                await ctx.respond(f"❌ `{word_clean}` is already in the filter.", ephemeral=True)
                return

            session.add(FilteredWord(
                guild_id=ctx.guild.id,
                word=word_clean,
                added_by=ctx.author.id,
                added_at=datetime.utcnow(),
            ))
            await session.commit()

        if ctx.guild.id not in self._banned_words:
            self._banned_words[ctx.guild.id] = set()
        self._banned_words[ctx.guild.id].add(word_clean)

        count = len(self._banned_words[ctx.guild.id])
        await ctx.respond(f"✅ `{word_clean}` added to the filter. Total: **{count}** words.", ephemeral=True)
        log.info(f"{ctx.author} added a word to the word filter")

    @wordfilter_group.command(name="remove", description="Remove a word from the filter. Moderator+ only.")
    @is_moderator()
    async def removeword(
        self,
        ctx: discord.ApplicationContext,
        word: discord.Option(str, "Word to remove", required=True, max_length=100),
    ) -> None:
        await ctx.defer(ephemeral=True)
        word_clean = word.lower().strip()

        async with await get_session() as session:
            result = await session.execute(
                select(FilteredWord).where(
                    FilteredWord.guild_id == ctx.guild.id,
                    FilteredWord.word == word_clean,
                )
            )
            row = result.scalar_one_or_none()
            if not row:
                await ctx.respond(f"❌ `{word_clean}` is not in the filter.", ephemeral=True)
                return
            await session.delete(row)
            await session.commit()

        self._banned_words.get(ctx.guild.id, set()).discard(word_clean)
        await ctx.respond(f"✅ `{word_clean}` removed from the filter.", ephemeral=True)

    @wordfilter_group.command(name="list", description="View all filtered words. Moderator+ only.")
    @is_moderator()
    async def wordlist(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        words = sorted(self._banned_words.get(ctx.guild.id, set()))
        if not words:
            await ctx.respond("No words are currently filtered.", ephemeral=True)
            return

        embed = discord.Embed(
            title=f"🚫  Word Filter ({len(words)} words)",
            description=", ".join(f"`{w}`" for w in words),
            colour=0xE74C3C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)

    @wordfilter_group.command(name="exempt", description="Toggle word filter exemption for a channel. Staff only.")
    @is_staff()
    async def filterexempt(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to toggle", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        exempt = self._exempt_channels.get(ctx.guild.id, set())

        async with await get_session() as session:
            if channel.id in exempt:
                await session.execute(
                    delete(FilterExemptChannel).where(
                        FilterExemptChannel.guild_id == ctx.guild.id,
                        FilterExemptChannel.channel_id == channel.id,
                    )
                )
                await session.commit()
                exempt.discard(channel.id)
                await ctx.respond(f"✅ {channel.mention} is no longer exempt.", ephemeral=True)
            else:
                session.add(FilterExemptChannel(guild_id=ctx.guild.id, channel_id=channel.id))
                await session.commit()
                if ctx.guild.id not in self._exempt_channels:
                    self._exempt_channels[ctx.guild.id] = set()
                self._exempt_channels[ctx.guild.id].add(channel.id)
                await ctx.respond(f"✅ {channel.mention} is now exempt from the word filter.", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(WordFilterCog(bot))