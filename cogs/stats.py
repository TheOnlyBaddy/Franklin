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
from database.models import MemberXP, Warning, HostTelemetry

from cogs.leveling import xp_progress, role_for_level as leveling_role_for_level
import database.failover as failover
from radio.manager import get_radio_bot_by_channel
from cogs.music import get_franklin_records_player

log = logging.getLogger("architect")


def role_for_level(level: int) -> str:
    """Return the string role title for a given level using leveling roles."""
    return leveling_role_for_level(level)[1]


from dataclasses import dataclass
import platform


@dataclass
class TelemetrySnapshot:
    """Centralized snapshot of all system metrics for the Bot Operations Center."""
    overall_health: str          # "🟢 OPERATIONAL", "🟡 DEGRADED", "🔴 CRITICAL"
    overall_status_text: str     # Short summary of operational status
    
    # Node
    node_name: str               # e.g. "Local Machine" or "Render (Main)"
    node_emoji: str              # e.g. "🖥️" or "🟣"
    node_uptime: str             # e.g. "18h 39m"
    node_runtime: str            # e.g. "Unlimited — Local Hardware" or "84.2% (631h / 750h)"
    
    # Network
    gateway_latency_ms: int      # e.g. 42
    gateway_latency_status: str  # "🟢 Connected" / "🟡 Elevated" / "🔴 Disconnected"
    gateway_icon: str            # "🟢" / "🟡" / "🔴"
    
    # Audio Fleet
    radio_online: int            # e.g. 3
    radio_total: int             # e.g. 3
    radio_status_icon: str       # "🟢" / "🟡" / "🔴"
    franklin_records_status: str # e.g. "🟢 Playing (Voice Channel)" / "🟡 Standby"
    
    # Failover
    next_failover_node: str      # e.g. "None" or "Render (Secondary)"
    standby_status: str          # "🟢 Armed & Ready" / "🟡 Degraded" / "⚠️ None Active"
    cloud_nodes_status: str      # "🟢 Online" / "🔴 Offline"
    
    # Metadata
    updated_at: datetime
    boot_timestamp: int | None
    all_hosts: dict


