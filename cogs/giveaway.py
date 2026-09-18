# ============================================================
#  THE ARCHITECT BOT — cogs/giveaway.py
#  /giveaway — staff starts timed giveaway, bot picks winner
# ============================================================

import logging
import asyncio
import random
import re
from datetime import datetime, timedelta, timezone
import discord
from discord.ext import commands
import config
from utils.checks import is_staff

log = logging.getLogger("architect.giveaway")


def get_active_giveaways_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find the #active-giveaways channel via configured ID or fuzzy name matching."""
    if config.Channels.ACTIVE_GIVEAWAYS:
        ch = guild.get_channel(config.Channels.ACTIVE_GIVEAWAYS)
        if ch and isinstance(ch, discord.TextChannel):
            return ch
    for ch in guild.text_channels:
        clean = ch.name.lower().replace(" ", "-")
        if "active-giveaway" in clean or "active_giveaway" in clean or "giveaways" in clean:
            return ch
    return None


def get_past_winners_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find the #past-winners channel via configured ID or fuzzy name matching."""
    if config.Channels.PAST_WINNERS:
        ch = guild.get_channel(config.Channels.PAST_WINNERS)
        if ch and isinstance(ch, discord.TextChannel):
            return ch
    for ch in guild.text_channels:
        clean = ch.name.lower().replace(" ", "-")
        if "past-winner" in clean or "past_winner" in clean or "pastwinner" in clean or "winners" in clean:
            return ch
    return None


def get_giveaway_rules_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find the #giveaway-rules / #terms-of-entry channel via configured ID or fuzzy name matching."""
    rules_id = getattr(config.Channels, "GIVEAWAY_RULES", None)
    if rules_id:
        ch = guild.get_channel(rules_id)
        if ch and isinstance(ch, discord.TextChannel):
            return ch
    for ch in guild.text_channels:
        clean = ch.name.lower().replace(" ", "-").replace("_", "-")
        if (
            "terms-of-entry" in clean
            or "term-of-entry" in clean
            or "terms-of-enter" in clean
            or "term-of-enter" in clean
            or ("term" in clean and ("enter" in clean or "entry" in clean))
            or "giveaway-rule" in clean
            or "giveaway_rule" in clean
            or "prize-room-rule" in clean
            or "giveaway-codex" in clean
        ):
            return ch
    return None


