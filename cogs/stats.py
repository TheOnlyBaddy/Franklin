# ============================================================
#  THE ARCHITECT BOT — cogs/stats.py
#  /stats — personal stats card for each member
#  Shows messages, XP, level, rank, streak, voice time
# ============================================================

import logging
from datetime import datetime, timezone, date
import discord
from discord.ext import commands
from sqlalchemy import select, func
from database.db import get_session
from database.models import MemberXP, Warning
from utils.checks import is_moderator

log = logging.getLogger("architect.stats")


def xp_progress(total_xp: int) -> tuple[int, int, int]:
    def xp_for_level(level: int) -> int:
        return int(100 * (level ** 1.5)) if level > 0 else 0

    level = 0
    remaining = total_xp
    while level < 40:
        needed = xp_for_level(level + 1)
        if remaining < needed:
            break
        remaining -= needed
        level += 1
    next_needed = xp_for_level(level + 1) if level < 40 else 0
    return level, remaining, next_needed


def role_for_level(level: int) -> str:
    thresholds = {
        40: "The King of The Richmen's",
        35: "Yonko",
        30: "Warlord",
        25: "Fleet Admiral",
        20: "Vice Admiral",
        15: "Supernova",
        10: "Rookie",
        5:  "Cabin Boy",
        1:  "Deckhand",
        0:  "Castaway",
    }
    for threshold in sorted(thresholds.keys(), reverse=True):
        if level >= threshold:
            return thresholds[threshold]
    return "Castaway"


class StatsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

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
        description="Live health and hosting status for Franklin and all estate music bots. Moderator only."
    )
    @is_moderator()
    async def status(self, ctx: discord.ApplicationContext) -> None:
        import config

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
        guild = ctx.guild

        import config
        import database.failover as failover
        from database.models import BotLeaderLock, HostTelemetry
        from radio.manager import get_radio_bot_by_channel
        from cogs.music import get_franklin_records_player, get_franklin_records_bot

        host_emoji, host_name = failover.get_instance_display()
        instance_name, priority = failover.get_instance_info()

        # Query database failover lock
        lock_info = "Standalone Instance"
        try:
            async with await get_session() as session:
                res = await session.execute(select(BotLeaderLock).where(BotLeaderLock.id == 1))
                lock = res.scalar_one_or_none()
                if lock:
                    lock_info = f"👑 Active Leader: `{lock.leader_name}` (Priority {lock.priority}) · Heartbeat <t:{int(lock.last_heartbeat.timestamp())}:R>"
        except Exception:
            pass

        embed = discord.Embed(
            title="🤖  Estate Bot Cluster — System Status",
            description=f"Live health and operational telemetry for all Estate bot services.\n{lock_info}",
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        if self.bot.user and self.bot.user.display_avatar:
            embed.set_thumbnail(url=self.bot.user.display_avatar.url)

        # 1. Master Controller: Franklin
        ping = round(self.bot.latency * 1000)
        boot_ts = getattr(self.bot, "boot_timestamp", None)
        boot_str = f"<t:{boot_ts}:R>" if boot_ts else "Active"
        embed.add_field(
            name="👑  The Architect (Franklin)",
            value=(
                f"**Status:** 🟢 Online (Active Leader)\n"
                f"**Hosting Node:** {host_emoji} {host_name} (`{instance_name}`)\n"
                f"**Ping:** `{ping}ms` | **Started:** {boot_str}\n"
                f"**Cogs Loaded:** `{len(self.bot.cogs)}` modules"
            ),
            inline=False,
        )

        # 2. GTA V Radio Station Bots
        for station in config.RadioStations.ALL_STATIONS:
            s_name = station["name"]
            freq = station["freq"]
            ch_id = station["channel_id"]
            r_bot = get_radio_bot_by_channel(ch_id)

            if r_bot and r_bot.is_ready():
                vc = r_bot.voice_client
                vc_connected = vc and vc.is_connected()
                vc_status = "🟢 Connected (24/7)" if vc_connected else "🟡 Reconnecting..."
                deaf_status = "🎧 Self-Deafened" if (vc and vc_connected) else ""

                if r_bot.current_song:
                    playback = f"🎶 Playing: **[{r_bot.current_song.title[:32]}]({r_bot.current_song.url})** (`{r_bot.current_song.duration_str}`)"
                else:
                    playback = "💤 Idle in VC"

                s_status = f"🟢 Online\n**Voice:** {vc_status} in <#{ch_id}> {deaf_status}\n**Playback:** {playback}"
            else:
                s_status = "🔴 Offline" if not station.get("token") else "🔴 Standby / Reconnecting"

            embed.add_field(
                name=f"📻  {s_name} ({freq})",
                value=s_status,
                inline=False,
            )

        # 3. Franklin Records (Anywhere Music Bot)
        fr_player = get_franklin_records_player(self.bot)
        if fr_player:
            if fr_player.is_connected() and fr_player.current_channel:
                fr_vc_name = fr_player.current_channel.name
                fr_playback = f"🎶 Playing: **{fr_player.current_song.title[:32]}**" if fr_player.current_song else "💤 Idle in VC"
                fr_status = f"🟢 Connected in **{fr_vc_name}** 🎧 Self-Deafened\n**Playback:** {fr_playback}"
            else:
                fr_status = "🟢 Online · 💤 Standby (Available for any VC via `/music play`)"
        else:
            fr_status = "🔴 Offline"

        embed.add_field(
            name="🎙️  Franklin Records (Anywhere Music)",
            value=fr_status,
            inline=False,
        )

        # 4. Render Hosts Runtime & Usage (Monthly 750h Quota Tracker)
        try:
            async with await get_session() as session:
                h_res = await session.execute(select(HostTelemetry))
                all_hosts = {h.instance_name: h for h in h_res.scalars().all()}
        except Exception:
            all_hosts = {}

        host_lines = []
        known_nodes = [
            ("render-main", "🟣 Render (Main)", 750),
            ("render-secondary", "🟣 Render (Secondary)", 750),
            ("render-baddy", "🟣 Render (Baddy)", 750),
            ("render-micheal", "🟣 Render (Micheal)", 750),
            ("local", "🖥️ Local PC", None),
        ]

        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        current_month_name = now_utc.strftime("%B %Y")

        for key, default_label, limit_hours in known_nodes:
            rec = all_hosts.get(key)
            if rec:
                time_since = (now_utc - rec.last_heartbeat).total_seconds()
                if time_since <= 45:
                    status_badge = "🟢 Active Leader" if rec.status == "ACTIVE" else "🟡 Standby"
                else:
                    status_badge = "🔴 Offline"

                secs = rec.seconds_this_month
                hrs = secs // 3600
                mins = (secs % 3600) // 60
                time_str = f"{hrs}h {mins:02d}m"

                if limit_hours:
                    pct = min(100.0, (secs / (limit_hours * 3600)) * 100)
                    rem_hrs = max(0, limit_hours - hrs)
                    host_lines.append(
                        f"• **{default_label}**: {status_badge}\n"
                        f"  ⏱️ Running: `{time_str}` / `{limit_hours}h` ({pct:.1f}% used · `{rem_hrs}h` left)"
                    )
                else:
                    host_lines.append(
                        f"• **{default_label}**: {status_badge}\n"
                        f"  ⏱️ Running: `{time_str}` (Unlimited PC)"
                    )
            else:
                if limit_hours:
                    host_lines.append(
                        f"• **{default_label}**: 🔴 Offline\n"
                        f"  ⏱️ Running: `0h 00m` / `{limit_hours}h` (0.0% used · `{limit_hours}h` left)"
                    )
                else:
                    host_lines.append(
                        f"• **{default_label}**: 🔴 Offline\n"
                        f"  ⏱️ Running: `0h 00m` (Unlimited PC)"
                    )

        embed.add_field(
            name=f"☁️  Render Hosts Runtime — {current_month_name} (750h Limit)",
            value="\n".join(host_lines),
            inline=False,
        )

        embed.set_footer(text="The Richmen's Estate · Systems Operations · Est. 2024")
        await ctx.respond(embed=embed)


def setup(bot: discord.Bot):
    bot.add_cog(StatsCog(bot))