async def fetch_telemetry_snapshot(bot: discord.Bot, session) -> TelemetrySnapshot:
    """Fetch complete telemetry metrics snapshot from all bot subsystems."""
    host_emoji, host_name = failover.get_instance_display()
    instance_name, priority = failover.get_instance_info()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    # 1. Query Host Telemetry records
    h_res = await session.execute(select(HostTelemetry))
    all_hosts = {h.instance_name: h for h in h_res.scalars().all()}
    active_host_rec = all_hosts.get(instance_name)

    current_secs = active_host_rec.seconds_this_month if active_host_rec else 0
    current_hrs = current_secs // 3600
    current_mins = (current_secs % 3600) // 60

    # 2. Process Uptime
    boot_ts = getattr(bot, "boot_timestamp", None)
    if boot_ts:
        uptime_delta = datetime.now(timezone.utc) - datetime.fromtimestamp(boot_ts, tz=timezone.utc)
        up_hrs, up_rem = divmod(int(uptime_delta.total_seconds()), 3600)
        up_mins, _ = divmod(up_rem, 60)
        node_uptime = f"{up_hrs}h {up_mins:02d}m"
    else:
        node_uptime = "Just now"

    # 3. Node Runtime
    is_render = instance_name.startswith("render-") or instance_name.startswith("franklin-")
    limit_hours = failover.RENDER_MONTHLY_LIMIT_HOURS if is_render else None

    if limit_hours:
        api_detected = await failover.fetch_render_active_services_count(instance_name)
        configured_apps = getattr(config, "RENDER_SHARED_APPS", 1) or 1
        effective_concurrent = max(api_detected or 0, configured_apps, 1)
        allocated_hours = limit_hours // effective_concurrent if effective_concurrent > 1 else limit_hours
        pct = min(100.0, (current_secs / (allocated_hours * 3600)) * 100)
        filled = int(round(10 * pct / 100))
        bar = "█" * filled + "░" * (10 - filled)
        node_runtime = f"`[{bar}]` **{pct:.1f}%**\n`({current_hrs}h {current_mins:02d}m / {allocated_hours}h)`"
    else:
        bar = "█" * 10
        node_runtime = f"`[{bar}]` **100%**\n`Unlimited — Local Hardware`"

    # 4. Network / Gateway
    ping = round(bot.latency * 1000) if bot.latency is not None and not (bot.latency != bot.latency) else 0
    if bot.is_closed() or (bot.latency is None and ping == 0):
        gw_icon = "🔴"
        gw_status = "🔴 Disconnected"
    elif ping > 400:
        gw_icon = "🔴"
        gw_status = "🔴 Critical Latency"
    elif ping > 150:
        gw_icon = "🟡"
        gw_status = "🟡 Elevated Latency"
    else:
        gw_icon = "🟢"
        gw_status = "🟢 Connected"

    # 5. Audio Fleet
    radio_online = 0
    total_radio = len(config.RadioStations.ALL_STATIONS)
    for station in config.RadioStations.ALL_STATIONS:
        r_bot = get_radio_bot_by_channel(station["channel_id"])
        if r_bot and r_bot.is_ready() and r_bot.voice_client and r_bot.voice_client.is_connected():
            radio_online += 1

    fr_player = get_franklin_records_player(bot)
    if fr_player and fr_player.is_connected() and fr_player.current_channel:
        fr_str = f"🟢 Connected ({fr_player.current_channel.name})"
    elif fr_player:
        fr_str = "🟡 Standby"
    else:
        fr_str = "🔴 Offline"

    radio_icon = "🟢" if radio_online == total_radio else "🟡" if radio_online > 0 else "🔴"

    # 6. Failover
    next_node, next_display, next_priority, _, is_standby_online = failover.get_next_failover_node(instance_name, all_hosts)
    if next_node and is_standby_online:
        standby_str = "🟢 Armed & Ready"
        cloud_nodes_str = "🟢 Online"
    else:
        standby_str = "⚠️ None Active"
        cloud_nodes_str = "🔴 Offline"

    next_failover_str = next_display if next_node else "None"

    # 7. Overall Health Status Semantics
    if gw_icon == "🔴":
        overall_health = "🔴 CRITICAL"
        overall_status_text = "Discord Gateway experiencing critical latency or disconnection"
    elif gw_icon == "🟡" or radio_icon != "🟢" or standby_str == "⚠️ None Active":
        overall_health = "🟡 DEGRADED"
        reasons = []
        if gw_icon == "🟡":
            reasons.append(f"Elevated gateway latency ({ping}ms)")
        if radio_icon == "🟡":
            reasons.append(f"Partial radio fleet online ({radio_online}/{total_radio})")
        elif radio_icon == "🔴":
            reasons.append("Radio fleet offline")
        if standby_str == "⚠️ None Active":
            reasons.append("No active failover standby node")
        overall_status_text = " • ".join(reasons) if reasons else "Subsystem warnings detected"
    else:
        overall_health = "🟢 OPERATIONAL"
        overall_status_text = "All primary services operating nominally"

    return TelemetrySnapshot(
        overall_health=overall_health,
        overall_status_text=overall_status_text,
        node_name=host_name,
        node_emoji=host_emoji,
        node_uptime=node_uptime,
        node_runtime=node_runtime,
        gateway_latency_ms=ping,
        gateway_latency_status=gw_status,
        gateway_icon=gw_icon,
        radio_online=radio_online,
        radio_total=total_radio,
        radio_status_icon=radio_icon,
        franklin_records_status=fr_str,
        next_failover_node=next_failover_str,
        standby_status=standby_str,
        cloud_nodes_status=cloud_nodes_str,
        updated_at=datetime.now(timezone.utc),
        boot_timestamp=boot_ts,
        all_hosts=all_hosts,
    )


def build_operations_center_embed(snapshot: TelemetrySnapshot, bot: discord.Bot) -> discord.Embed:
    """Construct the clean two-column 🏛 BOT TELEMETRY embed."""
    now_utc = datetime.now(timezone.utc)
    current_month_name = now_utc.strftime("%B %Y")

    embed = discord.Embed(
        title="🏛️  THE RICHMEN'S ESTATE — BOT TELEMETRY",
        colour=config.Colours.GOLD if hasattr(config, "Colours") else 0xC9A84C,
        timestamp=snapshot.updated_at,
    )
    if bot.user and bot.user.display_avatar:
        embed.set_thumbnail(url=bot.user.display_avatar.url)

    # ── Row 1 (inline): Node | Latency ──────────────────────────────────────
    boot_str = f"<t:{snapshot.boot_timestamp}:R>" if snapshot.boot_timestamp else "Just now"
    embed.add_field(
        name="⚡  Node",
        value=(
            f"{snapshot.node_emoji} **{snapshot.node_name}**\n"
            f"🟢 `Active & Operational`\n"
            f"↑ {boot_str}"
        ),
        inline=True,
    )
    embed.add_field(
        name="📡  Latency",
        value=f"**`{snapshot.gateway_latency_ms}ms`** {snapshot.gateway_icon}\n*Discord Gateway*",
        inline=True,
    )
    embed.add_field(name="\u200b", value="\u200b", inline=True)

    # ── Row 2 (inline): Runtime | Next Failover ─────────────────────────────
    embed.add_field(
        name=f"📅  Runtime — {current_month_name}",
        value=(
            f"**Uptime:** `{snapshot.node_uptime}`\n"
            f"`{snapshot.node_runtime}`"
        ),
        inline=True,
    )

    embed.add_field(
        name="⚡  Next Failover",
        value=(
            f"**Next:** {snapshot.next_failover_node}\n"
            f"**Standby:** {snapshot.standby_status}\n"
            f"**Cloud:** {snapshot.cloud_nodes_status}"
        ),
        inline=True,
    )
    embed.add_field(name="\u200b", value="\u200b", inline=True)

    # ── Row 3 (full width): Audio Fleet ─────────────────────────────────────
    embed.add_field(
        name="📻  Audio Fleet",
        value=(
            f"**GTA V Radio** {snapshot.radio_status_icon} `{snapshot.radio_online}/{snapshot.radio_total} Online`"
            f"　　**Franklin Records** {snapshot.franklin_records_status}"
        ),
        inline=False,
    )

    embed.set_footer(
        text="The Richmen's Estate · Telemetry Monitor · Auto-refreshes every 30s",
        icon_url=bot.user.display_avatar.url if (bot.user and bot.user.display_avatar) else None,
    )
    return embed


