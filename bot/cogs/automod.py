# ============================================================
#  THE ARCHITECT BOT — cogs/automod.py
#  Advanced Auto-Mod, Warn Escalation, TempBans, ModStats & Shadowmute
# ============================================================

import logging
import asyncio
import re
from datetime import datetime, timezone, timedelta
from collections import deque
import discord
from utils import errors
from discord.ext import commands, tasks
from sqlalchemy import select, func, update

import config
from config import Channels
from database.db import get_session
from database.models import (
    AutoModConfig, TempBanRecord, Warning, ModerationAction, TicketRecord
)
from utils.checks import is_staff, is_moderator, is_godfather, check_is_staff, deny_if_outranked
from utils.embeds import permission_denied_embed

log = logging.getLogger("architect.automod")

CH_INCIDENT_LOGS = Channels.INCIDENT_LOGS

# Who may use /shadowmute, and who can read the isolation channel
ISOLATION_ROLES = {"The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "Architect", "Dot"}

# Three or more accents on one letter, an invisible character inside a Latin word, or reversed text.
# One or two accents, and joiners in emoji, Hindi, Persian or Hebrew, are normal writing.
ZALGO_REGEX = re.compile(
    r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20dc\ufe20-\ufe2f]{3}"
    r"|(?<=[A-Za-z0-9])[\u200b-\u200f]+(?=[A-Za-z0-9])"
    r"|[\u202d\u202e]"
)


class AutoModCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # Per-user message history for repeat spam detection: dict[user_id, deque[(datetime, msg_content)]]
        self._user_msg_history: dict[int, deque] = {}
        self.temp_ban_checker.start()

    def cog_unload(self):
        self.temp_ban_checker.cancel()

    async def _get_automod_config(self, guild_id: int) -> AutoModConfig:
        """Fetch or initialize AutoModConfig for a guild."""
        async with await get_session() as session:
            result = await session.execute(
                select(AutoModConfig).where(AutoModConfig.guild_id == guild_id)
            )
            cfg = result.scalar_one_or_none()
            if not cfg:
                cfg = AutoModConfig(
                    guild_id=guild_id,
                    mention_limit=5,
                    caps_percentage=70,
                    repeat_spam_limit=3,
                    zalgo_filter_enabled=True,
                    warn_escalation_enabled=True,
                )
                session.add(cfg)
                await session.commit()
                await session.refresh(cfg)
            return cfg

    # ── TempBan Expiration Loop ────────────────────────────────

    @tasks.loop(seconds=60)
    async def temp_ban_checker(self):
        """Background task checking for expired temporary bans and unbanning users."""
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        try:
            async with await get_session() as session:
                res = await session.execute(
                    select(TempBanRecord).where(
                        TempBanRecord.active == True,
                        TempBanRecord.unban_at <= now_utc
                    )
                )
                expired_bans = res.scalars().all()
        except Exception as e:
            log.error(f"Error in temp_ban_checker loop: {e}")
            return

        for record in expired_bans:
            guild = self.bot.get_guild(record.guild_id)
            if not guild:
                continue
            try:
                await self._lift_temp_ban(guild, record)
            except Exception as e:
                log.error(f"Failed to unban user {record.user_id} in {guild.name}, trying again next round: {e}")

    async def _lift_temp_ban(self, guild: discord.Guild, record: TempBanRecord) -> None:
        """Unban one member. The row is switched off only when the ban is really gone."""
        lifted = True
        try:
            await guild.unban(discord.Object(record.user_id), reason=f"Auto-TempBan Expired (Original: {record.reason})"[:512])
        except discord.NotFound as e:
            if e.code not in (10013, 10026):  # Unknown User, Unknown Ban
                raise
            lifted = False

        async with await get_session() as session:
            await session.execute(update(TempBanRecord).where(TempBanRecord.id == record.id).values(active=False))
            await session.commit()
        if not lifted:
            return
        log.info(f"🔨 [MODERATION] Franklin unbanned {record.user_id}, the temp-ban is over")

        # Dispatch notice to incident log
        ch = guild.get_channel(CH_INCIDENT_LOGS)
        if ch:
            embed = discord.Embed(
                title="🔓  TEMPORARY BAN EXPIRED",
                description=(
                    f"**User:** <@{record.user_id}> (`{record.user_id}`)\n"
                    f"**Original Reason:** {record.reason}\n"
                    f"**Status:** Unbanned automatically by TempBan Scheduler"
                ),
                colour=0x2ECC71,
                timestamp=datetime.utcnow(),
            )
            try:
                await ch.send(embed=embed)
            except discord.HTTPException as e:
                log.error(f"Failed to post the temp-ban notice for user {record.user_id}: {e}")

    @temp_ban_checker.before_loop
    async def before_temp_ban_checker(self):
        await self.bot.wait_until_ready()

    # ── Auto-Mod Message Listener ──────────────────────────────

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if not message.guild or message.author.bot:
            return

        # Skip staff members, moderators, and administrators from auto-mod checks
        if isinstance(message.author, discord.Member):
            if (
                check_is_staff(message.author)
                or message.author.guild_permissions.administrator
                or (message.guild and message.author.id == message.guild.owner_id)
            ):
                return

        bot_member = message.guild.me if message.guild else None
        ch_perms = message.channel.permissions_for(bot_member) if bot_member else None
        can_manage_msgs = bool(ch_perms and ch_perms.manage_messages)
        can_send_msgs = bool(ch_perms and ch_perms.send_messages)

        cfg = await self._get_automod_config(message.guild.id)
        now = datetime.now(timezone.utc)

        # 1. MENTION SPAM CHECK
        if cfg.mention_limit > 0:
            total_mentions = len(message.mentions) + len(message.role_mentions)
            if total_mentions >= cfg.mention_limit:
                if not can_manage_msgs:
                    log.warning(f"AutoMod Mention Spam detected in #{message.channel.name} but bot lacks Manage Messages permission.")
                    return
                try:
                    await message.delete()
                    if isinstance(message.author, discord.Member):
                        can_timeout = (
                            bot_member
                            and bot_member.guild_permissions.moderate_members
                            and bot_member.top_role > message.author.top_role
                            and message.author.id != message.guild.owner_id
                        )
                        if can_timeout:
                            await message.author.timeout_for(timedelta(minutes=15), reason=f"AutoMod: Mention Spam ({total_mentions} mentions)")
                    log.warning(f"AutoMod Mention Spam: {message.author} deleted in #{message.channel.name}")

                    ch = message.guild.get_channel(CH_INCIDENT_LOGS)
                    if ch:
                        embed = discord.Embed(
                            title="🛡️ AutoMod: Mention Spam Detected",
                            description=f"**User:** {message.author.mention}\n**Mentions:** `{total_mentions}`\n**Action:** Message deleted & 15m Timeout",
                            colour=0xE74C3C,
                            timestamp=datetime.utcnow(),
                        )
                        await ch.send(embed=embed)
                    return
                except discord.Forbidden:
                    log.warning(f"AutoMod: Missing permissions to enforce mention spam in #{message.channel.name}.")
                    return
                except Exception as e:
                    log.error(f"Failed to execute mention spam protection: {e}")

        # 2. CAPS SPAM CHECK
        if cfg.caps_percentage > 0 and len(message.content) >= 10:
            letters = [c for c in message.content if c.isalpha()]
            if letters:
                caps = [c for c in letters if c.isupper()]
                caps_pct = (len(caps) / len(letters)) * 100
                if caps_pct >= cfg.caps_percentage:
                    if not can_manage_msgs:
                        log.debug(f"AutoMod Caps Spam detected from {message.author} in #{message.channel.name} but bot lacks Manage Messages.")
                        return
                    try:
                        await message.delete()
                        if can_send_msgs:
                            await message.channel.send(f"⚠️ {message.author.mention}, please avoid excessive CAPITAL LETTERS.", delete_after=6)
                        log.info(f"AutoMod Caps Spam: {message.author} ({caps_pct:.1f}% caps) in #{message.channel.name}")
                        return
                    except discord.Forbidden:
                        log.warning(f"AutoMod: Missing permissions to delete message or warn for caps spam in #{message.channel.name}.")
                        return
                    except Exception as e:
                        log.error(f"Failed to execute caps spam protection: {e}")

        # 3. REPEATED TEXT SPAM CHECK
        if cfg.repeat_spam_limit > 0 and message.content:
            uid = message.author.id
            if uid not in self._user_msg_history:
                self._user_msg_history[uid] = deque()

            history = self._user_msg_history[uid]
            history.append((now, message.content.strip().lower()))

            # Clean entries older than 10 seconds
            cutoff = now - timedelta(seconds=10)
            while history and history[0][0] < cutoff:
                history.popleft()

            # Check matching identical messages
            same_msgs = [text for _, text in history if text == message.content.strip().lower()]
            if len(same_msgs) >= cfg.repeat_spam_limit:
                if not can_manage_msgs:
                    log.debug(f"AutoMod Repeat Spam detected from {message.author} in #{message.channel.name} but bot lacks Manage Messages.")
                    return
                try:
                    await message.delete()
                    if isinstance(message.author, discord.Member):
                        can_timeout = (
                            bot_member
                            and bot_member.guild_permissions.moderate_members
                            and bot_member.top_role > message.author.top_role
                            and message.author.id != message.guild.owner_id
                        )
                        if can_timeout:
                            await message.author.timeout_for(timedelta(minutes=30), reason="AutoMod: Repeated Text Spam")
                    log.warning(f"AutoMod Repeat Spam: {message.author} deleted in #{message.channel.name}")

                    ch = message.guild.get_channel(CH_INCIDENT_LOGS)
                    if ch:
                        embed = discord.Embed(
                            title="🛡️ AutoMod: Repeated Text Spam Detected",
                            description=f"**User:** {message.author.mention}\n**Repeats:** `{len(same_msgs)} times in 10s`\n**Action:** Message deleted & 30m Timeout",
                            colour=0xE74C3C,
                            timestamp=datetime.utcnow(),
                        )
                        await ch.send(embed=embed)
                    return
                except discord.Forbidden:
                    log.warning(f"AutoMod: Missing permissions to enforce repeat spam in #{message.channel.name}.")
                    return
                except Exception as e:
                    log.error(f"Failed to execute repeat spam protection: {e}")

        # 4. ZALGO / INVISIBLE CHARACTER FILTER
        if cfg.zalgo_filter_enabled and message.content:
            if ZALGO_REGEX.search(message.content):
                try:
                    # Check bot has Manage Messages before attempting to act
                    bot_member = message.guild.me if message.guild else None
                    ch_perms = message.channel.permissions_for(bot_member) if bot_member else None
                    if ch_perms and not ch_perms.manage_messages:
                        log.warning(
                            f"Zalgo filter triggered in #{message.channel.name} but bot lacks "
                            f"Manage Messages — grant that permission to enable auto-deletion."
                        )
                    else:
                        await message.delete()
                        await message.channel.send(
                            f"⚠️ {message.author.mention}, zero-width or Zalgo characters are not allowed.",
                            delete_after=6
                        )
                        log.info(f"AutoMod Zalgo Filter: Deleted message from {message.author}")
                except discord.Forbidden:
                    log.warning(
                        f"Zalgo filter: missing Manage Messages permission in #{message.channel.name}. "
                        f"Go to Server Settings → Roles → {message.guild.me.top_role.name} → "
                        f"enable Manage Messages, or raise the bot role above other roles."
                    )
                except Exception as e:
                    log.error(f"Failed to execute Zalgo filter: {e}")

    # ── Slash Commands ─────────────────────────────────────────

    automod_group = discord.SlashCommandGroup(
        "automod",
        "Configure automated spam filters and warning escalation.",
        default_member_permissions=discord.Permissions(administrator=True),
    )

    @automod_group.command(name="status", description="View active AutoMod spam filters and escalation rules.")
    async def automod_status(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        if not any(r.name in {"The Godfather", "The Underboss", "The Consigliere", "Architect", "Lawyer", "Enforcer", "Soldier", "Associate", "Prospect", "Dot"} for r in ctx.author.roles):
            await ctx.respond("❌ Command restricted to staff.", ephemeral=True)
            return

        cfg = await self._get_automod_config(ctx.guild.id)

        mentions_str = f"`{cfg.mention_limit}+ mentions`" if cfg.mention_limit > 0 else "🔴 Disabled"
        caps_str = f"`>{cfg.caps_percentage}% uppercase`" if cfg.caps_percentage > 0 else "🔴 Disabled"
        repeat_str = f"`{cfg.repeat_spam_limit}+ identical msgs in 10s`" if cfg.repeat_spam_limit > 0 else "🔴 Disabled"
        zalgo_str = "🟢 Enabled" if cfg.zalgo_filter_enabled else "🔴 Disabled"
        escalation_str = "🟢 Enabled (3w=1h, 5w=24h, 7w=Kick, 10w=Ban)" if cfg.warn_escalation_enabled else "🔴 Disabled"

        embed = discord.Embed(
            title="🛡️  AUTOMOD & SPAM DEFENSE CONTROL CENTER",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Mention Spam Filter", value=mentions_str, inline=True)
        embed.add_field(name="Caps Spam Filter", value=caps_str, inline=True)
        embed.add_field(name="Repeat Spam Filter", value=repeat_str, inline=True)
        embed.add_field(name="Zalgo / Unicode Noise", value=zalgo_str, inline=True)
        embed.add_field(name="Warn Escalation Matrix", value=escalation_str, inline=False)

        embed.set_footer(text="The Richmen's Estate · AutoMod Engine")
        await ctx.respond(embed=embed, ephemeral=True)

    @automod_group.command(name="config", description="Configure AutoMod filter thresholds and toggles.")
    async def automod_config(
        self,
        ctx: discord.ApplicationContext,
        mention_limit: discord.Option(int, "Max allowed mentions in single msg (0 to disable)", min_value=0, max_value=20, required=True),
        caps_percentage: discord.Option(int, "Max allowed CAPS percentage (0 to disable, e.g. 70)", min_value=0, max_value=100, required=True),
        repeat_spam_limit: discord.Option(int, "Max identical messages in 10s (0 to disable, e.g. 3)", min_value=0, max_value=10, required=True),
        enable_zalgo_filter: discord.Option(bool, "Enable Zalgo / Zero-width character filter", required=True),
        enable_warn_escalation: discord.Option(bool, "Enable automated warning escalation matrix", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            res = await session.execute(
                select(AutoModConfig).where(AutoModConfig.guild_id == ctx.guild.id)
            )
            cfg = res.scalar_one_or_none()
            if not cfg:
                cfg = AutoModConfig(guild_id=ctx.guild.id)
                session.add(cfg)

            cfg.mention_limit = mention_limit
            cfg.caps_percentage = caps_percentage
            cfg.repeat_spam_limit = repeat_spam_limit
            cfg.zalgo_filter_enabled = enable_zalgo_filter
            cfg.warn_escalation_enabled = enable_warn_escalation
            await session.commit()

        embed = discord.Embed(
            title="✅ AutoMod Settings Updated",
            description=(
                f"• **Mention Limit:** `{mention_limit}`\n"
                f"• **Caps Threshold:** `{caps_percentage}%`\n"
                f"• **Repeat Limit:** `{repeat_spam_limit}`\n"
                f"• **Zalgo Filter:** `{enable_zalgo_filter}`\n"
                f"• **Warn Escalation:** `{enable_warn_escalation}`"
            ),
            colour=0x2ECC71,
        )
        await ctx.respond(embed=embed, ephemeral=True)



    # ── /modstats Command ──────────────────────────────────────

    @discord.slash_command(
        name="modstats",
        description="View staff moderation activity metrics and leaderboard. Staff only.",
        default_member_permissions=discord.Permissions(manage_messages=True),
    )
    async def modstats(
        self,
        ctx: discord.ApplicationContext,
        staff_member: discord.Option(discord.Member, "Specific staff member to inspect (optional)", required=False, default=None),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = staff_member or ctx.author

        async with await get_session() as session:
            # Query target staff counts
            warn_res = await session.execute(
                select(func.count()).select_from(Warning).where(Warning.moderator_id == target.id)
            )
            warns_count = warn_res.scalar() or 0

            # /tempban saves a "ban" with a duration, a permanent ban has none
            is_temp_ban = (ModerationAction.action == "ban") & ModerationAction.duration.is_not(None)
            mod_res = await session.execute(
                select(ModerationAction.action, func.count())
                .where(ModerationAction.moderator_id == target.id, ~is_temp_ban)
                .group_by(ModerationAction.action)
            )
            mod_counts = {action: count for action, count in mod_res.all()}

            tb_res = await session.execute(
                select(func.count()).select_from(ModerationAction).where(ModerationAction.moderator_id == target.id, is_temp_ban)
            )
            tempban_count = tb_res.scalar() or 0

            tkt_res = await session.execute(
                select(func.count()).select_from(TicketRecord).where(TicketRecord.closed_by_id == target.id)
            )
            tickets_count = tkt_res.scalar() or 0

        embed = discord.Embed(
            title=f"📊  STAFF MODERATION METRICS — {target.display_name}",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        if target.display_avatar:
            embed.set_thumbnail(url=target.display_avatar.url)

        embed.add_field(name="⚠️ Warnings Issued", value=f"**`{warns_count}`**", inline=True)
        embed.add_field(name="🔇 Mutes / Timeouts", value=f"**`{mod_counts.get('mute', 0)}`**", inline=True)
        embed.add_field(name="👢 Kicks Executed", value=f"**`{mod_counts.get('kick', 0)}`**", inline=True)
        embed.add_field(name="🔨 Permanent Bans", value=f"**`{mod_counts.get('ban', 0)}`**", inline=True)
        embed.add_field(name="⏱️ TempBans Issued", value=f"**`{tempban_count}`**", inline=True)
        embed.add_field(name="🎫 Tickets Resolved", value=f"**`{tickets_count}`**", inline=True)

        embed.set_footer(text="The Richmen's Estate · Staff Metrics")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── /shadowmute & /unshadowmute Commands ───────────────────

    @staticmethod
    def _may_isolate(ctx: discord.ApplicationContext) -> bool:
        return ctx.author.id == ctx.guild.owner_id or any(r.name in ISOLATION_ROLES for r in ctx.author.roles)

    @discord.slash_command(
        name="shadowmute",
        description="Isolate a member from public text channels for private staff review. Staff only.",
        default_member_permissions=discord.Permissions(manage_roles=True),
    )
    async def shadowmute(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to isolate", required=True),
        reason: discord.Option(str, "Reason for isolation", required=False, default="Shadowmute isolation", max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not self._may_isolate(ctx):
            await ctx.respond("❌ Command restricted to staff.", ephemeral=True)
            return
        if await deny_if_outranked(ctx, member, "shadowmute"):
            return

        # 1. Timeout member in Discord
        try:
            await member.timeout_for(timedelta(days=1), reason=f"Shadowmute by {ctx.author}: {reason}")
        except Exception as e:
            log.warning(f"Could not timeout member during shadowmute: {e}")

        # 2. Create or fetch isolation channel
        cat = discord.utils.find(lambda c: "records room" in c.name.lower() or "staff" in c.name.lower(), ctx.guild.categories)
        iso_name = f"shadowmute-{member.name}".lower()
        iso_ch = discord.utils.get(ctx.guild.text_channels, name=iso_name)

        if not iso_ch:
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(read_messages=False),
                member: discord.PermissionOverwrite(read_messages=True, send_messages=True),
                ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            }
            # Give staff roles read access
            for r in ctx.guild.roles:
                if r.name in ISOLATION_ROLES:
                    overwrites[r] = discord.PermissionOverwrite(read_messages=True, send_messages=True)

            try:
                iso_ch = await ctx.guild.create_text_channel(
                    name=iso_name,
                    category=cat,
                    overwrites=overwrites,
                    topic=f"🔒 Private isolation room for {member.display_name}. Reason: {reason}",
                    reason=f"Shadowmute isolation for {member}"
                )
            except Exception as e:
                await ctx.respond(errors.report("Command Failed  : /shadowmute could not create the isolation channel", e).text, ephemeral=True)
                return

        embed = discord.Embed(
            title="🔒  MEMBER ISOLATION ACTIVATED",
            description=(
                f"**Member:** {member.mention} (`{member.id}`)\n"
                f"**Reason:** {reason}\n"
                f"**Isolation Channel:** {iso_ch.mention}\n\n"
                "The member has been timed out in public channels and moved into private staff review."
            ),
            colour=0xE67E22,
            timestamp=datetime.utcnow(),
        )
        await ctx.respond(embed=embed, ephemeral=True)

        # Notify isolation channel
        iso_embed = discord.Embed(
            title="🔒  SHADOWMUTE STAFF REVIEW",
            description=(
                f"Hello {member.mention},\n\n"
                f"You have been temporarily isolated from public server channels by staff.\n"
                f"**Reason:** {reason}\n\n"
                "Please remain in this channel while staff reviews your situation."
            ),
            colour=0xE67E22,
        )
        await iso_ch.send(content=member.mention, embed=iso_embed)

    @discord.slash_command(
        name="unshadowmute",
        description="Lift shadowmute isolation and restore member permissions. Staff only.",
        default_member_permissions=discord.Permissions(manage_roles=True),
    )
    async def unshadowmute(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to un-isolate", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not self._may_isolate(ctx):
            await ctx.respond("❌ Command restricted to staff.", ephemeral=True)
            return

        try:
            await member.remove_timeout(reason=f"Unshadowmute by {ctx.author}")
        except Exception:
            pass

        iso_name = f"shadowmute-{member.name}".lower()
        iso_ch = discord.utils.get(ctx.guild.text_channels, name=iso_name)
        if iso_ch:
            try:
                await iso_ch.delete(reason=f"Shadowmute lifted by {ctx.author}")
            except Exception as e:
                log.warning(f"Could not delete isolation channel {iso_ch.name}: {e}")

        await ctx.respond(f"✅ Shadowmute lifted for {member.mention}. Standard permissions restored.", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(AutoModCog(bot))
