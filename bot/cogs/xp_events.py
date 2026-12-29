# ============================================================
#  THE ARCHITECT BOT — cogs/xp_events.py
#  XP Multipliers, Voice XP, XP Decay
#  /xpmultiplier — staff toggles double XP events
#  Voice XP — members earn XP for time in voice
#  XP Decay — inactive members lose XP over 30 days
# ============================================================

import logging
from datetime import datetime, time, timezone, timedelta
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


def set_xp_multiplier(multiplier: float, end_time: datetime) -> None:
    """Sets the global XP multiplier and end time."""
    global xp_multiplier, multiplier_end
    xp_multiplier = multiplier
    multiplier_end = end_time


def get_xp_multiplier_info() -> tuple[float, datetime | None]:
    """Returns active multiplier value and end time, resetting if expired."""
    global xp_multiplier, multiplier_end
    now = datetime.now(timezone.utc)
    if multiplier_end and now >= multiplier_end:
        xp_multiplier = 1.0
        multiplier_end = None
    return xp_multiplier, multiplier_end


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

    # ── Voice XP Loop ─────────────────────────────────────────

    @tasks.loop(minutes=VOICE_XP_INTERVAL)
    async def voice_xp_loop(self):
        """Award XP to members currently in voice channels."""
        from cogs.leveling import level_from_xp  # leveling.py imports this file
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

                    try:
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
                            old_level, record.current_level = record.current_level, level_from_xp(record.total_xp)
                            new_level = record.current_level
                            await session.commit()

                        leveling = self.bot.get_cog("LevelingCog")
                        if leveling and new_level > old_level:
                            await leveling._handle_level_up(member, guild, new_level, old_level=old_level)
                    except Exception as e:  # an error that leaves this function stops the timer until Franklin restarts
                        log.error(f"Could not save the voice XP of {member}: {e}")

    @voice_xp_loop.before_loop
    async def before_voice_xp(self):
        await self.bot.wait_until_ready()

    # ── XP Decay Loop ─────────────────────────────────────────

    @tasks.loop(time=time(3, tzinfo=timezone.utc))
    async def decay_loop(self):
        """
        Daily check — members inactive for 30+ days lose 2% XP.
        Only affects members above Level 5.
        """
        cutoff = datetime.utcnow() - timedelta(days=DECAY_INACTIVE_DAYS)

        for guild in self.bot.guilds:
            try:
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
            except Exception as e:
                log.error(f"XP decay failed in {guild.name}: {e}")
                continue

            if inactive:
                log.info(f"XP decay applied to {len(inactive)} inactive members in {guild.name}")

    @decay_loop.before_loop
    async def before_decay(self):
        await self.bot.wait_until_ready()



    # ── Channel XP Multipliers ────────────────────────────────

    # Channel-specific XP multipliers: {channel_id: multiplier}
    # Managed via /xp action:multiplier channel:#channel multiplier:2.0
    _channel_multipliers: dict = {}


def setup(bot: discord.Bot):
    bot.add_cog(XPEventsCog(bot))