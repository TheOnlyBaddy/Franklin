# ============================================================
#  THE ARCHITECT BOT — cogs/streaks.py
#  Daily XP bonus — first message of the day earns 2x XP
#  Streak system — consecutive daily activity earns multipliers
#  /streak — check your current streak
#  /streakleaderboard — top streaks in the server
# ============================================================

import logging
from datetime import datetime, timezone, date
import discord
import config
from config import Channels, Roles
from discord.ext import commands
from sqlalchemy import select, text
from database.db import get_session
from utils.embeds import server_log

log = logging.getLogger("architect.streaks")

CHANNEL_RANK_BOARD = Channels.RANK_BOARD

# Streak multipliers
STREAK_MULTIPLIERS = {
    3:  1.25,   # 3 day streak  — 1.25x XP
    7:  1.5,    # 7 day streak  — 1.5x XP
    14: 1.75,   # 14 day streak — 1.75x XP
    30: 2.0,    # 30 day streak — 2x XP
}

DAILY_BONUS_XP = 50  # Bonus XP for first message of the day


class StreaksCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # In-memory: {(guild_id, user_id): {"streak": int, "last_date": date, "today_claimed": bool}}
        self._streaks: dict[tuple, dict] = {}

    def _get_streak_data(self, guild_id: int, user_id: int) -> dict:
        key = (guild_id, user_id)
        if key not in self._streaks:
            self._streaks[key] = {"streak": 0, "last_date": None, "today_claimed": False}
        return self._streaks[key]

    def _get_multiplier(self, streak: int) -> float:
        multiplier = 1.0
        for threshold, mult in sorted(STREAK_MULTIPLIERS.items()):
            if streak >= threshold:
                multiplier = mult
        return multiplier

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return

        key   = (message.guild.id, message.author.id)
        data  = self._get_streak_data(message.guild.id, message.author.id)
        today = date.today()

        # Already claimed today
        if data["today_claimed"] and data["last_date"] == today:
            return

        last = data["last_date"]

        if last is None:
            # First ever message
            data["streak"] = 1
        elif last == today:
            # Already active today
            return
        elif (today - last).days == 1:
            # Consecutive day — extend streak
            data["streak"] += 1
        else:
            # Streak broken
            data["streak"] = 1

        data["last_date"]     = today
        data["today_claimed"] = True

        streak     = data["streak"]
        multiplier = self._get_multiplier(streak)
        bonus_xp   = int(DAILY_BONUS_XP * multiplier)

        # Award bonus XP
        from database.models import MemberXP
        async with await get_session() as session:
            result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == message.guild.id,
                    MemberXP.user_id == message.author.id,
                )
            )
            record = result.scalar_one_or_none()

            if record:
                record.total_xp += bonus_xp
                await session.commit()

        # Notify on milestone streaks
        milestone = streak in {3, 7, 14, 30, 60, 100}
        if milestone:
            try:
                embed = discord.Embed(
                    title="🔥  Streak Milestone!",
                    description=(
                        f"{message.author.mention} has been active for **{streak} days** in a row!\n\n"
                        f"**Streak Bonus:** {multiplier}x XP multiplier active\n"
                        f"**Daily Bonus:** +{bonus_xp} XP today"
                    ),
                    colour=0xC9A84C,
                )
                embed.set_footer(text="The Richmen's · Est. 2024")
                channel = message.guild.get_channel(CHANNEL_RANK_BOARD)
                if channel:
                    await channel.send(embed=embed)
            except discord.HTTPException:
                pass

        log.debug(f"Daily bonus: {message.author} — streak {streak} — +{bonus_xp} XP")

    streak_group = discord.SlashCommandGroup("streak", "Streak commands.")

    # ── /streak ───────────────────────────────────────────────

    @streak_group.command(name="check", description="Check your daily activity streak.")
    async def streak(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to check (default: yourself)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=False)

        target = member or ctx.author
        data   = self._get_streak_data(ctx.guild.id, target.id)
        streak = data["streak"]
        mult   = self._get_multiplier(streak)
        today  = date.today()
        active_today = data["last_date"] == today

        embed = discord.Embed(
            title=f"🔥  {target.display_name}'s Streak",
            colour=0xC9A84C,
        )

        fire = "🔥" * min(streak, 10)
        embed.description = fire if fire else "No streak yet"

        embed.add_field(name="Current Streak", value=f"**{streak}** day(s)", inline=True)
        embed.add_field(name="XP Multiplier", value=f"**{mult}x**", inline=True)
        embed.add_field(name="Active Today", value="✅ Yes" if active_today else "❌ Not yet", inline=True)

        # Next milestone
        next_milestone = None
        for threshold in sorted(STREAK_MULTIPLIERS.keys()):
            if streak < threshold:
                next_milestone = threshold
                break

        if next_milestone:
            embed.add_field(
                name="Next Milestone",
                value=f"**{next_milestone - streak}** more day(s) for {STREAK_MULTIPLIERS[next_milestone]}x XP",
                inline=False,
            )

        embed.set_footer(text="The Richmen's · Est. 2024")
        if target.display_avatar:
            embed.set_thumbnail(url=target.display_avatar.url)

        await ctx.respond(embed=embed)

    # ── /streakleaderboard ────────────────────────────────────

    @streak_group.command(name="leaderboard", description="Top streaks in the server.")
    async def streakleaderboard(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

        guild_streaks = [
            (uid, data["streak"])
            for (gid, uid), data in self._streaks.items()
            if gid == ctx.guild.id and data["streak"] > 0
        ]

        if not guild_streaks:
            await ctx.respond(
                embed=discord.Embed(description="No streak data yet.", colour=0xC9A84C),
            )
            return

        guild_streaks.sort(key=lambda x: x[1], reverse=True)
        top = guild_streaks[:10]

        medals = ["🥇", "🥈", "🥉"]
        lines  = []
        for i, (user_id, streak) in enumerate(top):
            member = ctx.guild.get_member(user_id)
            name   = member.display_name if member else f"Unknown ({user_id})"
            mult   = self._get_multiplier(streak)
            prefix = medals[i] if i < 3 else f"`#{i+1}`"
            lines.append(f"{prefix} **{name}** — 🔥 {streak} day(s) · {mult}x XP")

        embed = discord.Embed(
            title="🔥  Streak Leaderboard",
            description="\n".join(lines),
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)


def setup(bot: discord.Bot):
    bot.add_cog(StreaksCog(bot))