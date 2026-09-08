# ============================================================
#  THE ARCHITECT BOT — cogs/stats.py
#  /stats — personal stats card for each member
#  Shows messages, XP, level, rank, streak, voice time
# ============================================================

import asyncio
import logging
from datetime import datetime, timezone, date, timedelta
import discord
import config
from discord.ext import commands, tasks
from sqlalchemy import select, func
from database.db import get_session
from database.models import MemberXP, Warning, BotLeaderLock, HostTelemetry
from utils.checks import is_moderator

from cogs.leveling import xp_progress, role_for_level as leveling_role_for_level
import database.failover as failover
from radio.manager import get_radio_bot_by_channel
from cogs.music import get_franklin_records_player

log = logging.getLogger("architect")


def role_for_level(level: int) -> str:
    """Return the string role title for a given level using leveling roles."""
    return leveling_role_for_level(level)[1]


async def build_status_embed(bot: discord.Bot, session) -> discord.Embed:
    """Build the luxury real-time telemetry dashboard embed for #bot-status and /status."""
    host_emoji, host_name = failover.get_instance_display()
    instance_name, priority = failover.get_instance_info()

    # Clean host display without repeating emoji
    host_display = host_name
    if not any(host_display.startswith(e) for e in ["🖥️", "🟣", "☁️"]):
        host_display = f"{host_emoji} {host_display}"

    # Query database failover lock
    lock_res = await session.execute(select(BotLeaderLock).where(BotLeaderLock.id == 1))
    lock = lock_res.scalar_one_or_none()

    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    current_month_name = now_utc.strftime("%B %Y")

    if lock:
        lock_pulse = f"<t:{int(lock.last_heartbeat.timestamp())}:R>"
        lock_leader = f"`{lock.leader_name}` (Priority #{lock.priority})"
    else:
        lock_pulse = "*Offline / Initializing*"
        lock_leader = f"`{instance_name}` (Priority #{priority})"

    # Query all host telemetries
    h_res = await session.execute(select(HostTelemetry))
    all_hosts = {h.instance_name: h for h in h_res.scalars().all()}

    # Current host telemetry
    active_host_rec = all_hosts.get(instance_name)
    current_secs = active_host_rec.seconds_this_month if active_host_rec else 0
    current_hrs = current_secs // 3600
    current_mins = (current_secs % 3600) // 60

    embed = discord.Embed(
        title="🏛️  THE RICHMEN'S ESTATE — CLUSTER & SYSTEMS TELEMETRY",
        description=(
            f"> 👑 **Active Leader:** {lock_leader} · **Pulse:** {lock_pulse}\n"
            f"> 📡 *Real-time autonomous failover telemetry dashboard. Auto-refreshes every 30s.*"
        ),
        colour=config.Colours.GOLD if hasattr(config, "Colours") else 0xC9A84C,
        timestamp=datetime.utcnow(),
    )
    if bot.user and bot.user.display_avatar:
        embed.set_thumbnail(url=bot.user.display_avatar.url)

    # 1. Active Cluster Node (Current Instance)
    ping = round(bot.latency * 1000) if bot.latency is not None and not (bot.latency != bot.latency) else 0
    boot_ts = getattr(bot, "boot_timestamp", None)
    boot_str = f"<t:{boot_ts}:R>" if boot_ts else "Active"
    boot_full = f"<t:{boot_ts}:f>" if boot_ts else "Just now"

    embed.add_field(
        name="👑  Active Cluster Node (Current Instance)",
        value=(
            f"🟢 **Operational & Dominant Leader**\n"
            f"• **Host:** **{host_display}** (`{instance_name}`)\n"
            f"• **Priority Level:** `Rank #{priority}`\n"
            f"• **Gateway Latency:** `{ping}ms` · **Active Cogs:** `{len(bot.cogs)}` loaded\n"
            f"• **Process Uptime:** {boot_str} *(Started {boot_full})*"
        ),
        inline=False,
    )

    # 2. Monthly Quota & Hours Used (For Active Host)
    is_render = instance_name.startswith("render-")
    limit_hours = failover.RENDER_MONTHLY_LIMIT_HOURS if is_render else None

    def make_progress_bar(pct: float, length: int = 16) -> str:
        filled = int((pct / 100.0) * length)
        filled = max(0, min(length, filled))
        return "█" * filled + "░" * (length - filled)

    if limit_hours:
        pct = min(100.0, (current_secs / (limit_hours * 3600)) * 100)
        rem_secs = max(0, (limit_hours * 3600) - current_secs)
        rem_hrs = rem_secs // 3600
        rem_mins = (rem_secs % 3600) // 60
        bar = make_progress_bar(pct, 16)
        quota_val = (
            f"**{current_hrs}h {current_mins:02d}m** / `{limit_hours}h` ({pct:.1f}%)\n"
            f"`[{bar}]`\n"
            f"⏳ **Remaining Quota:** `{rem_hrs}h {rem_mins:02d}m` available this month"
        )
    else:
        bar = "█" * 16
        quota_val = (
            f"**{current_hrs}h {current_mins:02d}m** / `Unlimited` (100% Local Hardware)\n"
            f"`[{bar}]`\n"
            f"♾️ **No Cloud Quota Restrictions** *(Dedicated Local Host)*"
        )

    embed.add_field(
        name=f"⏱️  Active Host Quota Usage — {current_month_name}",
        value=quota_val,
        inline=False,
    )

    # 3. Failover Succession & Switch Projection
    next_node, next_display, next_priority, trigger_condition = failover.get_next_failover_node(instance_name)

    # Calculate month-end reset
    year = now_utc.year + (now_utc.month // 12)
    month = (now_utc.month % 12) + 1
    next_month_dt = datetime(year, month, 1, 0, 0, 0)
    month_reset_ts = int(next_month_dt.timestamp())

    failover_lines = [
        f"• **Next in Line:** {next_display} (`{next_node}` · Priority #{next_priority})",
        f"• **Switchover Trigger:** {trigger_condition}",
    ]

    if is_render:
        rem_secs = max(0, (failover.RENDER_MONTHLY_LIMIT_HOURS * 3600) - current_secs)
        switch_dt = now_utc + timedelta(seconds=rem_secs)
        switch_ts = int(switch_dt.timestamp())
        failover_lines.append(f"• 📅 **Projected Switchover (24/7 Run):** <t:{switch_ts}:F> (<t:{switch_ts}:R>)")

        safety_rem_secs = max(0, (failover.RENDER_SAFETY_FAILOVER_HOURS * 3600) - current_secs)
        safety_dt = now_utc + timedelta(seconds=safety_rem_secs)
        safety_ts = int(safety_dt.timestamp())
        failover_lines.append(f"• 🚨 **Safety Preemption (745h Cutoff):** <t:{safety_ts}:F> (<t:{safety_ts}:R>)")
    else:
        failover_lines.append(
            f"• ⚡ **Switchover Readiness:** `Standby armed` · Switches instantly if local connection drops (>35s)"
        )

    failover_lines.append(f"• 🔄 **Render Monthly Reset:** <t:{month_reset_ts}:D> (<t:{month_reset_ts}:R>)")

    embed.add_field(
        name="⚡  Next Failover Node & Transition Projection",
        value="\n".join(failover_lines),
        inline=False,
    )

    # 4. Multi-Host Cluster Ledger
    known_nodes = [
        ("local", "🖥️ Local PC", None, 1),
        ("render-main", "🟣 Render Main", 750, 2),
        ("render-secondary", "🟣 Render Secondary", 750, 3),
        ("render-baddy", "🟣 Render Baddy", 750, 4),
        ("render-micheal", "🟣 Render Micheal", 750, 5),
    ]
    cluster_lines = []
    for key, label, limit_hrs, p_rank in known_nodes:
        rec = all_hosts.get(key)
        if rec:
            time_since = (now_utc - rec.last_heartbeat).total_seconds()
            if time_since <= 45 and rec.status == "ACTIVE":
                badge = "🟢 `ACTIVE`"
            elif time_since <= 45:
                badge = "🟡 `STANDBY`"
            else:
                badge = "⚪ `OFFLINE`"

            s = rec.seconds_this_month
            h = s // 3600
            m = (s % 3600) // 60
            t_str = f"{h}h {m:02d}m"
            if limit_hrs:
                p = min(100.0, (s / (limit_hrs * 3600)) * 100)
                cluster_lines.append(f"• {badge} **{label}** (P{p_rank}) ➔ `{t_str} / {limit_hrs}h` ({p:.1f}%)")
            else:
                cluster_lines.append(f"• {badge} **{label}** (P{p_rank}) ➔ `{t_str}` *(Unlimited)*")
        else:
            if limit_hrs:
                cluster_lines.append(f"• ⚪ `OFFLINE` **{label}** (P{p_rank}) ➔ `0h 00m / {limit_hrs}h`")
            else:
                cluster_lines.append(f"• ⚪ `OFFLINE` **{label}** (P{p_rank}) ➔ `0h 00m` *(Unlimited)*")

    embed.add_field(
        name=f"☁️  Cluster Fleet Ledger ({current_month_name})",
        value="\n".join(cluster_lines),
        inline=False,
    )

    # 5. Audio Subsystems (GTA V Radio & Franklin Records)
    radio_online = 0
    total_radio = len(config.RadioStations.ALL_STATIONS)
    for station in config.RadioStations.ALL_STATIONS:
        r_bot = get_radio_bot_by_channel(station["channel_id"])
        if r_bot and r_bot.is_ready() and r_bot.voice_client and r_bot.voice_client.is_connected():
            radio_online += 1

    fr_player = get_franklin_records_player(bot)
    if fr_player and fr_player.is_connected() and fr_player.current_channel:
        fr_str = f"🟢 Connected in {fr_player.current_channel.mention}"
    elif fr_player:
        fr_str = "🟢 Standby (Available for summoning)"
    else:
        fr_str = "⚪ Offline"

    embed.add_field(
        name="📻  Audio Infrastructure & Fleet Bots",
        value=(
            f"• 📻 **GTA V Radio Stations:** `{radio_online}/{total_radio}` Active Broadcasting 24/7\n"
            f"• 🎙️ **Franklin Records:** {fr_str}"
        ),
        inline=False,
    )

    embed.set_footer(
        text="The Richmen's Estate · Telemetry Dashboard · Real-Time Monitor",
        icon_url=bot.user.display_avatar.url if (bot.user and bot.user.display_avatar) else None
    )
    return embed


class StatsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._status_message_id: int | None = None
        self._updater_lock = asyncio.Lock()
        self.live_status_updater.start()

    def cog_unload(self):
        self.live_status_updater.cancel()

    @discord.slash_command(name="stats", description="View your personal stats card.")
    async def stats(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to check (default: yourself)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=False)

        target = member or ctx.author

        async with await get_session() as session:
            # XP record
            xp_result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == target.id,
                )
            )
            xp_record = xp_result.scalar_one_or_none()

            # Server rank
            if xp_record:
                rank_result = await session.execute(
                    select(func.count()).where(
                        MemberXP.guild_id == ctx.guild.id,
                        MemberXP.total_xp > xp_record.total_xp,
                    )
                )
                server_rank = rank_result.scalar() + 1
            else:
                server_rank = None

            # Warning count
            warn_result = await session.execute(
                select(func.count()).where(
                    Warning.guild_id == ctx.guild.id,
                    Warning.user_id == target.id,
                )
            )
            warn_count = warn_result.scalar()

        # Calculate stats
        if xp_record:
            level, xp_current, xp_needed = xp_progress(xp_record.total_xp)
            total_xp     = xp_record.total_xp
            messages     = xp_record.messages_sent
            rank_title   = role_for_level(level)
            joined_at    = xp_record.joined_at
        else:
            level        = 0
            xp_current   = 0
            xp_needed    = 100
            total_xp     = 0
            messages     = 0
            rank_title   = "Castaway"
            joined_at    = target.joined_at

        # Progress bar
        if xp_needed > 0:
            filled = int(xp_current / xp_needed * 20)
        else:
            filled = 20
        bar = "█" * filled + "░" * (20 - filled)

        # Account age
        account_age = (discord.utils.utcnow() - target.created_at).days

        # Build embed
        embed = discord.Embed(
            title=f"📊  {target.display_name}'s Stats",
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )

        if target.display_avatar:
            embed.set_thumbnail(url=target.display_avatar.url)

        # Rank section
        embed.add_field(
            name="⚔️  Rank",
            value=(
                f"**Title:** {rank_title}\n"
                f"**Level:** {level} / 40\n"
                f"**Server Rank:** #{server_rank if server_rank else 'Unranked'}"
            ),
            inline=True,
        )

        # XP section
        embed.add_field(
            name="✨  Experience",
            value=(
                f"**Total XP:** {total_xp:,}\n"
                f"**Progress:** {xp_current:,} / {xp_needed:,}\n"
                f"`{bar}`"
            ),
            inline=True,
        )

        embed.add_field(name="\u200b", value="\u200b", inline=False)

        # Activity section
        embed.add_field(
            name="💬  Activity",
            value=(
                f"**Messages Sent:** {messages:,}\n"
                f"**Warnings:** {warn_count} / 5\n"
                f"**Account Age:** {account_age} days"
            ),
            inline=True,
        )

        # Server section
        roles_count = len([r for r in target.roles if r.name != "@everyone"])
        embed.add_field(
            name="🏛️  Server",
            value=(
                f"**Joined:** <t:{int(target.joined_at.timestamp())}:R>\n"
                f"**Roles:** {roles_count}\n"
                f"**Status:** {str(target.status).capitalize()}"
            ),
            inline=True,
        )

        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /analytics ────────────────────────────────────────────

    @discord.slash_command(name="analytics", description="View live Estate population analytics (humans vs bots breakdown)")
    async def analytics(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)
        guild = ctx.guild

        bots = sum(1 for m in guild.members if m.bot)
        humans = guild.member_count - bots
        online_humans = sum(1 for m in guild.members if not m.bot and m.status != discord.Status.offline)
        online_bots = sum(1 for m in guild.members if m.bot and m.status != discord.Status.offline)

        embed = discord.Embed(
            title="📊  Estate Population & Demographics",
            description="Official census and resident analytics of **The Richmen's Estate**.",
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)

        embed.add_field(
            name="👥  Total Population",
            value=f"**{guild.member_count:,}** residents",
            inline=True,
        )
        embed.add_field(
            name="👤  Human Members",
            value=f"**{humans:,}** members\n*({online_humans:,} currently online)*",
            inline=True,
        )
        embed.add_field(
            name="🤖  Bot Residents",
            value=f"**{bots:,}** bots\n*({online_bots:,} active)*",
            inline=True,
        )

        embed.add_field(name="\u200b", value="\u200b", inline=False)

        embed.add_field(
            name="🚀  Server Boosts",
            value=f"**Level {guild.premium_tier}**\n{guild.premium_subscription_count} total boosts",
            inline=True,
        )
        embed.add_field(
            name="💬  Channels",
            value=f"**{len(guild.text_channels)}** text · **{len(guild.voice_channels)}** voice",
            inline=True,
        )
        embed.add_field(
            name="🏷️  Roles",
            value=f"**{len(guild.roles) - 1}** server roles",
            inline=True,
        )

        embed.set_footer(text="The Richmen's Estate · Estate Analytics")
        await ctx.respond(embed=embed)

    @discord.slash_command(
        name="status",
        description="Live health and hosting status for Franklin and all estate music bots. Moderator only.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    @is_moderator()
    async def status(self, ctx: discord.ApplicationContext) -> None:
        # Strict channel check: Only executable inside #bot-status channel
        bot_status_ch_id = getattr(config.Channels, "BOT_STATUS", None)
        is_bot_status = False
        if bot_status_ch_id and ctx.channel.id == bot_status_ch_id:
            is_bot_status = True
        elif hasattr(ctx.channel, "name") and "bot-status" in (ctx.channel.name or "").lower():
            is_bot_status = True

        if not is_bot_status:
            status_ch = ctx.guild.get_channel(bot_status_ch_id) if (bot_status_ch_id and ctx.guild) else None
            ch_mention = status_ch.mention if status_ch else "#bot-status"
            await ctx.respond(
                f"❌ `/status` is strictly restricted to the {ch_mention} channel.",
                ephemeral=True
            )
            return

        await ctx.defer(ephemeral=False)
        async with await get_session() as session:
            embed = await build_status_embed(self.bot, session)
        await ctx.respond(embed=embed)

    async def update_status_dashboard(self, is_boot: bool = False) -> bool:
        """
        Maintains a persistent, real-time telemetry dashboard embed in #bot-status.
        Updates every 30 seconds with current host, uptime, hours used, failover projections,
        and audio fleet health.
        """
        await self.bot.wait_until_ready()

        guild = self.bot.get_guild(config.GUILD_ID)
        if not guild:
            return False

        bot_status_ch = None
        bot_status_ch_id = getattr(config.Channels, "BOT_STATUS", None)
        if bot_status_ch_id:
            bot_status_ch = guild.get_channel(bot_status_ch_id)
        if not bot_status_ch:
            bot_status_ch = discord.utils.get(guild.text_channels, name="bot-status")
        if not bot_status_ch:
            bot_status_ch = discord.utils.get(guild.text_channels, name="🤖・bot-status")
        if not bot_status_ch:
            return False

        async with self._updater_lock:
            try:
                async with await get_session() as session:
                    embed = await build_status_embed(self.bot, session)

                target_msg: discord.Message | None = None

                # 1. Check known message ID
                if self._status_message_id:
                    try:
                        target_msg = await bot_status_ch.fetch_message(self._status_message_id)
                    except (discord.NotFound, discord.HTTPException):
                        target_msg = None
                        self._status_message_id = None

                # 2. Check pinned messages in #bot-status
                if not target_msg:
                    try:
                        pins = await bot_status_ch.pins()
                        for pin in pins:
                            if pin.author.id == self.bot.user.id and pin.embeds:
                                if any("TELEMETRY" in (e.title or "").upper() or "SYSTEMS" in (e.title or "").upper() for e in pin.embeds):
                                    target_msg = pin
                                    self._status_message_id = pin.id
                                    break
                    except Exception:
                        pass

                # 3. Check recent channel history (up to 25 messages)
                if not target_msg:
                    try:
                        async for msg in bot_status_ch.history(limit=25):
                            if msg.author.id == self.bot.user.id and msg.embeds:
                                if any("TELEMETRY" in (e.title or "").upper() or "SYSTEMS" in (e.title or "").upper() for e in msg.embeds):
                                    target_msg = msg
                                    self._status_message_id = msg.id
                                    break
                    except Exception:
                        pass

                # 4. If none found, post new dashboard message and pin it
                if not target_msg:
                    target_msg = await bot_status_ch.send(embed=embed)
                    self._status_message_id = target_msg.id
                    try:
                        await target_msg.pin(reason="Persistent Estate Telemetry Dashboard")
                    except Exception:
                        pass
                    if is_boot:
                        log.info(f"  📊  Records Room   : Live telemetry dashboard synchronized in #{bot_status_ch.name}")
                    else:
                        log.debug(f"Created persistent dashboard message in #{bot_status_ch.name} (ID: {target_msg.id})")
                else:
                    await target_msg.edit(embed=embed)
                    if is_boot:
                        log.info(f"  📊  Records Room   : Live telemetry dashboard synchronized in #{bot_status_ch.name}")

                # 5. Clean up any accidental system pin notification messages
                try:
                    async for m in bot_status_ch.history(limit=5):
                        if m.type == discord.MessageType.pins_add and m.author.id == self.bot.user.id:
                            await m.delete()
                except Exception:
                    pass

                return True

            except Exception as e:
                log.debug(f"Live status dashboard update note: {e}")
                return False

    @tasks.loop(seconds=30)
    async def live_status_updater(self) -> None:
        await self.update_status_dashboard(is_boot=False)

    @live_status_updater.before_loop
    async def before_live_status_updater(self):
        await self.bot.wait_until_ready()
        # Allow the primary boot sequence in main.py to perform the initial sync cleanly
        await asyncio.sleep(6)


def setup(bot: discord.Bot):
    bot.add_cog(StatsCog(bot))