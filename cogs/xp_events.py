# ============================================================
#  THE ARCHITECT BOT — cogs/xp_events.py
#  XP Multipliers, Voice XP, XP Decay
#  /xpmultiplier — staff toggles double XP events
#  Voice XP — members earn XP for time in voice
#  XP Decay — inactive members lose XP over 30 days
# ============================================================

import logging
from datetime import datetime, timezone, timedelta
import discord
from config import Channels, Roles
from discord.ext import commands, tasks
from sqlalchemy import select
from database.db import get_session
from database.models import MemberXP
from utils.checks import is_staff

log = logging.getLogger("architect.xp_events")

CHANNEL_RANK_BOARD  = Channels.RANK_BOARD
VOICE_XP_PER_MINUTE = 5       # XP awarded per minute in voice
VOICE_XP_INTERVAL   = 5       # Check every 5 minutes
DECAY_INACTIVE_DAYS = 30      # Days before decay starts
DECAY_PERCENT       = 0.02    # Lose 2% XP per decay cycle
DECAY_MIN_LEVEL     = 5       # Only decay members above this level

# Global multiplier state
xp_multiplier: float = 1.0
multiplier_end: datetime | None = None


class XPEventsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # Track voice join times: {user_id: join_datetime}
        self._voice_times: dict[int, datetime] = {}
        self.voice_xp_loop.start()
        self.decay_loop.start()

    def cog_unload(self):
        self.voice_xp_loop.cancel()
        self.decay_loop.cancel()

    # ── XP Multiplier ─────────────────────────────────────────

    @discord.slash_command(name="xpmultiplier", description="Toggle a double XP event. Staff only.")
    @is_staff()
    async def xpmultiplier(
        self,
        ctx: discord.ApplicationContext,
        multiplier: discord.Option(float, "Multiplier value (e.g. 2.0 for double XP)", required=True),
        duration: discord.Option(str, "Duration: 1h, 6h, 12h, 24h", required=True),
    ) -> None:
        global xp_multiplier, multiplier_end
        await ctx.defer(ephemeral=False)

        unit = duration[-1].lower()
        try:
            amount = int(duration[:-1])
        except ValueError:
            await ctx.respond("❌ Invalid duration. Use: `1h`, `6h`, `12h`, `24h`", ephemeral=True)
            return

        if unit == "h":
            delta = timedelta(hours=amount)
        elif unit == "d":
            delta = timedelta(days=amount)
        else:
            await ctx.respond("❌ Use `h` for hours or `d` for days.", ephemeral=True)
            return

        xp_multiplier = multiplier
        multiplier_end = datetime.now(timezone.utc) + delta

        embed = discord.Embed(
            title="⚡  XP Event Active!",
            description=(
                f"**{multiplier}x XP** is now active for **{duration}**!\n\n"
                f"All messages will earn **{multiplier}x** the normal XP.\n"
                f"Event ends <t:{int(multiplier_end.timestamp())}:R>.\n\n"
                "*Get chatting — the estate rewards the active.*"
            ),
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")

        channel = ctx.guild.get_channel(CHANNEL_RANK_BOARD)
        if channel:
            await channel.send(embed=embed)
        await ctx.respond(embed=embed)
        log.info(f"{ctx.author} started {multiplier}x XP event for {duration}")

    @discord.slash_command(name="xpstatus", description="Check current XP multiplier status.")
    async def xpstatus(self, ctx: discord.ApplicationContext) -> None:
        global xp_multiplier, multiplier_end

        now = datetime.now(timezone.utc)
        if multiplier_end and now < multiplier_end:
            desc = (
                f"**Active Multiplier:** {xp_multiplier}x\n"
                f"**Ends:** <t:{int(multiplier_end.timestamp())}:R>"
            )
            colour = 0xC9A84C
        else:
            xp_multiplier = 1.0
            desc = "No active XP event. Standard XP rates apply."
            colour = 0x555555

        embed = discord.Embed(title="⚡  XP Status", description=desc, colour=colour)
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── Voice XP Loop ─────────────────────────────────────────

    @tasks.loop(minutes=VOICE_XP_INTERVAL)
    async def voice_xp_loop(self):
        """Award XP to members currently in voice channels."""
        global xp_multiplier, multiplier_end

        now = datetime.now(timezone.utc)
        # Reset multiplier if expired
        if multiplier_end and now > multiplier_end:
            xp_multiplier = 1.0
            multiplier_end = None

        for guild in self.bot.guilds:
            for vc in guild.voice_channels:
                for member in vc.members:
                    if member.bot:
                        continue
                    if member.voice.self_mute and member.voice.self_deaf:
                        continue  # Don't award XP to AFK/muted+deafened members

                    xp = int(VOICE_XP_PER_MINUTE * VOICE_XP_INTERVAL * xp_multiplier)

                    async with await get_session() as session:
                        result = await session.execute(
                            select(MemberXP).where(
                                MemberXP.guild_id == guild.id,
                                MemberXP.user_id == member.id,
                            )
                        )
                        record = result.scalar_one_or_none()

                        if record is None:
                            record = MemberXP(
                                guild_id=guild.id,
                                user_id=member.id,
                                total_xp=0,
                                current_level=0,
                                messages_sent=0,
                                last_xp_at=datetime.utcnow(),
                                joined_at=datetime.utcnow(),
                            )
                            session.add(record)

                        record.total_xp += xp
                        record.last_xp_at = datetime.utcnow()
                        await session.commit()

    @voice_xp_loop.before_loop
    async def before_voice_xp(self):
        await self.bot.wait_until_ready()

    # ── XP Decay Loop ─────────────────────────────────────────

    @tasks.loop(hours=24)
    async def decay_loop(self):
        """
        Daily check — members inactive for 30+ days lose 2% XP.
        Only affects members above Level 5.
        """
        now = datetime.now(timezone.utc)
        if now.hour != 3:  # Run at 3:00 UTC
            return

        cutoff = datetime.utcnow() - timedelta(days=DECAY_INACTIVE_DAYS)

        for guild in self.bot.guilds:
            async with await get_session() as session:
                result = await session.execute(
                    select(MemberXP).where(
                        MemberXP.guild_id == guild.id,
                        MemberXP.last_xp_at < cutoff,
                        MemberXP.current_level > DECAY_MIN_LEVEL,
                    )
                )
                inactive = result.scalars().all()

                for record in inactive:
                    decay = int(record.total_xp * DECAY_PERCENT)
                    record.total_xp = max(0, record.total_xp - decay)
                    log.debug(f"XP decay: {record.user_id} lost {decay} XP")

                await session.commit()

            if inactive:
                log.info(f"XP decay applied to {len(inactive)} inactive members in {guild.name}")

    @decay_loop.before_loop
    async def before_decay(self):
        await self.bot.wait_until_ready()



    # ── Channel XP Multipliers ────────────────────────────────

    # Channel-specific XP multipliers: {channel_id: multiplier}
    # Staff can add/remove these with /channelxp
    _channel_multipliers: dict = {}

    channelxp_group = discord.SlashCommandGroup(name="channelxp", description="Manage channel XP multipliers. Staff only.")

    @channelxp_group.command(name="set", description="Set an XP multiplier for a specific channel. Staff only.")
    @is_staff()
    async def channelxp(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to set multiplier for", required=True),
        multiplier: discord.Option(float, "Multiplier (e.g. 2.0 for double, 0 to remove)", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if multiplier <= 0:
            XPEventsCog._channel_multipliers.pop(channel.id, None)
            await ctx.respond(f"✅ XP multiplier removed from {channel.mention}.", ephemeral=True)
        else:
            XPEventsCog._channel_multipliers[channel.id] = multiplier
            await ctx.respond(f"✅ {channel.mention} now gives **{multiplier}x** XP.", ephemeral=True)
        log.info(f"{ctx.author} set channel XP multiplier for #{channel.name} to {multiplier}")

    @channelxp_group.command(name="list", description="View all channel XP multipliers. Staff only.")
    @is_staff()
    async def channelxplist(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        if not XPEventsCog._channel_multipliers:
            await ctx.respond("No channel XP multipliers set.", ephemeral=True)
            return

        lines = []
        for ch_id, mult in XPEventsCog._channel_multipliers.items():
            ch = ctx.guild.get_channel(ch_id)
            name = ch.mention if ch else f""
            lines.append(f"{name} — **{mult}x** XP")

        embed = discord.Embed(
            title="⚡  Channel XP Multipliers",
            description="\n".join(lines),
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)

    test_xp_group = discord.SlashCommandGroup(name="test-xp", description="Test voice XP and decay routines. Staff only.")

    @test_xp_group.command(name="voice", description="Award voice XP to all eligible voice members immediately. Staff only.")
    @is_staff()
    async def test_voice_xp(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        await self.voice_xp_loop()
        await ctx.respond("✅ Voice XP cycle executed immediately.", ephemeral=True)

    @test_xp_group.command(name="decay", description="Force an XP decay check cycle immediately. Staff only.")
    @is_staff()
    async def test_xp_decay(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        
        cutoff = datetime.utcnow() - timedelta(days=DECAY_INACTIVE_DAYS)
        decayed_count = 0
        lines = []

        for guild in self.bot.guilds:
            async with await get_session() as session:
                result = await session.execute(
                    select(MemberXP).where(
                        MemberXP.guild_id == guild.id,
                        MemberXP.last_xp_at < cutoff,
                        MemberXP.current_level > DECAY_MIN_LEVEL,
                    )
                )
                inactive = result.scalars().all()

                for record in inactive:
                    decay = int(record.total_xp * DECAY_PERCENT)
                    record.total_xp = max(0, record.total_xp - decay)
                    decayed_count += 1
                    member = guild.get_member(record.user_id)
                    name = member.display_name if member else f"ID: {record.user_id}"
                    lines.append(f"• **{name}**: -{decay} XP (inactive since {record.last_xp_at.strftime('%Y-%m-%d')})")
                    
                await session.commit()
        
        if decayed_count > 0:
            embed = discord.Embed(
                title="📉  XP Decay Cycle Executed",
                description=f"Applied XP decay to **{decayed_count}** inactive members:\n\n" + "\n".join(lines[:20]),
                colour=0xE74C3C
            )
            embed.set_footer(text="The Richmen's · Est. 2024")
            await ctx.respond(embed=embed, ephemeral=True)
        else:
            await ctx.respond("ℹ️ No inactive members matching decay criteria (Level > 5 and > 30 days inactive).", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(XPEventsCog(bot))