# ============================================================
#  THE ARCHITECT BOT — cogs/server_tools.py
#  /lockdown, /unlockdown, /antiraid, /unban-list, /slowmode-all, /archive
#  /pin, /move, /massrole, /xpignore
#  Advanced Anti-Raid System — Mass-join detection & Account Age filtering
# ============================================================

import logging
import asyncio
from datetime import datetime, timezone, timedelta
from collections import deque
import discord
from discord.ext import commands
from sqlalchemy import select

import config
from config import Channels
from database.db import get_session
from database.models import ServerAntiRaidConfig
from utils.checks import is_staff, is_moderator, is_godfather
from utils.embeds import server_log, permission_denied_embed

log = logging.getLogger("architect.server_tools")

CH_INCIDENT_LOGS = Channels.INCIDENT_LOGS

# Default fallback config values
DEFAULT_JOIN_THRESHOLD = 10   # joins within window = raid
DEFAULT_TIME_WINDOW    = 60   # seconds


class ServerToolsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._recent_joins: deque = deque()   # stores (datetime, Member) tuples
        self._lockdown_active: bool = False
        self._xp_ignored_channels: set[int] = set()

    async def _get_raid_config(self, guild_id: int) -> ServerAntiRaidConfig:
        """Fetch or initialize ServerAntiRaidConfig for a guild."""
        async with await get_session() as session:
            result = await session.execute(
                select(ServerAntiRaidConfig).where(ServerAntiRaidConfig.guild_id == guild_id)
            )
            cfg = result.scalar_one_or_none()
            if not cfg:
                cfg = ServerAntiRaidConfig(
                    guild_id=guild_id,
                    enabled=True,
                    join_threshold=DEFAULT_JOIN_THRESHOLD,
                    time_window=DEFAULT_TIME_WINDOW,
                    raid_action="LOCKDOWN",
                    min_account_age_days=0,
                    age_action="FLAG",
                )
                session.add(cfg)
                await session.commit()
                await session.refresh(cfg)
            return cfg

    # ── /lockdown & /unlockdown ────────────────────────────────

    @discord.slash_command(
        name="lockdown",
        description="Lock every text channel in the server. Senior Command only.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    async def lockdown(
        self,
        ctx: discord.ApplicationContext,
        reason: discord.Option(str, "Reason for lockdown", required=False, default="Emergency lockdown"),
    ) -> None:
        await ctx.defer(ephemeral=True)

        is_admin_or_owner = ctx.author.guild_permissions.administrator or (ctx.guild and ctx.guild.owner_id == ctx.author.id)
        if not is_admin_or_owner and not any(r.name in {"The Godfather", "The Underboss", "The Consigliere"} for r in ctx.author.roles):
            embed = permission_denied_embed(
                command_name="lockdown",
                required_rank="The Consigliere or above (Senior Command)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        self._lockdown_active = True
        everyone = ctx.guild.default_role
        locked = 0

        for channel in ctx.guild.text_channels:
            try:
                await channel.set_permissions(everyone, send_messages=False, reason=f"Lockdown by {ctx.author}: {reason}")
                locked += 1
            except discord.Forbidden:
                pass

        embed = discord.Embed(
            title="🔒  SERVER LOCKDOWN ACTIVATED",
            description=f"Locked **{locked}** text channels across the server.\n\n**Reason:** {reason}",
            colour=0xE74C3C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text=f"Triggered by {ctx.author.display_name}")
        await ctx.respond(embed=embed, ephemeral=True)

        # Broadcast to incident logs
        ch = ctx.guild.get_channel(CH_INCIDENT_LOGS)
        if ch:
            await ch.send(embed=embed)

    @discord.slash_command(
        name="unlockdown",
        description="Lift server lockdown and restore channel permissions. Senior Command only.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    async def unlockdown(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        is_admin_or_owner = ctx.author.guild_permissions.administrator or (ctx.guild and ctx.guild.owner_id == ctx.author.id)
        if not is_admin_or_owner and not any(r.name in {"The Godfather", "The Underboss", "The Consigliere"} for r in ctx.author.roles):
            embed = permission_denied_embed(
                command_name="unlockdown",
                required_rank="The Consigliere or above (Senior Command)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        self._lockdown_active = False
        everyone = ctx.guild.default_role
        unlocked = 0

        for channel in ctx.guild.text_channels:
            try:
                await channel.set_permissions(everyone, send_messages=None, reason=f"Unlockdown by {ctx.author}")
                unlocked += 1
            except discord.Forbidden:
                pass

        embed = discord.Embed(
            title="🔓  SERVER LOCKDOWN LIFTED",
            description=f"Unlocked **{unlocked}** text channels across the server.",
            colour=0x2ECC71,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text=f"Lifted by {ctx.author.display_name}")
        await ctx.respond(embed=embed, ephemeral=True)

        ch = ctx.guild.get_channel(CH_INCIDENT_LOGS)
        if ch:
            await ch.send(embed=embed)

    # ── Anti-Raid Command Group ────────────────────────────────

    antiraid_group = discord.SlashCommandGroup(
        "antiraid",
        "Configure anti-raid protection, custom thresholds, auto-kick/ban, and account age filters.",
        default_member_permissions=discord.Permissions(administrator=True),
    )

    @antiraid_group.command(name="status", description="View current Anti-Raid & Account Age Protection settings.")
    async def antiraid_status(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        cfg = await self._get_raid_config(ctx.guild.id)

        status_str = "🟢 **Enabled**" if cfg.enabled else "🔴 **Disabled**"
        action_emoji = "🔒" if cfg.raid_action == "LOCKDOWN" else ("👢" if cfg.raid_action == "KICK" else "🔨")
        age_emoji = "⚠️" if cfg.age_action == "FLAG" else ("👢" if cfg.age_action == "KICK" else "🔨")
        age_status = f"`{cfg.min_account_age_days} Days` ({age_emoji} `{cfg.age_action}`)" if cfg.min_account_age_days > 0 else "🔴 Disabled"

        embed = discord.Embed(
            title="🛡️  ANTI-RAID & SECURITY CONTROL CENTER",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Protection Status", value=status_str, inline=True)
        embed.add_field(name="Raid Threshold", value=f"**`{cfg.join_threshold}` Joins** in **`{cfg.time_window}s`**", inline=True)
        embed.add_field(name="Raid Action", value=f"{action_emoji} **`{cfg.raid_action}`**", inline=True)
        embed.add_field(name="Min Account Age Filter", value=age_status, inline=False)

        embed.set_footer(text="The Richmen's Estate · Anti-Raid Engine")
        await ctx.respond(embed=embed, ephemeral=True)

    @antiraid_group.command(name="toggle", description="Enable or disable anti-raid protection.")
    async def antiraid_toggle(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            res = await session.execute(
                select(ServerAntiRaidConfig).where(ServerAntiRaidConfig.guild_id == ctx.guild.id)
            )
            cfg = res.scalar_one_or_none()
            if not cfg:
                cfg = ServerAntiRaidConfig(guild_id=ctx.guild.id, enabled=True)
                session.add(cfg)
            cfg.enabled = not cfg.enabled
            await session.commit()
            new_status = cfg.enabled

        st_str = "🟢 **Enabled**" if new_status else "🔴 **Disabled**"
        await ctx.respond(f"🛡️ Anti-Raid protection is now {st_str}.", ephemeral=True)

    @antiraid_group.command(name="config", description="Configure join threshold, time window, and raid action.")
    async def antiraid_config(
        self,
        ctx: discord.ApplicationContext,
        threshold: discord.Option(int, "Number of member joins to trigger raid detection (e.g. 5 or 10)", min_value=2, max_value=50, required=True),
        window_seconds: discord.Option(int, "Time window in seconds (e.g. 30 or 60)", min_value=5, max_value=300, required=True),
        action: discord.Option(str, "Action to take when a raid is detected", choices=["LOCKDOWN", "KICK", "BAN"], required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            res = await session.execute(
                select(ServerAntiRaidConfig).where(ServerAntiRaidConfig.guild_id == ctx.guild.id)
            )
            cfg = res.scalar_one_or_none()
            if not cfg:
                cfg = ServerAntiRaidConfig(guild_id=ctx.guild.id)
                session.add(cfg)
            cfg.join_threshold = threshold
            cfg.time_window = window_seconds
            cfg.raid_action = action
            await session.commit()

        embed = discord.Embed(
            title="✅ Anti-Raid Threshold Updated",
            description=(
                f"• **Join Sensitivity:** `{threshold}` joins within `{window_seconds}s`\n"
                f"• **Raid Action:** `{action}`"
            ),
            colour=0x2ECC71,
        )
        await ctx.respond(embed=embed, ephemeral=True)

    @antiraid_group.command(name="agefilter", description="Configure minimum account age requirements for joining members.")
    async def antiraid_agefilter(
        self,
        ctx: discord.ApplicationContext,
        min_days: discord.Option(int, "Minimum account age in days (0 to disable, e.g. 7 for 7 days)", min_value=0, max_value=365, required=True),
        action: discord.Option(str, "Action for young accounts: FLAG (log only), KICK, or BAN", choices=["FLAG", "KICK", "BAN"], required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            res = await session.execute(
                select(ServerAntiRaidConfig).where(ServerAntiRaidConfig.guild_id == ctx.guild.id)
            )
            cfg = res.scalar_one_or_none()
            if not cfg:
                cfg = ServerAntiRaidConfig(guild_id=ctx.guild.id)
                session.add(cfg)
            cfg.min_account_age_days = min_days
            cfg.age_action = action
            await session.commit()

        status_text = f"Requires accounts to be at least `{min_days}` days old ({action})." if min_days > 0 else "Account age filtering disabled."
        embed = discord.Embed(
            title="✅ Account Age Filter Updated",
            description=status_text,
            colour=0x2ECC71,
        )
        await ctx.respond(embed=embed, ephemeral=True)

    # ── Automated Member Join Event Listener ───────────────────

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot:
            return

        cfg = await self._get_raid_config(member.guild.id)
        if not cfg.enabled:
            return

        now = datetime.now(timezone.utc)

        # ── 1. ACCOUNT AGE FILTER CHECK ──────────────────────────
        if cfg.min_account_age_days > 0:
            created_at = member.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            account_age_days = (now - created_at).days

            if account_age_days < cfg.min_account_age_days:
                age_reason = f"Security Gate: Account age ({account_age_days}d) is below minimum requirement ({cfg.min_account_age_days}d)."
                log.warning(f"  ⚠️ Account Age Filter: {member} ({member.id}) created {account_age_days}d ago -> Action: {cfg.age_action}")

                if cfg.age_action == "KICK":
                    try:
                        await member.send(f"⚠️ You were removed from **{member.guild.name}**: Your Discord account must be at least {cfg.min_account_age_days} days old.")
                    except Exception:
                        pass
                    try:
                        await member.kick(reason=age_reason)
                    except Exception as e:
                        log.error(f"Failed to kick young account {member}: {e}")

                elif cfg.age_action == "BAN":
                    try:
                        await member.send(f"⛔ You were banned from **{member.guild.name}**: Your Discord account must be at least {cfg.min_account_age_days} days old.")
                    except Exception:
                        pass
                    try:
                        await member.ban(reason=age_reason, delete_message_days=1)
                    except Exception as e:
                        log.error(f"Failed to ban young account {member}: {e}")

                # Log to incident channel
                ch = member.guild.get_channel(CH_INCIDENT_LOGS)
                if ch:
                    act_emoji = "👢" if cfg.age_action == "KICK" else ("🔨" if cfg.age_action == "BAN" else "⚠️")
                    has_custom_avatar = member.avatar is not None
                    avatar_str = "🟢 Custom Avatar" if has_custom_avatar else "⚠️ Default Avatar (No Custom Profile Picture)"

                    embed = discord.Embed(
                        title=f"{act_emoji}  Account Security & Alt Risk Flag",
                        description=(
                            f"**User:** {member.mention} (`{member.id}`)\n"
                            f"**Account Created:** <t:{int(created_at.timestamp())}:R> ({account_age_days} days ago)\n"
                            f"**Required Minimum:** `{cfg.min_account_age_days} days`\n"
                            f"**Profile Status:** {avatar_str}\n"
                            f"**Action Taken:** `{cfg.age_action}`"
                        ),
                        colour=0xE67E22 if cfg.age_action == "FLAG" else 0xE74C3C,
                        timestamp=datetime.utcnow(),
                    )
                    if member.display_avatar:
                        embed.set_thumbnail(url=member.display_avatar.url)
                    await ch.send(embed=embed)

                if cfg.age_action in ("KICK", "BAN"):
                    return  # Stop further processing if member was removed

        # ── 2. MASS-JOIN RAID DETECTION ──────────────────────────
        if self._lockdown_active:
            return

        self._recent_joins.append((now, member))

        # Clean joins outside configured time window
        cutoff = now - timedelta(seconds=cfg.time_window)
        while self._recent_joins and self._recent_joins[0][0] < cutoff:
            self._recent_joins.popleft()

        if len(self._recent_joins) >= cfg.join_threshold:
            raiders = [m for _, m in self._recent_joins]
            await self._trigger_raid_action(member.guild, cfg, raiders)

    async def _trigger_raid_action(self, guild: discord.Guild, cfg: ServerAntiRaidConfig, raiders: list[discord.Member]) -> None:
        if self._lockdown_active:
            return

        self._lockdown_active = True
        everyone = guild.default_role
        locked = 0

        # Always lock down text channels first for immediate safety
        for channel in guild.text_channels:
            try:
                await channel.set_permissions(everyone, send_messages=False, reason=f"Auto-lockdown: Raid detected ({len(raiders)} joins)")
                locked += 1
            except discord.Forbidden:
                pass

        # Execute configured action on raider accounts (Auto-Kick / Auto-Ban)
        action_count = 0
        if cfg.raid_action in ("KICK", "BAN"):
            for raider in list(raiders):
                try:
                    if cfg.raid_action == "KICK":
                        await raider.kick(reason=f"Auto-Raid Protection: Mass join detected ({len(raiders)} joins in {cfg.time_window}s)")
                        action_count += 1
                    elif cfg.raid_action == "BAN":
                        await raider.ban(reason=f"Auto-Raid Protection: Mass join detected ({len(raiders)} joins in {cfg.time_window}s)", delete_message_days=1)
                        action_count += 1
                except Exception as e:
                    log.error(f"Failed to execute raid {cfg.raid_action} on {raider}: {e}")

        # Alert staff in incident logs
        ch = guild.get_channel(CH_INCIDENT_LOGS)
        if ch:
            action_desc = f"Enforced **{cfg.raid_action}** on **{action_count}** raiding accounts." if cfg.raid_action in ("KICK", "BAN") else "Channels locked. Staff review required."
            embed = discord.Embed(
                title="🚨  RAID DETECTED — AUTOMATED DEFENSE ACTIVATED",
                description=(
                    f"**{len(raiders)}** members joined within **{cfg.time_window} seconds**.\n\n"
                    f"**Configured Action:** `{cfg.raid_action}`\n"
                    f"{action_desc}\n\n"
                    f"**Text Channels Locked:** {locked}\n"
                    f"Use `/unlockdown` to restore standard permissions when safe."
                ),
                colour=0xE74C3C,
                timestamp=datetime.utcnow(),
            )
            embed.set_footer(text="The Richmen's Security Engine")
            await ch.send(embed=embed)

        log.warning(f"Raid detected in {guild.name} ({len(raiders)} joins in {cfg.time_window}s) — Action: {cfg.raid_action} executed on {action_count} accounts")


def setup(bot: discord.Bot):
    bot.add_cog(ServerToolsCog(bot))