async def build_status_embed(bot: discord.Bot, session) -> discord.Embed:
    """Backward-compatible adapter constructing the operations center embed."""
    snapshot = await fetch_telemetry_snapshot(bot, session)
    return build_operations_center_embed(snapshot, bot)


class OperationsCenterView(discord.ui.View):
    """Persistent interactive control view for the Bot Operations Center dashboard."""
    def __init__(self, bot: discord.Bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="🔄 Refresh", style=discord.ButtonStyle.secondary, custom_id="ops_refresh_btn", row=0)
    async def refresh_btn(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer()
        last_err = None
        for attempt in range(1, 4):  # 3 attempts
            try:
                async with await get_session() as session:
                    snapshot = await fetch_telemetry_snapshot(self.bot, session)
                    embed = build_operations_center_embed(snapshot, self.bot)
                if interaction.message:
                    await interaction.message.edit(embed=embed, view=self)
                return  # success — done
            except Exception as e:
                last_err = e
                err_str = str(e)
                is_rate_limit = (
                    "429" in err_str
                    or "1015" in err_str
                    or "rate limit" in err_str.lower()
                    or "cloudflare" in err_str.lower()
                    or "<!doctype" in err_str.lower()
                )
                if is_rate_limit and attempt < 3:
                    log.warning(f"  ⚠️  Operations Center : Rate limited (429), retrying in 5s (attempt {attempt}/3)...")
                    await asyncio.sleep(5)
                    continue
                elif is_rate_limit:
                    log.warning("  ⚠️  Operations Center : Rate limited after 3 attempts. Refresh aborted.")
                else:
                    log.error(f"Failed to refresh Operations Center via button: {e}")
                break

        # All attempts failed — notify the user quietly
        try:
            err_str = str(last_err) if last_err else ""
            is_rate_limit = last_err and ("429" in err_str or "1015" in err_str or "cloudflare" in err_str.lower() or "<!doctype" in err_str.lower())
            msg = "⚠️ Discord is rate limiting this server right now. Try again in a moment." if is_rate_limit else f"❌ Failed to refresh telemetry: {last_err}"
            await interaction.followup.send(msg, ephemeral=True)
        except Exception:
            pass

    @discord.ui.button(label="🎛 Audio", style=discord.ButtonStyle.secondary, custom_id="ops_audio_btn", row=0)
    async def audio_btn(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        embed = discord.Embed(
            title="🎛️  AUDIO FLEET DETAILED STATUS",
            description="Live status of all GTA V Radio stations and Franklin Records player.",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )

        stations_text = []
        for station in config.RadioStations.ALL_STATIONS:
            r_bot = get_radio_bot_by_channel(station["channel_id"])
            if r_bot and r_bot.is_ready() and r_bot.voice_client and r_bot.voice_client.is_connected():
                st_icon = "🟢 Connected"
            elif r_bot:
                st_icon = "🟡 Standby"
            else:
                st_icon = "🔴 Offline"
            stations_text.append(f"• **{station['name']}** (`#{station.get('name','station').lower()}`): {st_icon}")

        embed.add_field(
            name="📻 GTA V Radio Stations",
            value="\n".join(stations_text) if stations_text else "No stations configured.",
            inline=False,
        )

        fr_player = get_franklin_records_player(self.bot)
        if fr_player and fr_player.is_connected() and fr_player.current_channel:
            fr_info = f"🟢 Connected to {fr_player.current_channel.mention}"
        elif fr_player:
            fr_info = "🟡 Standby"
        else:
            fr_info = "🔴 Offline"

        embed.add_field(
            name="🎵 Franklin Records Player",
            value=fr_info,
            inline=False,
        )
        embed.set_footer(text="The Richmen's Estate · Audio Fleet Telemetry")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @discord.ui.button(label="🛡 Failover", style=discord.ButtonStyle.secondary, custom_id="ops_failover_btn", row=0)
    async def failover_btn(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        instance_name, priority = failover.get_instance_info()
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

        embed = discord.Embed(
            title="🛡️  CLUSTER FAILOVER & REDUNDANCY MATRIX",
            description=f"Current Active Host: **`{instance_name}`** (Priority `{priority}`)",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )

        try:
            async with await get_session() as session:
                h_res = await session.execute(select(HostTelemetry))
                all_hosts = {h.instance_name: h for h in h_res.scalars().all()}

            nodes_text = []
            for node in failover.FAILOVER_SEQUENCE:
                rec = all_hosts.get(node) or all_hosts.get(node.replace("render-", "franklin-"))
                emoji, label = failover.HOST_DISPLAY_NAMES.get(node, ("🟣", node.capitalize()))
                if rec and rec.last_heartbeat:
                    diff = (now_utc - rec.last_heartbeat).total_seconds()
                    st = "🟢 Active" if rec.status == "ACTIVE" else ("🟡 Standby" if diff <= 20 else f"🔴 Stale ({int(diff)}s ago)")
                else:
                    st = "🔴 Offline"
                nodes_text.append(f"{emoji} **{label}** (`{node}`): {st}")

            embed.add_field(
                name="Cluster Nodes Status",
                value="\n".join(nodes_text) if nodes_text else "No nodes detected.",
                inline=False,
            )
        except Exception as e:
            embed.add_field(name="Cluster Nodes Status", value=f"⚠️ Failed to query node cluster: {e}", inline=False)

        embed.set_footer(text="The Richmen's Estate · Failover Telemetry")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @discord.ui.button(label="📊 Details", style=discord.ButtonStyle.secondary, custom_id="ops_details_btn", row=0)
    async def details_btn(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        boot_ts = getattr(self.bot, "boot_timestamp", None)
        boot_str = f"<t:{boot_ts}:F>" if boot_ts else "Unknown"

        embed = discord.Embed(
            title="📊  DEEP DIAGNOSTICS & SYSTEM METRICS",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )

        embed.add_field(
            name="⚙️ Environment",
            value=(
                f"**Python:** {platform.python_version()}\n"
                f"**Pycord:** {discord.__version__}\n"
                f"**OS Platform:** {platform.system()} {platform.release()}"
            ),
            inline=True,
        )

        embed.add_field(
            name="🤖 Bot Core",
            value=(
                f"**Cogs Loaded:** {len(self.bot.cogs)}\n"
                f"**Guilds:** {len(self.bot.guilds)}\n"
                f"**Boot Timestamp:** {boot_str}"
            ),
            inline=True,
        )

        embed.set_footer(text="The Richmen's Estate · System Diagnostics")
        await interaction.followup.send(embed=embed, ephemeral=True)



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
                    snapshot = await fetch_telemetry_snapshot(self.bot, session)
                    embed = build_operations_center_embed(snapshot, self.bot)

                view = OperationsCenterView(self.bot)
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
                                if any("ESTATE" in (e.title or "").upper() or "TELEMETRY" in (e.title or "").upper() or "OPERATIONS" in (e.description or "").upper() for e in pin.embeds):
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
                                if any("ESTATE" in (e.title or "").upper() or "TELEMETRY" in (e.title or "").upper() or "OPERATIONS" in (e.description or "").upper() for e in msg.embeds):
                                    target_msg = msg
                                    self._status_message_id = msg.id
                                    break
                    except Exception:
                        pass

                # 4. If none found, post new dashboard message and pin it
                if not target_msg:
                    target_msg = await bot_status_ch.send(embed=embed, view=view)
                    self._status_message_id = target_msg.id
                    try:
                        await target_msg.pin(reason="Persistent Estate Bot Operations Center")
                    except Exception:
                        pass
                    if is_boot:
                        log.info(f"  📊  Records Room   : Bot Operations Center synchronized in #{bot_status_ch.name}")
                    else:
                        log.debug(f"Created persistent dashboard message in #{bot_status_ch.name} (ID: {target_msg.id})")
                else:
                    await target_msg.edit(embed=embed, view=view)
                    if is_boot:
                        log.info(f"  📊  Records Room   : Bot Operations Center synchronized in #{bot_status_ch.name}")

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