async def post_victory_ledger(
    guild: discord.Guild,
    prize: str,
    winners: list[discord.Member | discord.User],
    host: discord.Member | discord.User | None,
    giveaway_msg: discord.Message | None = None,
    reroll: bool = False,
) -> bool:
    """Post an official victory ledger to #past-winners with full luxury formatting."""
    past_winners_ch = get_past_winners_channel(guild)
    if not past_winners_ch:
        log.warning(f"  ⚠️  Giveaways       : Could not find #past-winners channel in guild '{guild.name}' to record victory")
        return False

    winner_mentions = " ".join(w.mention for w in winners)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    support_ch = guild.get_channel(config.Channels.SUPPORT)
    ticket_mention = support_ch.mention if support_ch else "#open-a-request"
    host_mention = host.mention if host else "@Staff"
    jump_str = f"[Jump to Announcement]({giveaway_msg.jump_url})" if giveaway_msg else "Archived Distribution"

    title = "🔄  Hall of Fortune — Giveaway Winner Rerolled  🔄" if reroll else "🏆  Hall of Fortune — Victory Ledger  🏆"
    colour = 0xF39C12 if reroll else 0xC9A84C

    embed = discord.Embed(
        title=title,
        description=(
            f"### 🎁 Prize: **{prize}**\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• **Victor(s):** {winner_mentions}\n"
            f"• **Executive Host:** {host_mention}\n"
            f"• **Concluded:** <t:{now_ts}:F> (<t:{now_ts}:R>)\n"
            f"• **Giveaway Bulletin:** {jump_str}\n\n"
            f"🎟️ **Prize Redemption:**\n"
            f"Victors have **48 hours** to claim their prize by opening a ticket in {ticket_mention}.\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=colour,
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Imperial Prize Room", icon_url=guild.icon.url if guild.icon else None)

    try:
        header = f"🔄 **New Winner Rerolled:** {winner_mentions}" if reroll else f"🏆 **New Winner Recorded:** {winner_mentions}"
        await past_winners_ch.send(content=header, embed=embed)
        log.info(f"  🎉  Giveaways       : Successfully posted victory ledger for '{prize}' to #{past_winners_ch.name}")
        return True
    except Exception as e:
        log.error(f"  ❌  Giveaways       : Failed to post victory ledger to #{past_winners_ch.name} — {e}")
        return False


def _extract_prize_from_embed(msg: discord.Message) -> str:
    """Extract the prize string from a giveaway embed."""
    if msg.embeds:
        title = msg.embeds[0].title or ""
        desc = msg.embeds[0].description or ""
        if "**" in desc:
            parts = desc.split("**")
            if len(parts) >= 2:
                return parts[1]
    return "Prize"


class GiveawayCog(commands.Cog):
    """
    Giveaway Command Group:
    - /giveaway start <prize> <duration> [winners] [channel]
    - /giveaway roll [message_id] [winners]
    - /giveaway reroll <message_id>
    - /giveaway list
    """

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._active: dict[int, dict] = {}  # message_id: data

    giveaway_group = discord.SlashCommandGroup("giveaway", "Manage server giveaways. Staff only.")

    @giveaway_group.command(
        name="start",
        description="Launch an official server giveaway in #active-giveaways. Staff only.",
    )
    @is_staff()
    async def start(
        self,
        ctx: discord.ApplicationContext,
        prize: discord.Option(str, "Prize description", required=True),
        duration: discord.Option(str, "Duration (e.g. 1h, 12h, 1d, 3d)", required=True),
        winners: discord.Option(int, "Number of winners (default: 1)", required=False, default=1),
        channel: discord.Option(discord.TextChannel, "Target channel (default: #active-giveaways)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = channel or get_active_giveaways_channel(ctx.guild) or ctx.channel
        delta = parse_duration(duration)
        if not delta:
            await ctx.respond("❌ Invalid duration format. Use e.g. `1h`, `12h`, `1d`, `3d`.", ephemeral=True)
            return

        end_ts = int((datetime.now(timezone.utc) + delta).timestamp())

        embed = discord.Embed(
            title="🎁  IMPERIAL GIVEAWAY ANNOUNCEMENT  🎁",
            description=(
                f"### 🏆 Prize: **{prize}**\n\n"
                f"• **Victor(s):** {winners}\n"
                f"• **Executive Host:** {ctx.author.mention}\n"
                f"• **Duration:** Ends <t:{end_ts}:F> (<t:{end_ts}:R>)\n\n"
                "👉 **How to Enter:** Click the 🎉 reaction below to participate!"
            ),
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        embed.set_footer(text="The Richmen's Estate · The Prize Room", icon_url=ctx.guild.icon.url if ctx.guild.icon else None)

        msg = await target.send(embed=embed)
        await msg.add_reaction("🎉")

        self._active[msg.id] = {
            "prize": prize,
            "winners": winners,
            "host": ctx.author,
            "end_time": end_ts,
            "channel_id": target.id,
        }

        await ctx.respond(f"✅ Giveaway started in {target.mention}!", ephemeral=True)

        # Schedule end
        self.bot.loop.create_task(
            self._end_giveaway(msg, prize, winners, ctx.author, delta)
        )
        log.info(f"  🎉  Giveaways       : @{ctx.author.name} started giveaway '{prize}' ({duration}) in #{target.name}")

    async def _end_giveaway(
        self,
        msg: discord.Message,
        prize: str,
        winner_count: int,
        host: discord.Member | discord.User,
        delta: timedelta,
    ) -> None:
        await asyncio.sleep(delta.total_seconds())

        try:
            msg = await msg.channel.fetch_message(msg.id)
        except discord.NotFound:
            self._active.pop(msg.id, None)
            return

        # Check if already ended
        if msg.embeds and "CONCLUDED" in (msg.embeds[0].title or "").upper():
            self._active.pop(msg.id, None)
            return

        # Get entrants
        entrants = []
        for reaction in msg.reactions:
            if str(reaction.emoji) == "🎉":
                async for user in reaction.users():
                    if not user.bot:
                        entrants.append(user)

        if not entrants:
            ended_empty = discord.Embed(
                title="🎁  GIVEAWAY CONCLUDED  🎁",
                description=f"### 🏆 Prize: **{prize}**\n\nThe giveaway concluded with no valid entries.\n\n*Hosted by {host.display_name}*",
                colour=0x555555,
            )
            await msg.edit(embed=ended_empty)
            self._active.pop(msg.id, None)
            return

        winners = random.sample(entrants, min(winner_count, len(entrants)))
        winner_mentions = " ".join(w.mention for w in winners)

        # Update original embed
        ended_embed = discord.Embed(
            title="🎁  GIVEAWAY CONCLUDED  🎁",
            description=(
                f"### 🏆 Prize: **{prize}**\n\n"
                f"• **Victor(s):** {winner_mentions}\n"
                f"• **Executive Host:** {host.mention}\n"
                f"• **Status:** Concluded\n"
            ),
            colour=0x555555,
        )
        ended_embed.set_footer(text="The Richmen's Estate · The Prize Room", icon_url=host.guild.icon.url if getattr(host, "guild", None) and host.guild.icon else None)
        await msg.edit(embed=ended_embed)

        # Support ticket mention for prize claiming
        support_ch = host.guild.get_channel(config.Channels.SUPPORT) if getattr(host, "guild", None) else None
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

        # Post permanent victory ledger to #past-winners
        if getattr(host, "guild", None):
            await post_victory_ledger(host.guild, prize, winners, host, giveaway_msg=msg)

        self._active.pop(msg.id, None)
        log.info(f"  🎉  Giveaways       : Giveaway concluded — '{prize}' won by {[w.name for w in winners]}")

    # ── /giveaway roll ────────────────────────────────────────

    @giveaway_group.command(
        name="roll",
        description="Roll and pick the winner for an active giveaway, then post to #past-winners. Staff only.",
    )
    @is_staff()
    async def roll(
        self,
        ctx: discord.ApplicationContext,
        message_id: discord.Option(str, "Message ID of the giveaway (leave empty for latest active)", required=False, default=None),
        winners: discord.Option(int, "Number of winners to pick (leave empty for default)", required=False, default=None),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target_ch = get_active_giveaways_channel(ctx.guild) or ctx.channel
        msg: discord.Message | None = None

        if message_id:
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
                await ctx.respond(f"❌ Could not find giveaway message `{message_id}` in {target_ch.mention}.", ephemeral=True)
                return
        else:
            # Auto-detect latest open giveaway message in #active-giveaways
            if self._active:
                latest_id = list(self._active.keys())[-1]
                try:
                    msg = await target_ch.fetch_message(latest_id)
                except Exception:
                    msg = None

            if not msg:
                # Scan recent messages in channel for an active giveaway
                async for candidate in target_ch.history(limit=25):
                    if candidate.author.id == self.bot.user.id and candidate.embeds:
                        title = candidate.embeds[0].title or ""
                        if "GIVEAWAY" in title.upper() and "CONCLUDED" not in title.upper() and "ENDED" not in title.upper():
                            msg = candidate
                            break

        if not msg:
            await ctx.respond(f"❌ No active giveaways found to roll in {target_ch.mention}. Please specify `message_id`.", ephemeral=True)
            return

        # Determine prize and winner count
        data = self._active.get(msg.id, {})
        prize = data.get("prize") or _extract_prize_from_embed(msg)
        winner_count = winners or data.get("winners") or 1

        # Collect valid non-bot entrants who reacted with 🎉
        entrants = []
        for reaction in msg.reactions:
            if str(reaction.emoji) == "🎉":
                async for user in reaction.users():
                    if not user.bot:
                        entrants.append(user)

        if not entrants:
            await ctx.respond(f"❌ No valid entrants found on giveaway for **{prize}** (Message ID: `{msg.id}`).", ephemeral=True)
            return

        selected_winners = random.sample(entrants, min(winner_count, len(entrants)))
        winner_mentions = " ".join(w.mention for w in selected_winners)

        # Update original embed in #active-giveaways
        ended_embed = discord.Embed(
            title="🎁  GIVEAWAY CONCLUDED  🎁",
            description=(
                f"### 🏆 Prize: **{prize}**\n\n"
                f"• **Victor(s):** {winner_mentions}\n"
                f"• **Executive Host:** {ctx.author.mention}\n"
                f"• **Status:** Concluded by Roll\n"
            ),
            colour=0x555555,
        )
        if ctx.guild.icon:
            ended_embed.set_footer(text="The Richmen's Estate · The Prize Room", icon_url=ctx.guild.icon.url)
        await msg.edit(embed=ended_embed)

        # Celebration broadcast in #active-giveaways
        support_ch = ctx.guild.get_channel(config.Channels.SUPPORT)
        ticket_mention = support_ch.mention if support_ch else "#open-a-request"

        await target_ch.send(
            content=f"🎉 Congratulations {winner_mentions}! You won **{prize}**!",
            embed=discord.Embed(
                title="🏆  GIVEAWAY VICTORIOUS CELEBRATION  🏆",
                description=(
                    f"A grand salute to our victor(s): {winner_mentions}!\n\n"
                    f"• **Prize:** `{prize}`\n"
                    f"• **Claim Window:** 48 Hours\n"
                    f"• **Instructions:** Open an official request ticket in {ticket_mention} to collect your prize from {ctx.author.mention}."
                ),
                colour=0xC9A84C,
            ),
        )

        # Record into #past-winners
        posted = await post_victory_ledger(ctx.guild, prize, selected_winners, ctx.author, giveaway_msg=msg)
        past_winners_ch = get_past_winners_channel(ctx.guild)
        ledger_note = f"and recorded in {past_winners_ch.mention}" if posted and past_winners_ch else "in active channel"

        self._active.pop(msg.id, None)
        await ctx.respond(f"✅ Successfully rolled **{prize}**! Victor(s): {winner_mentions} announced in {target_ch.mention} {ledger_note}.", ephemeral=True)
        log.info(f"  🎉  Giveaways       : @{ctx.author.name} rolled giveaway '{prize}' — won by {[w.name for w in selected_winners]}")

    # ── /giveaway reroll ──────────────────────────────────────

    @giveaway_group.command(name="reroll", description="Reroll a giveaway winner and update #past-winners. Staff only.")
    @is_staff()
    async def reroll(
        self,
        ctx: discord.ApplicationContext,
        message_id: discord.Option(str, "Message ID of the giveaway", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target_ch = get_active_giveaways_channel(ctx.guild) or ctx.channel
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
            log.warning(f"  ⚠️  Giveaways       : /giveaway reroll by @{ctx.author.name} — Message ID {message_id} not found in #{target_ch.name}")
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
            log.warning(f"  ⚠️  Giveaways       : /giveaway reroll by @{ctx.author.name} — No valid entrants found")
            await ctx.respond("❌ No valid entrants found on that giveaway.", ephemeral=True)
            return

        prize = _extract_prize_from_embed(msg)
        winner = random.choice(entrants)
        support_ch = ctx.guild.get_channel(config.Channels.SUPPORT)
        ticket_mention = support_ch.mention if support_ch else "#open-a-request"

        reroll_embed = discord.Embed(
            title="🎲  GIVEAWAY REROLLED — NEW WINNER!  🎉",
            description=(
                f"Congratulations {winner.mention}! You have been selected as the new winner!\n\n"
                f"• **Prize:** `{prize}`\n"
                f"• **Rerolled By:** {ctx.author.mention}\n"
                f"• **Giveaway Bulletin:** [Jump to Giveaway]({msg.jump_url})\n\n"
                f"🎟️ Please open an official claim ticket in {ticket_mention} to collect your prize."
            ),
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        reroll_embed.set_footer(text="The Richmen's Estate · The Prize Room")

        await target_ch.send(content=f"🎉 **New Winner Rerolled:** {winner.mention}!", embed=reroll_embed)

        # Update #past-winners
        await post_victory_ledger(ctx.guild, prize, [winner], ctx.author, giveaway_msg=msg, reroll=True)

        await ctx.respond(f"✅ Rerolled! New winner {winner.mention} announced in {target_ch.mention} and logged to #past-winners.", ephemeral=True)
        log.info(f"  🎉  Giveaways       : @{ctx.author.name} rerolled giveaway in #{target_ch.name} — new winner @{winner.name}")

    # ── /giveaway list ────────────────────────────────────────

    @giveaway_group.command(
        name="list",
        description="View all currently active giveaways in #active-giveaways.",
    )
    async def list_giveaways(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

        target_ch = get_active_giveaways_channel(ctx.guild)
        active_items = []

        for msg_id, data in self._active.items():
            prize = data.get("prize", "Imperial Prize")
            ends_at = data.get("ends_at")
            ends_str = f"<t:{int(ends_at.timestamp())}:R>" if ends_at else "Active"
            jump_url = f"https://discord.com/channels/{ctx.guild.id}/{data.get('channel_id', target_ch.id if target_ch else 0)}/{msg_id}"
            active_items.append(f"• **{prize}** — Ends {ends_str} ➔ [Enter Giveaway]({jump_url})")

        embed = discord.Embed(
            title="🎁  ACTIVE COMMUNITY GIVEAWAYS  🎁",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        if active_items:
            embed.description = (
                "*The following giveaways are currently open for entry in The Prize Room:*\n\n"
                + "\n".join(active_items)
                + "\n\n━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👉 Visit {target_ch.mention if target_ch else '#active-giveaways'} and react with 🎉 to participate!"
            )
        else:
            rules_ch = get_giveaway_rules_channel(ctx.guild)
            rules_mention = rules_ch.mention if rules_ch else "#terms-of-entry"
            embed.description = (
                "*There are currently no active community giveaways running.*\n\n"
                f"Keep an eye on {target_ch.mention if target_ch else '#active-giveaways'} for new drops, "
                f"and review the official entry bylaws in {rules_mention}!"
            )

        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        embed.set_footer(text="The Richmen's Estate · The Prize Room")
        await ctx.respond(embed=embed)


def setup(bot: discord.Bot):
    bot.add_cog(GiveawayCog(bot))