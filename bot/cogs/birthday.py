# ============================================================
#  THE ARCHITECT BOT — cogs/birthday.py
#  Birthday system — members set their birthday,
#  bot announces it on the day in #grand-entrance
# ============================================================

import logging
from calendar import isleap
from datetime import datetime, time, timezone
from discord.ext import commands, tasks
import discord
import config
from config import Channels, Roles
from database.db import get_session
from sqlalchemy import select, text

log = logging.getLogger("architect.birthday")

CHANNEL_BIRTHDAY    = Channels.GRAND_ENTRANCE  # #grand-entrance


class BirthdayCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.birthday_check.start()

    def cog_unload(self):
        self.birthday_check.cancel()

    @tasks.loop(time=time(8, tzinfo=timezone.utc))
    async def birthday_check(self):
        """Check for birthdays every day at 8:00 UTC."""
        now = datetime.now(timezone.utc)

        # In years without 29 February, those birthdays are celebrated on the 28th
        leap_day_too = (now.month, now.day) == (2, 28) and not isleap(now.year)

        # An error that leaves this function stops the timer until Franklin restarts
        try:
            async with await get_session() as session:
                result = await session.execute(
                    text("SELECT user_id, guild_id, birth_year FROM birthdays WHERE birth_month = :m AND birth_day IN (:d, :d2)"),
                    {"m": now.month, "d": now.day, "d2": 29 if leap_day_too else now.day}
                )
                birthdays = result.fetchall()
        except Exception as e:
            log.error(f"Could not read today's birthdays: {e}")
            return

        for user_id, guild_id, birth_year in birthdays:
            if guild_id != config.GUILD_ID:
                continue
            guild = self.bot.get_guild(guild_id)
            if not guild:
                continue
            member = guild.get_member(user_id)
            if not member:
                continue
            channel = guild.get_channel(CHANNEL_BIRTHDAY)
            if not channel:
                continue

            age_str = ""
            if birth_year is not None:
                age = now.year - birth_year
                age_str = f" turning **{age}**"

            embed = discord.Embed(
                title="🎂  Happy Birthday!",
                description=(
                    f"The estate celebrates you today, {member.mention}{age_str}! 🥂\n\n"
                    f"*Wishing you a day as luxurious as The Richmen's itself.*"
                ),
                colour=0xC9A84C,
            )
            embed.set_thumbnail(url=member.display_avatar.url if member.display_avatar else discord.Embed.Empty)
            embed.set_footer(text="The Richmen's · Est. 2024")
            try:
                await channel.send(embed=embed)
            except Exception as e:
                log.error(f"Could not announce the birthday of {member}: {e}")
                continue
            log.info(f"Birthday announced for {member} (age: {now.year - birth_year if birth_year else 'N/A'})")

    @birthday_check.before_loop
    async def before_birthday(self):
        await self.bot.wait_until_ready()

    birthday_group = discord.SlashCommandGroup("birthday", "Birthday commands.")

    @birthday_group.command(name="set", description="Set your birthday for the server celebration.")
    async def setbirthday(
        self,
        ctx: discord.ApplicationContext,
        day: discord.Option(int, "Day (1-31)", required=True, min_value=1, max_value=31),
        month: discord.Option(int, "Month (1-12)", required=True, min_value=1, max_value=12),
        year: discord.Option(int, "Birth year (e.g. 2000) to calculate your exact age", required=True, min_value=1900, max_value=2100),
    ) -> None:
        await ctx.defer(ephemeral=True)

        # Validate date
        try:
            datetime(year, month, day)
        except ValueError:
            await ctx.respond("❌ Invalid date. Please check the day, month, and year.", ephemeral=True)
            return

        # Ensure year is not in the future
        now_year = datetime.now(timezone.utc).year
        if year > now_year:
            await ctx.respond("❌ Birth year cannot be in the future.", ephemeral=True)
            return

        async with await get_session() as session:
            await session.execute(
                text("""
                    INSERT INTO birthdays (user_id, guild_id, birth_month, birth_day, birth_year)
                    VALUES (:uid, :gid, :m, :d, :y)
                    ON CONFLICT (user_id, guild_id) DO UPDATE
                    SET birth_month = :m, birth_day = :d, birth_year = :y
                """),
                {"uid": ctx.author.id, "gid": ctx.guild.id, "m": month, "d": day, "y": year}
            )
            await session.commit()

        await ctx.respond(
            f"✅ Birthday set to **{day}/{month}/{year}**. The estate will celebrate you on your day.",
            ephemeral=True,
        )

    @birthday_group.command(name="remove", description="Remove your birthday from the system.")
    async def removebirthday(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        async with await get_session() as session:
            await session.execute(
                text("DELETE FROM birthdays WHERE user_id = :uid AND guild_id = :gid"),
                {"uid": ctx.author.id, "gid": ctx.guild.id}
            )
            await session.commit()

        await ctx.respond("✅ Your birthday has been removed.", ephemeral=True)

    @birthday_group.command(name="next", description="See upcoming birthdays in the server.")
    async def nextbirthdays(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

        async with await get_session() as session:
            result = await session.execute(
                text("SELECT user_id, birth_month, birth_day, birth_year FROM birthdays WHERE guild_id = :gid ORDER BY birth_month, birth_day"),
                {"gid": ctx.guild.id}
            )
            rows = result.fetchall()

        if not rows:
            await ctx.respond(embed=discord.Embed(description="No birthdays set yet.", colour=0xC9A84C))
            return

        now = datetime.now(timezone.utc)
        rows = sorted(rows, key=lambda row: ((row[1], row[2]) < (now.month, now.day), row[1], row[2]))  # from today on
        lines = []
        for user_id, month, day, birth_year in rows[:10]:
            member = ctx.guild.get_member(user_id)
            name = member.display_name if member else f"Unknown ({user_id})"
            
            # Calculate upcoming age if birth year is set
            if birth_year is not None:
                # If the birthday has passed this year, their next birthday will be next year
                if (month < now.month) or (month == now.month and day < now.day):
                    upcoming_age = (now.year + 1) - birth_year
                else:
                    upcoming_age = now.year - birth_year
                lines.append(f"🎂 **{name}** — {day:02d}/{month:02d} (Turning {upcoming_age})")
            else:
                lines.append(f"🎂 **{name}** — {day:02d}/{month:02d}")

        embed = discord.Embed(
            title="🎂  Upcoming Birthdays",
            description="\n".join(lines),
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)


def setup(bot: discord.Bot):
    bot.add_cog(BirthdayCog(bot))