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
import config
from utils.checks import is_staff

log = logging.getLogger("architect.giveaway")


class GiveawayCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._active: dict[int, dict] = {}  # message_id: data

    giveaway_group = discord.SlashCommandGroup(name="giveaway", description="Estate giveaway management. Staff only.")

    @giveaway_group.command(name="start", description="Start a giveaway in #active-giveaways. Staff only.")
    @is_staff()
    async def giveaway(
        self,
        ctx: discord.ApplicationContext,
        prize: discord.Option(str, "What are you giving away?", required=True),
        duration: discord.Option(str, "Duration: 10m, 1h, 6h, 24h", required=True),
        winners: discord.Option(int, "Number of winners", required=False, default=1),
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: #active-giveaways)", required=False, default=None),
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

        # Target resolution: explicitly selected channel -> #active-giveaways -> ctx.channel
        target = channel
        if not target and config.Channels.ACTIVE_GIVEAWAYS:
            target = ctx.guild.get_channel(config.Channels.ACTIVE_GIVEAWAYS)
        if not target:
            target = discord.utils.get(ctx.guild.text_channels, name="active-giveaways") or discord.utils.get(ctx.guild.text_channels, name="🎁・active-giveaways")
        if not target:
            target = ctx.channel

        ends_at  = datetime.now(timezone.utc) + delta
        ends_ts  = int(ends_at.timestamp())

        rules_ch = ctx.guild.get_channel(config.Channels.GIVEAWAY_INFO)
        rules_mention = rules_ch.mention if rules_ch else "#giveaway-info"

        embed = discord.Embed(
            title="🎁  THE RICHMEN'S ESTATE — IMPERIAL GIVEAWAY  🎁",
            description=(
                f"### 🏆 Prize: **{prize}**\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "React with 🎉 below to enter this official Estate giveaway!\n\n"
                f"• **Winners:** `{winners}`\n"
                f"• **Time Remaining:** <t:{ends_ts}:R> (<t:{ends_ts}:f>)\n"
                f"• **Executive Host:** {ctx.author.mention}\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n\n"
                f"📜 *Please review the official giveaway bylaws in {rules_mention}. Fair play enforced.*"
            ),
            colour=0xC9A84C,
            timestamp=ends_at,
        )
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        embed.set_footer(text="The Richmen's Estate · The Prize Room", icon_url=ctx.guild.icon.url if ctx.guild.icon else None)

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
        ended_embed.set_footer(text="The Richmen's Estate · The Prize Room", icon_url=host.guild.icon.url if host.guild.icon else None)
        await msg.edit(embed=ended_embed)

        # Support ticket mention for prize claiming
        support_ch = host.guild.get_channel(config.Channels.SUPPORT)
        ticket_mention = support_ch.mention if support_ch else "#open-a-request"

        await msg.channel.send(
            content=f"🎉 Congratulations {winner_mentions}! You won **{prize}**!",
            embed=discord.Embed(
                title="🏆  GIVEAWAY VICTORIOUS CELEBRATION  🏆",
                description=(
                    f"A grand salute to our victor(s): {winner_mentions}!\n\n"
                    f"• **Prize:** `{prize}`\n"
                    f"• **Claim Window:** 48 Hours\n"
                    f"• **Instructions:** Open an official request ticket in {ticket_mention} to collect your prize from {host.mention}."
                ),
                colour=0xC9A84C,
            )
        )

        # ── Post permanent victory ledger to #past-winners ─────
        past_winners_ch = None
        if config.Channels.PAST_WINNERS:
            past_winners_ch = host.guild.get_channel(config.Channels.PAST_WINNERS)
        if not past_winners_ch:
            past_winners_ch = discord.utils.get(host.guild.text_channels, name="past-winners") or discord.utils.get(host.guild.text_channels, name="🏆・past-winners")

        if past_winners_ch:
            now_ts = int(datetime.now(timezone.utc).timestamp())
            past_embed = discord.Embed(
                title="🏆  Hall of Fortune — Victory Ledger  🏆",
                description=(
                    f"### 🎁 Prize: **{prize}**\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"• **Victor(s):** {winner_mentions}\n"
                    f"• **Executive Host:** {host.mention}\n"
                    f"• **Concluded:** <t:{now_ts}:F> (<t:{now_ts}:R>)\n"
                    f"• **Giveaway Bulletin:** [Jump to Announcement]({msg.jump_url})\n\n"
                    f"🎟️ **Prize Redemption:**\n"
                    f"Victors have **48 hours** to claim their prize by opening a ticket in {ticket_mention}.\n"
                    "━━━━━━━━━━━━━━━━━━━━━━"
                ),
                colour=0xC9A84C,
                timestamp=datetime.now(timezone.utc),
            )
            if host.guild.icon:
                past_embed.set_thumbnail(url=host.guild.icon.url)
            past_embed.set_footer(text="The Richmen's Estate · Imperial Prize Room", icon_url=host.guild.icon.url if host.guild.icon else None)
            try:
                await past_winners_ch.send(content=f"🏆 **New Winner Recorded:** {winner_mentions}", embed=past_embed)
                log.info(f"📋 Posted giveaway victory ledger for '{prize}' to #{past_winners_ch.name}")
            except Exception as e:
                log.error(f"Failed to post giveaway victory ledger to #past-winners: {e}")

        log.info(f"🏆 [ACTION] Giveaway ended: '{prize}' — Winner(s): {[str(w) for w in winners]}")

    @giveaway_group.command(name="reroll", description="Reroll a giveaway winner. Staff only.")
    @is_staff()
    async def reroll(
        self,
        ctx: discord.ApplicationContext,
        message_id: discord.Option(str, "Message ID of the giveaway", required=True),
        channel: discord.Option(discord.TextChannel, "Channel the giveaway is in (default: #active-giveaways)", required=False, default=None),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target_ch = channel
        if not target_ch and config.Channels.ACTIVE_GIVEAWAYS:
            target_ch = ctx.guild.get_channel(config.Channels.ACTIVE_GIVEAWAYS)
        if not target_ch:
            target_ch = discord.utils.get(ctx.guild.text_channels, name="active-giveaways") or discord.utils.get(ctx.guild.text_channels, name="🎁・active-giveaways")
        if not target_ch:
            target_ch = ctx.channel

        msg = None
        try:
            msg = await target_ch.fetch_message(int(message_id))
        except (discord.NotFound, discord.HTTPException, ValueError):
            if target_ch.id != ctx.channel.id:
                try:
                    msg = await ctx.channel.fetch_message(int(message_id))
                    target_ch = ctx.channel
                except Exception:
                    msg = None

        if not msg:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /giveaway reroll by @{ctx.author} — Message ID {message_id} not found in #{target_ch.name}")
            await ctx.respond(f"❌ Could not find message `{message_id}` in {target_ch.mention}.", ephemeral=True)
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
            await ctx.respond("❌ No valid entrants found on that giveaway.", ephemeral=True)
            return

        winner = random.choice(entrants)
        support_ch = ctx.guild.get_channel(config.Channels.SUPPORT)
        ticket_mention = support_ch.mention if support_ch else "#open-a-request"

        reroll_embed = discord.Embed(
            title="🎲  GIVEAWAY REROLLED — NEW WINNER!  🎉",
            description=(
                f"Congratulations {winner.mention}! You have been selected as the new winner!\n\n"
                f"• **Rerolled By:** {ctx.author.mention}\n"
                f"• **Giveaway Bulletin:** [Jump to Giveaway]({msg.jump_url})\n\n"
                f"🎟️ Please open an official claim ticket in {ticket_mention} to collect your prize."
            ),
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        reroll_embed.set_footer(text="The Richmen's Estate · The Prize Room")

        await target_ch.send(content=f"🎉 **New Winner Rerolled:** {winner.mention}!", embed=reroll_embed)

        # Also update #past-winners
        past_winners_ch = ctx.guild.get_channel(config.Channels.PAST_WINNERS) if config.Channels.PAST_WINNERS else None
        if past_winners_ch:
            try:
                await past_winners_ch.send(
                    embed=discord.Embed(
                        title="🔄  Hall of Fortune — Giveaway Winner Rerolled",
                        description=f"A winner was rerolled for giveaway [Message {message_id}]({msg.jump_url}).\n\n**New Victor:** {winner.mention}\n**Official Reroll By:** {ctx.author.mention}",
                        colour=0xF39C12,
                        timestamp=datetime.now(timezone.utc),
                    )
                )
            except Exception as e:
                log.error(f"Failed to post reroll note to #past-winners: {e}")

        await ctx.respond(f"✅ Rerolled! New winner {winner.mention} announced in {target_ch.mention}.", ephemeral=True)
        log.info(f"🎲 [ACTION] Giveaway rerolled by @{ctx.author} in #{target_ch.name} — New winner: {winner}")


def setup(bot: discord.Bot):
    bot.add_cog(GiveawayCog(bot))