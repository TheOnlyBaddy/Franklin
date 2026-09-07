# ============================================================
#  THE ARCHITECT BOT — cogs/giveaway.py
#  /giveaway — staff starts timed giveaway, bot picks winner
# ============================================================

import logging
import asyncio
import random
from datetime import datetime, timedelta, timezone
import discord
from discord.ext import commands
from utils.checks import is_staff

log = logging.getLogger("architect.giveaway")


class GiveawayCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._active: dict[int, dict] = {}  # message_id: data

    giveaway_group = discord.SlashCommandGroup(name="giveaway", description="Estate giveaway management. Staff only.")

    @giveaway_group.command(name="start", description="Start a giveaway. Staff only.")
    @is_staff()
    async def giveaway(
        self,
        ctx: discord.ApplicationContext,
        prize: discord.Option(str, "What are you giving away?", required=True),
        duration: discord.Option(str, "Duration: 10m, 1h, 6h, 24h", required=True),
        winners: discord.Option(int, "Number of winners", required=False, default=1),
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)

        unit = duration[-1].lower()
        try:
            amount = int(duration[:-1])
        except ValueError:
            await ctx.respond("❌ Invalid duration. Use: `10m`, `1h`, `6h`, `24h`", ephemeral=True)
            return

        if unit == "m":
            delta = timedelta(minutes=amount)
        elif unit == "h":
            delta = timedelta(hours=amount)
        elif unit == "d":
            delta = timedelta(days=amount)
        else:
            await ctx.respond("❌ Use `m`, `h`, or `d`.", ephemeral=True)
            return

        target   = channel or ctx.channel
        ends_at  = datetime.now(timezone.utc) + delta
        ends_ts  = int(ends_at.timestamp())

        embed = discord.Embed(
            title="🎁  GIVEAWAY",
            description=(
                f"**Prize:** {prize}\n\n"
                f"React with 🎉 to enter!\n\n"
                f"**Winners:** {winners}\n"
                f"**Ends:** <t:{ends_ts}:R> (<t:{ends_ts}:t>)\n\n"
                f"*Hosted by {ctx.author.display_name}*"
            ),
            colour=0xC9A84C,
            timestamp=ends_at,
        )
        embed.set_footer(text=f"Ends at")

        msg = await target.send(embed=embed)
        await msg.add_reaction("🎉")

        self._active[msg.id] = {
            "prize": prize,
            "winners": winners,
            "channel_id": target.id,
            "host_id": ctx.author.id,
        }

        await ctx.respond(f"✅ Giveaway started in {target.mention}!", ephemeral=True)

        # Schedule end
        self.bot.loop.create_task(
            self._end_giveaway(msg, prize, winners, ctx.author, delta)
        )
        log.info(f"✅ [ACTION] Giveaway started: '{prize}' ({duration}) by @{ctx.author} in #{target.name}")

    async def _end_giveaway(
        self,
        msg: discord.Message,
        prize: str,
        winner_count: int,
        host: discord.Member,
        delta: timedelta,
    ) -> None:
        await asyncio.sleep(delta.total_seconds())

        try:
            msg = await msg.channel.fetch_message(msg.id)
        except discord.NotFound:
            return

        # Get entrants
        entrants = []
        for reaction in msg.reactions:
            if str(reaction.emoji) == "🎉":
                async for user in reaction.users():
                    if not user.bot:
                        entrants.append(user)

        if not entrants:
            await msg.channel.send(
                embed=discord.Embed(
                    description=f"🎁 The giveaway for **{prize}** ended with no valid entries.",
                    colour=0xE74C3C,
                )
            )
            return

        winners = random.sample(entrants, min(winner_count, len(entrants)))
        winner_mentions = " ".join(w.mention for w in winners)

        # Update original embed
        ended_embed = discord.Embed(
            title="🎁  GIVEAWAY ENDED",
            description=(
                f"**Prize:** {prize}\n\n"
                f"**Winner(s):** {winner_mentions}\n\n"
                f"*Hosted by {host.display_name}*"
            ),
            colour=0x555555,
        )
        ended_embed.set_footer(text="Giveaway ended")
        await msg.edit(embed=ended_embed)

        await msg.channel.send(
            content=winner_mentions,
            embed=discord.Embed(
                title="🎉  Congratulations!",
                description=f"{winner_mentions} won **{prize}**!\n\nContact {host.mention} to claim your prize.",
                colour=0xC9A84C,
            )
        )
        log.info(f"🏆 [ACTION] Giveaway ended: '{prize}' — Winner(s): {[str(w) for w in winners]}")

    @giveaway_group.command(name="reroll", description="Reroll a giveaway winner. Staff only.")
    @is_staff()
    async def reroll(
        self,
        ctx: discord.ApplicationContext,
        message_id: discord.Option(str, "Message ID of the giveaway", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        try:
            msg = await ctx.channel.fetch_message(int(message_id))
        except (discord.NotFound, ValueError):
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /giveaway reroll by @{ctx.author} — Message ID {message_id} not found")
            await ctx.respond("❌ Could not find that message.", ephemeral=True)
            return

        entrants = []
        for reaction in msg.reactions:
            if str(reaction.emoji) == "🎉":
                async for user in reaction.users():
                    if not user.bot:
                        entrants.append(user)

        if not entrants:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /giveaway reroll by @{ctx.author} — No valid entrants found")
            await ctx.respond("❌ No valid entrants found.", ephemeral=True)
            return

        winner = random.choice(entrants)
        await ctx.channel.send(
            embed=discord.Embed(
                description=f"🎉 New winner: {winner.mention}! Congratulations!",
                colour=0xC9A84C,
            )
        )
        await ctx.respond("✅ Rerolled.", ephemeral=True)
        log.info(f"🎲 [ACTION] Giveaway rerolled by @{ctx.author} — New winner: {winner}")


def setup(bot: discord.Bot):
    bot.add_cog(GiveawayCog(bot))