# ============================================================
#  THE ARCHITECT BOT — cogs/moderation.py
#  Full moderation system for The Richmen's Estate
#
#  Warning Escalation:
#  Strike 1 — Warning logged, member DM'd
#  Strike 2 — Warning + 1 hour timeout
#  Strike 3 — Warning + 24 hour timeout
#  Strike 4 — Kick (can rejoin)
#  Strike 5 — Permanent ban
#
#  Commands respect the full staff hierarchy:
#  Prospect/Associate — warn only
#  Soldier            — warn, timeout (1h max)
#  Enforcer           — warn, timeout (24h max), kick
#  Lawyer/Consigliere — warn, timeout, kick, ban, unban, clear warnings
#  Underboss/Godfather — full control
# ============================================================

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import discord
import config
from config import Channels, Roles
from discord.ext import commands, tasks
from sqlalchemy import select, func, update
from database.db import get_session
from database.models import AutoModConfig, ModerationAction, TempBanRecord, Warning
from utils.checks import deny_if_outranked
from utils.durations import parse_duration
from utils.embeds import mod_action as mod_embed, server_log, permission_denied_embed

log = logging.getLogger("architect")

# ── Channels ──────────────────────────────────────────────────
CH_INCIDENT_LOGS    = Channels.INCIDENT_LOGS
CH_REPORTS_INBOX    = Channels.REPORTS_INBOX
CH_CONCIERGE_LOGS   = Channels.CONCIERGE_LOGS
CH_ESTATE_ANALYTICS = Channels.ESTATE_ANALYTICS

# ── Staff Role IDs & Name Mappings ────────────────────────────
ROLE_GODFATHER    = Roles.GODFATHER
ROLE_UNDERBOSS    = Roles.UNDERBOSS
ROLE_CONSIGLIERE  = Roles.CONSIGLIERE
ROLE_LAWYER       = Roles.LAWYER
ROLE_ENFORCER     = Roles.ENFORCER
ROLE_SOLDIER      = Roles.SOLDIER
ROLE_ASSOCIATE    = Roles.ASSOCIATE
ROLE_PROSPECT     = Roles.PROSPECT

STAFF_ROLE_NAMES_MAP = {
    ROLE_GODFATHER: {"the godfather", "godfather"},
    ROLE_UNDERBOSS: {"the underboss", "underboss"},
    ROLE_CONSIGLIERE: {"the consigliere", "consigliere"},
    ROLE_LAWYER: {"the lawyer", "lawyer"},
    ROLE_ENFORCER: {"the enforcer", "enforcer"},
    ROLE_SOLDIER: {"the soldier", "soldier"},
    ROLE_ASSOCIATE: {"the associate", "associate"},
    ROLE_PROSPECT: {"the prospect", "prospect"},
}

# ── Role Hierarchy Sets ───────────────────────────────────────
FULL_ADMIN    = {ROLE_GODFATHER, ROLE_UNDERBOSS}
SENIOR_ADMIN  = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE}
ADMIN         = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER}
SENIOR_MOD    = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER, ROLE_ENFORCER}
MOD           = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER, ROLE_ENFORCER, ROLE_SOLDIER}
JUNIOR_MOD    = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER, ROLE_ENFORCER, ROLE_SOLDIER, ROLE_ASSOCIATE}
ALL_STAFF     = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER, ROLE_ENFORCER, ROLE_SOLDIER, ROLE_ASSOCIATE, ROLE_PROSPECT}


def has_any(member: discord.Member, role_set: set) -> bool:
    if not isinstance(member, discord.Member):
        return False
    # Server owner or administrator automatically holds all staff permissions
    if getattr(member, "guild_permissions", None) and member.guild_permissions.administrator:
        return True
    if getattr(member, "guild", None) and member.guild.owner_id == member.id:
        return True

    # 1. Match by role ID (filtering out 0 / None)
    valid_ids = {rid for rid in role_set if rid}
    if valid_ids and any(r.id in valid_ids for r in member.roles):
        return True

    # 2. Fallback: match by role name
    allowed_names = set()
    for rid in role_set:
        if rid in STAFF_ROLE_NAMES_MAP:
            allowed_names.update(STAFF_ROLE_NAMES_MAP[rid])

    if allowed_names and any(r.name.strip().lower() in allowed_names for r in member.roles):
        return True

    return False


def top_staff_role(member: discord.Member) -> str:
    order = [
        (ROLE_GODFATHER,   "The Godfather"),
        (ROLE_UNDERBOSS,   "The Underboss"),
        (ROLE_CONSIGLIERE, "The Consigliere"),
        (ROLE_LAWYER,      "The Lawyer"),
        (ROLE_ENFORCER,    "The Enforcer"),
        (ROLE_SOLDIER,     "The Soldier"),
        (ROLE_ASSOCIATE,   "The Associate"),
        (ROLE_PROSPECT,    "The Prospect"),
    ]
    member_ids = {r.id for r in member.roles if r.id}
    member_names = {r.name.strip().lower() for r in member.roles}
    for role_id, name in order:
        if (role_id and role_id in member_ids) or name.lower() in member_names:
            return name
    return "Member"


async def send_punishment_dm(
    member: discord.Member | discord.User,
    guild: discord.Guild,
    action: str,
    reason: str,
    duration: str | None = None,
    extra_details: str | None = None,
    bot: discord.Bot | discord.Client | None = None,
) -> tuple[bool, str]:
    """
    Sends a formal luxury disciplinary DM to the member before/after punishment is executed.
    If the member was kicked/banned directly and removed from the primary guild, checks all
    other servers the bot shares with the user (e.g. Appeals server or secondary hubs)
    to guarantee delivery.
    Returns (dm_sent, dm_delivery_note).
    """
    now_ts = int(datetime.now(timezone.utc).timestamp())
    
    appeals_line = ""
    if getattr(config, "APPEALS_SERVER_INVITE", None):
        appeals_line = f"• **Appeals Gateway:** [Click here to join the Appeals Server]({config.APPEALS_SERVER_INVITE})\n"

    desc = (
        f"A formal disciplinary decree has been issued regarding your residency in **{guild.name}**.\n\n"
        f"• **Action Taken:** `{action.upper()}` ⚖️\n"
        f"• **Stated Reason:** {reason}\n"
        + (f"• **Duration:** {duration}\n" if duration else "")
        + (f"• **Notice:** {extra_details}\n" if extra_details else "")
        + appeals_line
        + f"• **Issued At:** <t:{now_ts}:F>\n\n"
        "📜 *Please refer to the Estate Constitution in the directory for estate conduct bylaws and governance standards.*"
    )

    embed = discord.Embed(
        title="🏛️ Notice of Disciplinary Action — The Richmen's Estate",
        description=desc,
        colour=0xE74C3C,
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Formal Governance Dispatch", icon_url=guild.icon.url if guild.icon else None)

    user_id = member.id
    target: discord.Member | discord.User = member
    mutual_server_name: str | None = None

    # Step 1: Detect if user is in any other mutual guild that Franklin shares
    if bot and hasattr(bot, "guilds"):
        for other_guild in bot.guilds:
            if other_guild.id != guild.id:
                m = other_guild.get_member(user_id)
                if not m:
                    try:
                        m = await other_guild.fetch_member(user_id)
                    except Exception:
                        m = None
                if m:
                    target = m
                    mutual_server_name = other_guild.name
                    break

        # If target is still a Member object of the guild they just departed from, fetch the global User
        if isinstance(target, discord.Member) and target.guild.id == guild.id:
            global_user = bot.get_user(user_id)
            if not global_user:
                try:
                    global_user = await bot.fetch_user(user_id)
                except Exception:
                    pass
            if global_user:
                target = global_user

    try:
        await target.send(embed=embed)
        if mutual_server_name:
            note = f"📨 DM notification delivered to user (via mutual server presence in **{mutual_server_name}**)."
            log.info(f"📨 Successfully delivered {action} DM to {member} ({member.id}) via mutual server '{mutual_server_name}'")
        else:
            note = "📨 DM notification delivered to user."
            log.info(f"📨 Successfully delivered {action} DM to {member} ({member.id})")
        return True, note

    except discord.Forbidden as e:
        code = getattr(e, "code", None)
        # Fallback: if Error 50278 (no mutual guilds), scan and fetch member across any other shared servers
        if code == 50278 and bot and hasattr(bot, "guilds"):
            for other_guild in bot.guilds:
                if other_guild.id != guild.id:
                    try:
                        other_m = await other_guild.fetch_member(user_id)
                        if other_m:
                            await other_m.send(embed=embed)
                            note = f"📨 DM notification delivered to user (via mutual server presence in **{other_guild.name}**)."
                            log.info(f"📨 Successfully delivered {action} DM to {member} ({member.id}) via fallback mutual server '{other_guild.name}'")
                            return True, note
                    except Exception:
                        continue

        if code == 50278:
            note = "⚠️ Blocked by Discord Privacy (User has no other mutual server with Franklin after native removal — add Franklin to an appeals server to maintain DM delivery)."
            log.warning(f"⚠️ Could not DM {member} ({member.id}) for {action} — user no longer shares a mutual guild with bot (Discord Error 50278).")
        elif code == 50007:
            note = "⚠️ Blocked by Discord Privacy (User has direct messages disabled in privacy settings or blocked the bot)."
            log.warning(f"⚠️ Could not DM {member} ({member.id}) for {action} — direct messages cannot be delivered (Discord Error 50007 / Privacy settings).")
        else:
            note = f"⚠️ Blocked by Discord Privacy (Forbidden Error {code})."
            log.warning(f"⚠️ Could not DM {member} ({member.id}) for {action} — user has direct messages disabled or blocked (Code {code}).")
        return False, note

    except discord.HTTPException as e:
        note = f"⚠️ Discord HTTP exception ({e.status})."
        log.warning(f"⚠️ Discord HTTP exception while DMing {member} ({member.id}) for {action}: {e}")
        return False, note

    except Exception as e:
        note = f"⚠️ Failed sending DM ({e})."
        log.warning(f"⚠️ Failed sending {action} DM to {member} ({member.id}): {e}")
        return False, note


# ── Saving Actions ────────────────────────────────────────────

async def save_action(
    guild_id: int, user_id: int, moderator_id: int, action: str, reason: str, duration: str | None = None
) -> None:
    """Add one line to a member's history. The Discord action already happened, so a failure is only logged."""
    try:
        async with await get_session() as session:
            session.add(ModerationAction(
                guild_id=guild_id,
                user_id=user_id,
                moderator_id=moderator_id,
                action=action,
                reason=reason,
                duration=duration,
                created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                active=True,
            ))
            await session.commit()
    except Exception as db_err:
        log.error(f"Failed to record {action} of user {user_id} to DB: {db_err}")


# In-memory unban timers, used only for temporary bans that could not be saved: {user_id: task}
_unban_timers: dict[int, asyncio.Task] = {}


def _end_temp_bans(guild_id: int, user_id: int):
    return (
        update(TempBanRecord)
        .where(TempBanRecord.guild_id == guild_id, TempBanRecord.user_id == user_id, TempBanRecord.active.is_(True))
        .values(active=False)
    )


async def clear_temp_bans(guild_id: int, user_id: int) -> None:
    """Forget a member's temporary bans, so an old timer cannot lift a newer ban."""
    if timer := _unban_timers.pop(user_id, None):
        timer.cancel()
    try:
        async with await get_session() as session:
            await session.execute(_end_temp_bans(guild_id, user_id))
            await session.commit()
    except Exception as db_err:
        log.error(f"Failed to end the saved temp-bans of user {user_id}: {db_err}")


# ── Warning Escalation ────────────────────────────────────────

async def apply_escalation(
    member: discord.Member,
    moderator: discord.Member,
    strike: int,
    reason: str,
    guild: discord.Guild,
) -> str:
    """
    Apply automatic punishment based on warning strike count.
    3 Strikes: 1 Hour Timeout
    5 Strikes: 24 Hour Timeout
    7 Strikes: Server Kick
    10+ Strikes: Server Ban
    """
    action_taken = "Warning logged."
    # The audit log listeners skip everything Franklin does himself, so these are saved here and only here.
    saved = None

    try:
        async with await get_session() as session:
            enabled = await session.scalar(select(AutoModConfig.warn_escalation_enabled).where(AutoModConfig.guild_id == guild.id))
    except Exception as e:
        log.error(f"Could not read the escalation setting, using the default (on): {e}")
        enabled = None
    if enabled is False:
        return "Warning logged. (Automatic punishments are switched off)"

    if strike == 3:
        until = datetime.now(timezone.utc) + timedelta(hours=1)
        try:
            await member.timeout(until, reason=f"Strike 3 auto-timeout | {reason}")
            action_taken = "Auto-timeout applied for 1 hour (Strike 3)."
            saved = ("mute", f"Strike 3 auto-timeout | {reason}", "1h")
        except discord.HTTPException:
            action_taken = "Warning logged. (Could not apply timeout — check permissions)"

    elif strike == 5:
        until = datetime.now(timezone.utc) + timedelta(hours=24)
        try:
            await member.timeout(until, reason=f"Strike 5 auto-timeout | {reason}")
            action_taken = "Auto-timeout applied for 24 hours (Strike 5)."
            saved = ("mute", f"Strike 5 auto-timeout | {reason}", "24h")
        except discord.HTTPException:
            action_taken = "Warning logged. (Could not apply timeout — check permissions)"

    elif strike == 7:
        try:
            await member.send(
                embed=discord.Embed(
                    title="⚠️ You have been kicked from The Richmen's Estate.",
                    description=f"**Reason:** Strike 7 Escalation | {reason}\nYou may rejoin with a valid invite link.",
                    colour=0xE74C3C,
                )
            )
        except discord.HTTPException:
            pass
        try:
            await member.kick(reason=f"Strike 7 auto-kick | {reason}")
            action_taken = "Auto-kick applied (Strike 7). Member may rejoin."
            saved = ("kick", f"Strike 7 auto-kick | {reason}")
        except discord.HTTPException:
            action_taken = "Warning logged. (Could not kick — check permissions)"

    elif strike >= 10:
        try:
            await member.send(
                embed=discord.Embed(
                    title="⛔ You have been permanently banned from The Richmen's Estate.",
                    description=f"**Reason:** Strike 10 Escalation | {reason}\nThis action is permanent.",
                    colour=0xE74C3C,
                )
            )
        except discord.HTTPException:
            pass
        try:
            await member.ban(reason=f"Strike 10 auto-ban | {reason}", delete_message_seconds=86400)
            action_taken = "Permanent ban applied (Strike 10)."
            saved = ("ban", f"Strike 10 auto-ban | {reason}")
            await clear_temp_bans(guild.id, member.id)
        except discord.HTTPException:
            action_taken = "Warning logged. (Could not ban — check permissions)"

    if saved:
        await save_action(guild.id, member.id, moderator.id, *saved)
    return action_taken


# ── Log Helper ────────────────────────────────────────────────

async def post_to_incident_log(guild: discord.Guild, embed: discord.Embed) -> None:
    channel = config.get_incident_log_channel(guild)
    if channel:
        try:
            await channel.send(embed=embed)
        except discord.HTTPException as e:
            log.error(f"Failed to post to incident-logs #{channel.name}: {e}")
    else:
        log.warning(f"Could not locate an incident-logs text channel in '{getattr(guild, 'name', 'Guild')}' to post moderation embed.")


# ── Cog ───────────────────────────────────────────────────────

class ModerationCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._handled_actions: dict[tuple[int, str], float] = {}
        if not self.census_topic_loop.is_running():
            self.census_topic_loop.start()

    def cog_unload(self) -> None:
        self.census_topic_loop.cancel()

    def _is_already_handled(self, user_id: int, action: str) -> bool:
        now = datetime.now(timezone.utc).timestamp()
        # Evict entries older than 600s
        self._handled_actions = {k: ts for k, ts in self._handled_actions.items() if now - ts < 600}
        return (user_id, action) in self._handled_actions

    def _mark_handled(self, user_id: int, action: str) -> None:
        now = datetime.now(timezone.utc).timestamp()
        self._handled_actions[(user_id, action)] = now

    @tasks.loop(minutes=15)
    async def census_topic_loop(self) -> None:
        """Periodic census synchronization for #estate-analytics topic every 15 minutes to respect Discord rate limits."""
        try:
            guild = self.bot.get_guild(config.GUILD_ID)
            if not guild:
                return
            channel = guild.get_channel(CH_ESTATE_ANALYTICS)
            if not channel:
                return
            bots = sum(1 for m in guild.members if m.bot)
            humans = guild.member_count - bots
            total = guild.member_count
            new_topic = f"📊 Estate Population: {humans} Members | {bots} Bots | {total} Total"
            if channel.topic != new_topic:
                await channel.edit(topic=new_topic, reason="Automated: 15-minute census sync")
        except Exception as e:
            log.debug(f"Notice in census topic loop: {e}")

    @census_topic_loop.before_loop
    async def before_census_topic_loop(self) -> None:
        await self.bot.wait_until_ready()

    # ── /warn ─────────────────────────────────────────────────

    @discord.slash_command(
        name="warn",
        description="Issue a warning to a member.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    async def warn(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to warn", required=True),
        reason: discord.Option(str, "Reason for the warning", required=True, max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ALL_STAFF):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /warn on {member} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Staff permission required")
            embed = permission_denied_embed(
                command_name="warn",
                required_rank="The Prospect or above (All Staff)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer", "The Soldier", "The Associate", "The Prospect"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        if member.bot:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /warn by @{ctx.author} — Cannot warn a bot ({member})")
            await ctx.respond("❌ You cannot warn a bot.", ephemeral=True)
            return

        if member.id == ctx.author.id:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /warn by @{ctx.author} — Cannot warn self")
            await ctx.respond("❌ You cannot warn yourself.", ephemeral=True)
            return

        if await deny_if_outranked(ctx, member, "warn"):
            log.warning(f"🚫 [DENIED] /warn on {member} by @{ctx.author} — Target has equal or higher role")
            return

        async with await get_session() as session:
            # Save warning to DB
            warning = Warning(
                guild_id=ctx.guild.id,
                user_id=member.id,
                moderator_id=ctx.author.id,
                reason=reason,
                created_at=datetime.utcnow(),
            )
            session.add(warning)
            await session.commit()

            # Count total warnings
            result = await session.execute(
                select(func.count()).where(
                    Warning.guild_id == ctx.guild.id,
                    Warning.user_id == member.id,
                )
            )
            strike = result.scalar()

        # Apply escalation
        action_taken = await apply_escalation(member, ctx.author, strike, reason, ctx.guild)

        # DM the member (strikes 1 only — higher strikes get their own DMs)
        if strike == 1:
            try:
                dm_embed = discord.Embed(
                    title="⚠️  Warning Received — The Richmen's Estate",
                    description=(
                        f"**Reason:** {reason}\n"
                        f"**Strike:** {strike} of 5\n"
                        f"**Issued by:** {top_staff_role(ctx.author)}\n\n"
                        "Please review the rules in 📜・the-constitution.\n"
                        "Further violations will result in escalating consequences."
                    ),
                    colour=0xF39C12,
                )
                dm_embed.set_footer(text="The Richmen's · Est. 2024")
                await member.send(embed=dm_embed)
            except discord.Forbidden:
                pass

        # Log to incident-logs
        log_embed = mod_embed(
            action="warn",
            target=member,
            moderator=ctx.author,
            reason=reason,
        )
        log_embed.add_field(name="Strike", value=f"{strike} of 5", inline=True)
        log_embed.add_field(name="Auto Action", value=action_taken, inline=True)
        await post_to_incident_log(ctx.guild, log_embed)

        await ctx.respond(
            f"✅ **{member.display_name}** warned. Strike **{strike}/5**. {action_taken}",
            ephemeral=True,
        )
        log.info(f"🔨 [MODERATION] {ctx.author} warned {member} (strike {strike}/5) — {reason}")

    # ── /warnings ─────────────────────────────────────────────

    @discord.slash_command(
        name="warnings",
        description="View all warnings for a member.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    async def warnings(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to check", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ALL_STAFF):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /warnings on {member} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Staff only")
            embed = permission_denied_embed(
                command_name="warnings",
                required_rank="The Prospect or above (All Staff)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer", "The Soldier", "The Associate", "The Prospect"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        async with await get_session() as session:
            result = await session.execute(
                select(Warning).where(
                    Warning.guild_id == ctx.guild.id,
                    Warning.user_id == member.id,
                ).order_by(Warning.created_at.asc())
            )
            warns = result.scalars().all()

        if not warns:
            await ctx.respond(f"✅ **{member.display_name}** has no warnings.", ephemeral=True)
            log.info(f"✅ [ACTION] {ctx.author} checked warnings for {member} (0 warnings)")
            return

        embed = discord.Embed(
            title=f"⚠️  Warnings — {member.display_name}",
            colour=0xF39C12,
        )
        for i, w in enumerate(warns, 1):
            mod = ctx.guild.get_member(w.moderator_id)
            mod_name = mod.display_name if mod else f"Unknown ({w.moderator_id})"
            embed.add_field(
                name=f"Strike {i} — {w.created_at.strftime('%Y-%m-%d')}",
                value=f"**Reason:** {w.reason}\n**By:** {mod_name}",
                inline=False,
            )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)
        log.info(f"✅ [ACTION] {ctx.author} checked warnings for {member} ({len(warns)} warning(s))")

    # ── /clearwarnings ────────────────────────────────────────

    @discord.slash_command(
        name="clearwarnings",
        description="Clear all warnings for a member. Consigliere+ only.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    async def clearwarnings(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to clear", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, SENIOR_ADMIN):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /clearwarnings on {member} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Consigliere or above only")
            embed = permission_denied_embed(
                command_name="clearwarnings",
                required_rank="The Consigliere or above (Senior Command)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        async with await get_session() as session:
            result = await session.execute(
                select(Warning).where(
                    Warning.guild_id == ctx.guild.id,
                    Warning.user_id == member.id,
                )
            )
            warns = result.scalars().all()
            count = len(warns)
            for w in warns:
                await session.delete(w)
            await session.commit()

        log_embed = server_log(
            "Warnings Cleared",
            f"**{member.mention}**'s {count} warning(s) cleared by {ctx.author.mention}.",
            0x2ECC71,
        )
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ Cleared **{count}** warning(s) for **{member.display_name}**.", ephemeral=True)
        log.info(f"🔨 [MODERATION] {ctx.author} cleared {count} warning(s) for {member}")

    # ── /timeout ──────────────────────────────────────────────

    @discord.slash_command(
        name="timeout",
        description="Timeout a member.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    async def timeout(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to timeout", required=True),
        duration: discord.Option(str, "Duration: 10m, 1h, 12h, 24h", required=True, max_length=16),
        reason: discord.Option(str, "Reason", required=True, max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, MOD):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /timeout on {member} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Soldier or above only")
            embed = permission_denied_embed(
                command_name="timeout",
                required_rank="The Soldier or above (Moderator)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer", "The Soldier"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        delta = parse_duration(duration, "mhd", timedelta(days=28))  # 28 days is Discord's limit
        if not delta:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /timeout by @{ctx.author} — Invalid duration")
            await ctx.respond("❌ Invalid duration. Use `10m`, `1h`, `12h` or `7d`, up to 28 days.", ephemeral=True)
            return

        # Soldiers capped at 1 hour
        if has_any(ctx.author, {ROLE_SOLDIER}) and not has_any(ctx.author, SENIOR_MOD):
            if delta > timedelta(hours=1):
                ctx.action_denied = True
                log.warning(f"🚫 [DENIED] /timeout on {member} by @{ctx.author} — Soldiers can only timeout up to 1 hour")
                embed = permission_denied_embed(
                    command_name="timeout",
                    required_rank="The Enforcer or above (for timeouts > 1 hour)",
                    member=ctx.author,
                    eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer"],
                    extra_details="Soldiers are restricted to timeouts of up to 1 hour maximum.",
                )
                await ctx.respond(embed=embed, ephemeral=True)
                return

        # Enforcers capped at 24 hours
        if has_any(ctx.author, {ROLE_ENFORCER}) and not has_any(ctx.author, ADMIN):
            if delta > timedelta(hours=24):
                ctx.action_denied = True
                log.warning(f"🚫 [DENIED] /timeout on {member} by @{ctx.author} — Enforcers can only timeout up to 24 hours")
                embed = permission_denied_embed(
                    command_name="timeout",
                    required_rank="The Lawyer or above (for timeouts > 24 hours)",
                    member=ctx.author,
                    eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer"],
                    extra_details="Enforcers are restricted to timeouts of up to 24 hours maximum.",
                )
                await ctx.respond(embed=embed, ephemeral=True)
                return

        if member.id == ctx.author.id:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /timeout by @{ctx.author} — Cannot timeout self")
            await ctx.respond("❌ You cannot timeout yourself.", ephemeral=True)
            return

        if member.top_role >= ctx.author.top_role and ctx.author.id != ctx.guild.owner_id:
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /timeout on {member} by @{ctx.author} — Target has equal or higher role")
            embed = permission_denied_embed(
                command_name="timeout",
                required_rank=f"Superior Role to {member.top_role.name}",
                member=ctx.author,
                extra_details=f"You cannot timeout {member.mention} because their role ({member.top_role.name}) is equal to or higher than yours ({ctx.author.top_role.name}).",
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        until = datetime.now(timezone.utc) + delta

        # Send DM before timeout
        dm_sent, dm_note = await send_punishment_dm(
            member=member,
            guild=ctx.guild,
            action="Timeout",
            reason=reason,
            duration=duration,
            extra_details=f"Your voice & chat permissions will be restored <t:{int(until.timestamp())}:R>.",
            bot=self.bot,
        )

        try:
            await member.timeout(until, reason=reason)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"❌ [FAILED] /timeout on {member} by @{ctx.author} — Bot lacks Discord timeout permissions")
            await ctx.respond("❌ Missing permissions to timeout this member.", ephemeral=True)
            return

        await save_action(ctx.guild.id, member.id, ctx.author.id, "mute", reason, duration)

        log_embed = mod_embed("mute", member, ctx.author, reason, duration)
        log_embed.add_field(name="DM Delivery", value=dm_note, inline=True)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{member.display_name}** timed out for **{duration}**.\n*{dm_note}*", ephemeral=True)
        log.info(f"🔨 [MODERATION] {ctx.author} timed out {member} for {duration} — {reason} [{dm_note}]")

    # ── /untimeout ────────────────────────────────────────────

    @discord.slash_command(
        name="untimeout",
        description="Remove a timeout from a member.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    async def untimeout(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to un-timeout", required=True),
        reason: discord.Option(str, "Reason", required=False, default="No reason provided", max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, MOD):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /untimeout on {member} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Soldier or above only")
            embed = permission_denied_embed(
                command_name="untimeout",
                required_rank="The Soldier or above (Moderator)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer", "The Soldier"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        try:
            await member.timeout(None, reason=reason)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"❌ [FAILED] /untimeout on {member} by @{ctx.author} — Bot lacks Discord permissions")
            await ctx.respond("❌ Missing permissions.", ephemeral=True)
            return

        try:
            async with await get_session() as session:
                await session.execute(
                    update(ModerationAction)
                    .where(
                        ModerationAction.guild_id == ctx.guild.id,
                        ModerationAction.user_id == member.id,
                        ModerationAction.action == "mute",
                        ModerationAction.active.is_(True),
                    )
                    .values(active=False)
                )
                await session.commit()
        except Exception as db_err:
            log.error(f"Failed to end the saved timeouts of user {member.id}: {db_err}")

        log_embed = mod_embed("unmute", member, ctx.author, reason)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ Timeout removed from **{member.display_name}**.", ephemeral=True)
        log.info(f"🔨 [MODERATION] {ctx.author} removed timeout from {member} — {reason}")

    # ── /kick ─────────────────────────────────────────────────

    @discord.slash_command(
        name="kick",
        description="Kick a member from the server. Enforcer+ only.",
        default_member_permissions=discord.Permissions(kick_members=True),
    )
    async def kick(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to kick", required=True),
        reason: discord.Option(str, "Reason", required=True, max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, SENIOR_MOD):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /kick on {member} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Enforcer or above only")
            embed = permission_denied_embed(
                command_name="kick",
                required_rank="The Enforcer or above (Senior Moderator)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        if member.id == ctx.author.id:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /kick by @{ctx.author} — Cannot kick self")
            await ctx.respond("❌ You cannot kick yourself.", ephemeral=True)
            return

        if member.top_role >= ctx.author.top_role and ctx.author.id != ctx.guild.owner_id:
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /kick on {member} by @{ctx.author} — Target has equal or higher role")
            embed = permission_denied_embed(
                command_name="kick",
                required_rank=f"Superior Role to {member.top_role.name}",
                member=ctx.author,
                extra_details=f"You cannot kick {member.mention} because their role ({member.top_role.name}) is equal to or higher than yours ({ctx.author.top_role.name}).",
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        # Check if Bot itself has Kick Members permission in Discord
        bot_member = ctx.guild.me or ctx.guild.get_member(self.bot.user.id)
        if bot_member and not bot_member.guild_permissions.kick_members:
            ctx.action_denied = True
            log.warning(f"🚫 [FAILED] /kick on {member} by @{ctx.author} — Bot lacks 'Kick Members' permission in Discord")
            await ctx.respond("❌ **Action Failed:** The Franklin bot does not have the **Kick Members** permission in Discord Server Settings.", ephemeral=True)
            return

        # Check Discord Bot Role Hierarchy
        if bot_member and member.top_role >= bot_member.top_role and member.id != ctx.guild.owner_id:
            ctx.action_denied = True
            log.warning(f"🚫 [FAILED] /kick on {member} by @{ctx.author} — Target role ({member.top_role.name}) >= bot role ({bot_member.top_role.name})")
            await ctx.respond(
                f"❌ **Role Hierarchy Restriction:** Unable to kick **{member.display_name}**.\n"
                f"• Target's Top Role: **{member.top_role.name}**\n"
                f"• Bot's Top Role: **{bot_member.top_role.name}**\n\n"
                f"💡 **To fix this:** Go to **Server Settings ➔ Roles** in Discord and drag the **Franklin** bot role ABOVE **{member.top_role.name}**.",
                ephemeral=True
            )
            return

        # Send formal luxury DM before kicking while member is still in guild
        dm_sent, dm_note = await send_punishment_dm(
            member=member,
            guild=ctx.guild,
            action="Kick",
            reason=reason,
            extra_details="You have been removed from the server. You may rejoin with an active invite link.",
            bot=self.bot,
        )

        # Mark as handled so on_member_remove doesn't duplicate incident log
        self._mark_handled(member.id, "kick")

        try:
            await member.kick(reason=reason)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"❌ [FAILED] /kick on {member} by @{ctx.author} — Discord Forbidden (403)")
            bot_top = bot_member.top_role.name if bot_member else "Bot Role"
            await ctx.respond(
                f"❌ **Discord Permission Denied (403):** Could not kick **{member.display_name}**.\n\n"
                f"**Why did this happen?**\n"
                f"1. Target's role (**{member.top_role.name}**) is higher than or equal to the bot's role (**{bot_top}**) in Server Settings.\n"
                f"2. The bot is missing the **Kick Members** permission in Discord.\n\n"
                f"💡 **Solution:** Open **Server Settings ➔ Roles** and drag the **Franklin** role to the top of the role list.",
                ephemeral=True
            )
            return

        # Record to database
        try:
            async with await get_session() as session:
                session.add(ModerationAction(
                    guild_id=ctx.guild.id,
                    user_id=member.id,
                    moderator_id=ctx.author.id,
                    action="kick",
                    reason=reason,
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    active=True,
                ))
                await session.commit()
        except Exception as db_err:
            log.error(f"Failed to record /kick to DB: {db_err}")

        log_embed = mod_embed("kick", member, ctx.author, reason)
        log_embed.add_field(name="DM Delivery", value=dm_note, inline=True)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{member.display_name}** has been kicked.\n*{dm_note}*", ephemeral=True)
        log.info(f"🔨 [MODERATION] {ctx.author} kicked {member} — {reason} [{dm_note}]")

    # ── /ban ──────────────────────────────────────────────────

    @discord.slash_command(
        name="ban",
        description="Ban a member from the server. Lawyer+ only.",
        default_member_permissions=discord.Permissions(ban_members=True),
    )
    async def ban(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to ban", required=True),
        reason: discord.Option(str, "Reason", required=True, max_length=400),
        delete_days: discord.Option(int, "Days of messages to delete (0-7)", required=False, default=0, min_value=0, max_value=7),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ADMIN):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /ban on {member} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Lawyer or above only")
            embed = permission_denied_embed(
                command_name="ban",
                required_rank="The Lawyer or above (Estate Administration)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        if member.id == ctx.author.id:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /ban by @{ctx.author} — Cannot ban self")
            await ctx.respond("❌ You cannot ban yourself.", ephemeral=True)
            return

        if member.top_role >= ctx.author.top_role and ctx.author.id != ctx.guild.owner_id:
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /ban on {member} by @{ctx.author} — Target has equal or higher role")
            embed = permission_denied_embed(
                command_name="ban",
                required_rank=f"Superior Role to {member.top_role.name}",
                member=ctx.author,
                extra_details=f"You cannot ban {member.mention} because their role ({member.top_role.name}) is equal to or higher than yours ({ctx.author.top_role.name}).",
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        # Check if Bot itself has Ban Members permission in Discord
        bot_member = ctx.guild.me or ctx.guild.get_member(self.bot.user.id)
        if bot_member and not bot_member.guild_permissions.ban_members:
            ctx.action_denied = True
            log.warning(f"🚫 [FAILED] /ban on {member} by @{ctx.author} — Bot lacks 'Ban Members' permission in Discord")
            await ctx.respond("❌ **Action Failed:** The Franklin bot does not have the **Ban Members** permission in Discord Server Settings.", ephemeral=True)
            return

        # Check Discord Bot Role Hierarchy
        if bot_member and member.top_role >= bot_member.top_role and member.id != ctx.guild.owner_id:
            ctx.action_denied = True
            log.warning(f"🚫 [FAILED] /ban on {member} by @{ctx.author} — Target role ({member.top_role.name}) >= bot role ({bot_member.top_role.name})")
            await ctx.respond(
                f"❌ **Role Hierarchy Restriction:** Unable to ban **{member.display_name}**.\n"
                f"• Target's Top Role: **{member.top_role.name}**\n"
                f"• Bot's Top Role: **{bot_member.top_role.name}**\n\n"
                f"💡 **To fix this:** Go to **Server Settings ➔ Roles** in Discord and drag the **Franklin** bot role ABOVE **{member.top_role.name}**.",
                ephemeral=True
            )
            return

        # Send formal luxury DM before banning while member is still in guild
        dm_sent, dm_note = await send_punishment_dm(
            member=member,
            guild=ctx.guild,
            action="Permanent Ban",
            reason=reason,
            extra_details="This ban is permanent. You cannot rejoin unless appealed to Estate Command.",
            bot=self.bot,
        )

        # Mark as handled so on_member_remove/on_member_ban don't duplicate incident log
        self._mark_handled(member.id, "ban")

        try:
            await member.ban(reason=reason, delete_message_seconds=delete_days * 86400)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"❌ [FAILED] /ban on {member} by @{ctx.author} — Discord Forbidden (403)")
            bot_top = bot_member.top_role.name if bot_member else "Bot Role"
            await ctx.respond(
                f"❌ **Discord Permission Denied (403):** Could not ban **{member.display_name}**.\n\n"
                f"**Why did this happen?**\n"
                f"1. Target's role (**{member.top_role.name}**) is higher than or equal to the bot's role (**{bot_top}**) in Server Settings.\n"
                f"2. The bot is missing the **Ban Members** permission in Discord.\n\n"
                f"💡 **Solution:** Open **Server Settings ➔ Roles** and drag the **Franklin** role to the top of the role list.",
                ephemeral=True
            )
            return

        await clear_temp_bans(ctx.guild.id, member.id)

        # Record to database
        try:
            async with await get_session() as session:
                session.add(ModerationAction(
                    guild_id=ctx.guild.id,
                    user_id=member.id,
                    moderator_id=ctx.author.id,
                    action="ban",
                    reason=reason,
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    active=True,
                ))
                await session.commit()
        except Exception as db_err:
            log.error(f"Failed to record /ban to DB: {db_err}")

        log_embed = mod_embed("ban", member, ctx.author, reason)
        log_embed.add_field(name="DM Delivery", value=dm_note, inline=True)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{member.display_name}** has been banned.\n*{dm_note}*", ephemeral=True)
        log.info(f"🔨 [MODERATION] {ctx.author} banned {member} — {reason} [{dm_note}]")

    # ── /unban ────────────────────────────────────────────────

    @discord.slash_command(
        name="unban",
        description="Unban a user. Lawyer+ only.",
        default_member_permissions=discord.Permissions(ban_members=True),
    )
    async def unban(
        self,
        ctx: discord.ApplicationContext,
        user_id: discord.Option(str, "User ID to unban", required=True, max_length=25),
        reason: discord.Option(str, "Reason", required=False, default="No reason provided", max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ADMIN):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /unban by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Lawyer or above only")
            embed = permission_denied_embed(
                command_name="unban",
                required_rank="The Lawyer or above (Estate Administration)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        try:
            uid = int(user_id)
            user = await self.bot.fetch_user(uid)
            self._mark_handled(user.id, "unban")
            await ctx.guild.unban(user, reason=reason)
        except ValueError:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /unban by @{ctx.author} — Invalid user ID: {user_id}")
            await ctx.respond("❌ Invalid user ID.", ephemeral=True)
            return
        except discord.NotFound:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /unban by @{ctx.author} — User ID {user_id} not found or not banned")
            await ctx.respond("❌ User not found or not banned.", ephemeral=True)
            return
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"❌ [FAILED] /unban by @{ctx.author} — Bot lacks Discord permissions to unban")
            await ctx.respond("❌ Missing permissions to unban.", ephemeral=True)
            return

        await clear_temp_bans(ctx.guild.id, user.id)

        # Record to database
        try:
            async with await get_session() as session:
                session.add(ModerationAction(
                    guild_id=ctx.guild.id,
                    user_id=user.id,
                    moderator_id=ctx.author.id,
                    action="unban",
                    reason=reason,
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    active=False,
                ))
                await session.commit()
        except Exception as db_err:
            log.error(f"Failed to record /unban to DB: {db_err}")

        log_embed = mod_embed("unban", user, ctx.author, reason)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{user}** has been unbanned.", ephemeral=True)
        log.info(f"🔨 [MODERATION] {ctx.author} unbanned {user} — {reason}")

    # ── /purge ────────────────────────────────────────────────

    @discord.slash_command(
        name="purge",
        description="Delete messages in bulk in this channel or voice chat. Soldier+ only.",
        default_member_permissions=discord.Permissions(manage_messages=True),
    )
    async def purge(
        self,
        ctx: discord.ApplicationContext,
        amount: discord.Option(int, "Number of messages to delete (1–100)", required=True, min_value=1, max_value=100),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, MOD):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /purge by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Soldier or above only")
            embed = permission_denied_embed(
                command_name="purge",
                required_rank="The Soldier or above (Moderator)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer", "The Soldier"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        target = ctx.channel
        if not hasattr(target, "purge"):
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /purge by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Channel does not support message purge")
            await ctx.respond("❌ This channel does not support message purging.", ephemeral=True)
            return

        amount = max(1, min(amount, 100))
        try:
            deleted = await target.purge(limit=amount)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"❌ [FAILED] /purge by @{ctx.author} in #{getattr(target, 'name', 'chat')} — Bot lacks manage messages permission")
            await ctx.respond(f"❌ Permission Denied: I lack permission to manage messages in {target.mention}.", ephemeral=True)
            return
        except discord.HTTPException as e:
            ctx.action_denied = True
            log.error(f"❌ [FAILED] /purge by @{ctx.author} in #{getattr(target, 'name', 'chat')} — {e}")
            await ctx.respond(f"❌ Failed to purge messages in {target.mention}: {e}", ephemeral=True)
            return

        ch_type = "Voice Channel chat" if isinstance(target, discord.VoiceChannel) else "channel"
        log_embed = server_log(
            "Messages Purged",
            f"**{len(deleted)}** messages deleted in {ch_type} {target.mention} by {ctx.author.mention}.",
            0xE74C3C,
        )
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ Deleted **{len(deleted)}** messages in {target.mention}.", ephemeral=True)
        log.info(f"🔨 [MODERATION] {ctx.author} purged {len(deleted)} messages in #{getattr(target, 'name', 'chat')}")

    # ── /report ───────────────────────────────────────────────

    @discord.slash_command(name="report", description="Report a member to staff.")
    async def report(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to report", required=True),
        reason: discord.Option(str, "What did they do?", required=True, max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)

        channel = config.get_log_channel(ctx.guild, "REPORTS_INBOX", "reports-inbox", "mod-notes", "incident-logs")
        if not channel:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /report by @{ctx.author} — Reports inbox channel not configured")
            await ctx.respond("❌ Reports channel not found. Contact staff directly.", ephemeral=True)
            return

        embed = discord.Embed(
            title="📬  Member Report",
            colour=0xF39C12,
            timestamp=datetime.utcnow(),
        )
        embed.add_field(name="Reported Member", value=f"{member.mention} (`{member.id}`)", inline=False)
        embed.add_field(name="Reported By", value=f"{ctx.author.mention} (`{ctx.author.id}`)", inline=False)
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.add_field(name="Channel", value=ctx.channel.mention, inline=True)
        embed.set_footer(text="The Richmen's · Est. 2024")

        await channel.send(embed=embed)
        await ctx.respond("✅ Your report has been submitted to staff. Thank you.", ephemeral=True)
        log.info(f"{ctx.author} reported {member}")

    # ── Auto-Log: Message Delete ───────────────────────────────

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return
        if not message.content:
            return

        embed = server_log(
            "Message Deleted",
            (
                f"**Author:** {message.author.mention} (`{message.author.id}`)\n"
                f"**Channel:** {message.channel.mention}\n"
                f"**Content:**\n>>> {message.content[:1000]}"
            ),
            0xE74C3C,
        )
        await post_to_incident_log(message.guild, embed)

    # ── Auto-Log: Message Edit ─────────────────────────────────

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if before.author.bot or not before.guild or before.guild.id != config.GUILD_ID:
            return
        if before.content == after.content:
            return

        embed = server_log(
            "Message Edited",
            (
                f"**Author:** {before.author.mention} (`{before.author.id}`)\n"
                f"**Channel:** {before.channel.mention}\n"
                f"**Before:**\n>>> {before.content[:500]}\n"
                f"**After:**\n>>> {after.content[:500]}"
            ),
            0xF39C12,
        )
        await post_to_incident_log(before.guild, embed)

    # ── Auto-Log: Member Join ──────────────────────────────────

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.guild.id != config.GUILD_ID:
            return
        channel = member.guild.get_channel(CH_ESTATE_ANALYTICS)
        if not channel:
            return

        bots = sum(1 for m in member.guild.members if m.bot)
        humans = member.guild.member_count - bots
        total = member.guild.member_count

        title = "Bot Added" if member.bot else "Member Joined"
        target_label = "**Bot:**" if member.bot else "**Member:**"

        embed = server_log(
            title,
            (
                f"{target_label} {member.mention} (`{member.id}`)\n"
                f"**Account Created:** {member.created_at.strftime('%Y-%m-%d')}\n"
                f"**Members:** {humans}\n"
                f"**Bots:** {bots}\n"
                f"**Total:** {total}"
            ),
            0x2ECC71,
        )
        try:
            await channel.send(embed=embed)
        except discord.HTTPException as e:
            log.error(f"Could not post the join of {member}: {e}")

    # ── Auto-Log: Member Leave, Manual Kick & Ban Detection ────

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        if member.guild.id != config.GUILD_ID:
            return
        guild = member.guild
        bots = sum(1 for m in guild.members if m.bot)
        humans = guild.member_count - bots
        total = guild.member_count

        # If a bot was removed, log immediately to estate-analytics and return
        if member.bot:
            channel = guild.get_channel(CH_ESTATE_ANALYTICS)
            if channel:
                embed = server_log(
                    "Bot Removed",
                    (
                        f"**Bot:** {member.name} (`{member.id}`)\n"
                        f"**Members:** {humans}\n"
                        f"**Bots:** {bots}\n"
                        f"**Total:** {total}"
                    ),
                    0xE74C3C,
                )
                try:
                    await channel.send(embed=embed)
                except Exception:
                    pass
            return

        departure_type = "left"  # "left" | "kick" | "ban"
        audit_user = None
        audit_reason = "No reason specified"

        already_handled_kick = self._is_already_handled(member.id, "kick")
        already_handled_ban = self._is_already_handled(member.id, "ban")

        if already_handled_ban:
            departure_type = "ban"
        elif already_handled_kick:
            departure_type = "kick"
        else:
            # Poll audit logs with backoff (up to 3 attempts) to account for Discord eventual consistency
            for attempt in range(3):
                await asyncio.sleep(0.8 if attempt == 0 else 1.5)

                # 1. Check for recent Ban
                try:
                    async for entry in guild.audit_logs(limit=10, action=discord.AuditLogAction.ban):
                        target_id = getattr(entry.target, "id", None) or getattr(entry, "_target_id", None)
                        time_diff = (datetime.now(timezone.utc) - entry.created_at).total_seconds()
                        if target_id == member.id and abs(time_diff) < 300:
                            departure_type = "ban"
                            audit_user = entry.user
                            audit_reason = entry.reason or "No reason specified"
                            break
                except Exception as e:
                    log.warning(f"Audit log ban check notice: {e}")

                if departure_type == "ban":
                    break

                # 2. Check for recent Kick
                try:
                    async for entry in guild.audit_logs(limit=10, action=discord.AuditLogAction.kick):
                        target_id = getattr(entry.target, "id", None) or getattr(entry, "_target_id", None)
                        time_diff = (datetime.now(timezone.utc) - entry.created_at).total_seconds()
                        if target_id == member.id and abs(time_diff) < 300:
                            departure_type = "kick"
                            audit_user = entry.user
                            audit_reason = entry.reason or "No reason specified"
                            break
                except Exception as e:
                    log.warning(f"Audit log kick check notice: {e}")

                if departure_type == "kick":
                    break

        # Process manual kick if detected and not already recorded by slash command
        if departure_type == "kick" and not already_handled_kick:
            self._mark_handled(member.id, "kick")
            mod_user = audit_user or "Estate Staff"
            is_bot_action = getattr(audit_user, "id", None) == self.bot.user.id
            if not is_bot_action:
                log.info(f"🔨 [MODERATION] {mod_user} kicked {member} (Direct Action) — {audit_reason}")

                # Attempt to DM the member
                dm_sent, dm_status_str = await send_punishment_dm(
                    member=member,
                    guild=guild,
                    action="Kick",
                    reason=audit_reason,
                    extra_details="You were kicked directly via Discord. You may rejoin with an active invite link.",
                    bot=self.bot,
                )

                log_embed = mod_embed("kick", member, mod_user, f"[Direct Discord Action] {audit_reason}")
                log_embed.add_field(name="DM Delivery", value=dm_status_str, inline=False)
                await post_to_incident_log(guild, log_embed)

                # Persist to database
                try:
                    async with await get_session() as session:
                        session.add(ModerationAction(
                            guild_id=guild.id,
                            user_id=member.id,
                            moderator_id=getattr(audit_user, "id", 0),
                            action="kick",
                            reason=audit_reason,
                            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                            active=True,
                        ))
                        await session.commit()
                except Exception as db_err:
                    log.error(f"Failed to record manual kick to DB: {db_err}")

        # Process manual ban if detected and not already recorded
        elif departure_type == "ban" and not already_handled_ban:
            self._mark_handled(member.id, "ban")
            mod_user = audit_user or "Estate Staff"
            is_bot_action = getattr(audit_user, "id", None) == self.bot.user.id
            if not is_bot_action:
                log.info(f"🔨 [MODERATION] {mod_user} banned {member} (Direct Action) — {audit_reason}")
                await clear_temp_bans(guild.id, member.id)

                # Attempt to DM the member
                dm_sent, dm_status_str = await send_punishment_dm(
                    member=member,
                    guild=guild,
                    action="Permanent Ban",
                    reason=audit_reason,
                    extra_details="You were banned directly via Discord. You cannot rejoin unless appealed to Estate Command.",
                    bot=self.bot,
                )

                log_embed = mod_embed("ban", member, mod_user, f"[Direct Discord Action] {audit_reason}")
                log_embed.add_field(name="DM Delivery", value=dm_status_str, inline=False)
                await post_to_incident_log(guild, log_embed)

                # Persist to database
                try:
                    async with await get_session() as session:
                        session.add(ModerationAction(
                            guild_id=guild.id,
                            user_id=member.id,
                            moderator_id=getattr(audit_user, "id", 0),
                            action="ban",
                            reason=audit_reason,
                            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                            active=True,
                        ))
                        await session.commit()
                except Exception as db_err:
                    log.error(f"Failed to record manual ban to DB: {db_err}")

        # Post accurate live census embed to estate-analytics
        channel = guild.get_channel(CH_ESTATE_ANALYTICS)
        if channel:
            if departure_type == "kick":
                title = "Member Kicked"
                color = 0xE67E22
                mod_mention = getattr(audit_user, "mention", "Estate Staff")
                desc = (
                    f"**Member:** {member.name} (`{member.id}`)\n"
                    f"**Enforced By:** {mod_mention}\n"
                    f"**Reason:** {audit_reason}\n"
                    f"**Members:** {humans}\n"
                    f"**Bots:** {bots}\n"
                    f"**Total:** {total}"
                )
            elif departure_type == "ban":
                title = "Member Banned"
                color = 0x992D22
                mod_mention = getattr(audit_user, "mention", "Estate Staff")
                desc = (
                    f"**Member:** {member.name} (`{member.id}`)\n"
                    f"**Enforced By:** {mod_mention}\n"
                    f"**Reason:** {audit_reason}\n"
                    f"**Members:** {humans}\n"
                    f"**Bots:** {bots}\n"
                    f"**Total:** {total}"
                )
            else:
                title = "Member Left"
                color = 0xE74C3C
                desc = (
                    f"**Member:** {member.name} (`{member.id}`)\n"
                    f"**Members:** {humans}\n"
                    f"**Bots:** {bots}\n"
                    f"**Total:** {total}"
                )
                # Dispatch executive farewell DM for voluntary departures
                try:
                    from cogs.welcome import send_farewell_dm
                    asyncio.create_task(send_farewell_dm(member, guild, self.bot))
                except Exception as fe_err:
                    log.debug(f"Could not initiate farewell DM task: {fe_err}")

            embed = server_log(title, desc, color)
            try:
                await channel.send(embed=embed)
            except Exception as e:
                log.error(f"Failed to send departure embed to estate-analytics: {e}")

    # ── Auto-Log: Manual Discord Ban & Unban Detection ─────────

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User | discord.Member) -> None:
        """Detects bans executed directly via Discord client UI, attempts DM, and logs to incident logs."""
        if guild.id != config.GUILD_ID:
            return
        if self._is_already_handled(user.id, "ban"):
            return

        ban_entry = None
        for attempt in range(3):
            await asyncio.sleep(0.8 if attempt == 0 else 1.5)
            try:
                async for entry in guild.audit_logs(limit=10, action=discord.AuditLogAction.ban):
                    target_id = getattr(entry.target, "id", None) or getattr(entry, "_target_id", None)
                    time_diff = (datetime.now(timezone.utc) - entry.created_at).total_seconds()
                    if target_id == user.id and abs(time_diff) < 300:
                        ban_entry = entry
                        break
            except Exception as e:
                log.warning(f"Audit log ban check notice: {e}")

            if ban_entry:
                break

        if not ban_entry:
            return

        self._mark_handled(user.id, "ban")

        # Skip if action was performed by the bot itself
        if ban_entry.user and ban_entry.user.id == self.bot.user.id:
            return

        moderator = ban_entry.user or "Estate Staff"
        reason = ban_entry.reason or "No reason specified"
        log.info(f"🔨 [MODERATION] {moderator} banned {user} (Direct Action) — {reason}")
        await clear_temp_bans(guild.id, user.id)

        # Attempt to DM the banned user
        dm_sent, dm_status_str = await send_punishment_dm(
            member=user,
            guild=guild,
            action="Permanent Ban",
            reason=reason,
            extra_details="You were banned directly via Discord. You cannot rejoin unless appealed to Estate Command.",
            bot=self.bot,
        )

        log_embed = mod_embed("ban", user, moderator, f"[Direct Discord Action] {reason}")
        log_embed.add_field(name="DM Delivery", value=dm_status_str, inline=False)
        await post_to_incident_log(guild, log_embed)

        # Record to database
        try:
            async with await get_session() as session:
                session.add(ModerationAction(
                    guild_id=guild.id,
                    user_id=user.id,
                    moderator_id=getattr(ban_entry.user, "id", 0),
                    action="ban",
                    reason=reason,
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    active=True,
                ))
                await session.commit()
        except Exception as db_err:
            log.error(f"Failed to record manual ban to DB: {db_err}")

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User) -> None:
        """Detects unbans executed directly via Discord client UI and logs to incident logs."""
        if guild.id != config.GUILD_ID:
            return
        await clear_temp_bans(guild.id, user.id)
        if self._is_already_handled(user.id, "unban"):
            return

        unban_entry = None
        for attempt in range(3):
            await asyncio.sleep(0.8 if attempt == 0 else 1.5)
            try:
                async for entry in guild.audit_logs(limit=10, action=discord.AuditLogAction.unban):
                    target_id = getattr(entry.target, "id", None) or getattr(entry, "_target_id", None)
                    time_diff = (datetime.now(timezone.utc) - entry.created_at).total_seconds()
                    if target_id == user.id and abs(time_diff) < 300:
                        unban_entry = entry
                        break
            except Exception as e:
                log.warning(f"Audit log unban check notice: {e}")

            if unban_entry:
                break

        if not unban_entry:
            return

        self._mark_handled(user.id, "unban")

        # Skip if action was performed by the bot itself
        if unban_entry.user and unban_entry.user.id == self.bot.user.id:
            return

        moderator = unban_entry.user or "Estate Staff"
        reason = unban_entry.reason or "No reason specified"
        log.info(f"🔨 [MODERATION] {moderator} unbanned {user} (Direct Action) — {reason}")
        log_embed = mod_embed("unban", user, moderator, f"[Direct Discord Action] {reason}")
        await post_to_incident_log(guild, log_embed)

        # Record to database
        try:
            async with await get_session() as session:
                session.add(ModerationAction(
                    guild_id=guild.id,
                    user_id=user.id,
                    moderator_id=getattr(unban_entry.user, "id", 0),
                    action="unban",
                    reason=reason,
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    active=False,
                ))
                await session.commit()
        except Exception as db_err:
            log.error(f"Failed to record manual unban to DB: {db_err}")

    # ── /tempban ──────────────────────────────────────────────

    @discord.slash_command(
        name="tempban",
        description="Temporarily ban a member. Lawyer+ only.",
        default_member_permissions=discord.Permissions(ban_members=True),
    )
    async def tempban(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to temp-ban", required=True),
        duration: discord.Option(str, "Duration: 1h, 12h, 1d, 7d", required=True, max_length=16),
        reason: discord.Option(str, "Reason", required=True, max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ADMIN):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /tempban on {member} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Lawyer or above only")
            embed = permission_denied_embed(
                command_name="tempban",
                required_rank="The Lawyer or above (Estate Administration)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        if member.id == ctx.author.id:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /tempban by @{ctx.author} — Cannot ban self")
            await ctx.respond("❌ You cannot ban yourself.", ephemeral=True)
            return

        if await deny_if_outranked(ctx, member, "tempban"):
            log.warning(f"🚫 [DENIED] /tempban on {member} by @{ctx.author} — Target has equal or higher role")
            return

        delta = parse_duration(duration, "hd")
        if not delta:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /tempban by @{ctx.author} — Invalid duration")
            await ctx.respond("❌ Invalid duration. Use `1h`, `12h`, `1d` or `7d`, up to 365 days.", ephemeral=True)
            return

        unban_at = datetime.now(timezone.utc) + delta

        # Send formal luxury DM before banning
        dm_sent, dm_note = await send_punishment_dm(
            member=member,
            guild=ctx.guild,
            action="Temporary Ban",
            reason=reason,
            duration=duration,
            extra_details=f"Your temporary ban expires on <t:{int(unban_at.timestamp())}:F> (<t:{int(unban_at.timestamp())}:R>).",
            bot=self.bot,
        )

        self._mark_handled(member.id, "ban")
        try:
            await member.ban(reason=f"Temp-ban ({duration}) | {reason}")
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"❌ [FAILED] /tempban on {member} by @{ctx.author} — Bot lacks Discord permissions to ban")
            await ctx.respond("❌ Missing permissions to ban.", ephemeral=True)
            return

        # temp_ban_checker in cogs/automod.py lifts the ban from this row, also after a restart
        if timer := _unban_timers.pop(member.id, None):
            timer.cancel()
        try:
            async with await get_session() as session:
                await session.execute(_end_temp_bans(ctx.guild.id, member.id))
                session.add(TempBanRecord(
                    guild_id=ctx.guild.id,
                    user_id=member.id,
                    moderator_id=ctx.author.id,
                    reason=reason,
                    unban_at=unban_at.replace(tzinfo=None),
                    active=True,
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                ))
                await session.commit()
        except Exception as db_err:
            log.error(f"Failed to save the temp-ban of user {member.id}, so its unban is lost if Franklin restarts: {db_err}")
            _unban_timers[member.id] = self.bot.loop.create_task(self._schedule_unban(ctx.guild, member.id, delta, reason))

        # Record to database
        try:
            async with await get_session() as session:
                session.add(ModerationAction(
                    guild_id=ctx.guild.id,
                    user_id=member.id,
                    moderator_id=ctx.author.id,
                    action="ban",
                    reason=f"[Temp-ban {duration}] {reason}",
                    duration=duration,
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    active=True,
                ))
                await session.commit()
        except Exception as db_err:
            log.error(f"Failed to record /tempban to DB: {db_err}")

        log_embed = mod_embed("tempban", member, ctx.author, reason, duration)
        log_embed.add_field(name="DM Delivery", value=dm_note, inline=True)
        log_embed.add_field(name="Unban At", value=f"<t:{int(unban_at.timestamp())}:R>", inline=True)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{member.display_name}** temp-banned for **{duration}**.\n*{dm_note}*", ephemeral=True)
        log.info(f"🔨 [MODERATION] {ctx.author} temp-banned {member} for {duration} — {reason} [{dm_note}]")

    async def _schedule_unban(self, guild: discord.Guild, user_id: int, delta: timedelta, reason: str) -> None:
        await asyncio.sleep(delta.total_seconds())
        _unban_timers.pop(user_id, None)  # the unban below must not cancel this task
        try:
            user = await self.bot.fetch_user(user_id)
            self._mark_handled(user.id, "unban")
            await guild.unban(user, reason=f"Temp-ban expired | {reason}")
            log_embed = server_log(
                "Temp-Ban Expired",
                f"**User:** {user.mention} (`{user.id}`) has been automatically unbanned.",
                0x2ECC71,
            )
            await post_to_incident_log(guild, log_embed)
            log.info(f"🔨 [MODERATION] Franklin unbanned {user}, the temp-ban is over")
        except Exception as e:
            log.error(f"Failed to auto-unban {user_id}: {e}")


def setup(bot: discord.Bot):
    bot.add_cog(ModerationCog(bot))
    bot.add_cog(AntiSpamCog(bot))


# ── Anti-Spam Detection ───────────────────────────────────────

# Spam tracker: {user_id: [timestamps]}
_spam_tracker: dict[int, list[datetime]] = {}
SPAM_THRESHOLD = 5      # messages
SPAM_WINDOW    = 3      # seconds

# Slowmode suggestion tracker: {channel_id: [timestamps]}
_msg_tracker: dict[int, list[datetime]] = {}
SLOWMODE_WINDOW    = 10   # seconds
SLOWMODE_THRESHOLD = 15   # messages before suggesting slowmode


class AntiSpamCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return

        now = datetime.now(timezone.utc)
        user_id = message.author.id
        channel_id = message.channel.id

        # ── Anti-spam ─────────────────────────────────────────
        timestamps = _spam_tracker.setdefault(user_id, [])
        timestamps.append(now)
        # Keep only messages within the spam window
        _spam_tracker[user_id] = [t for t in timestamps if (now - t).total_seconds() < SPAM_WINDOW]

        if len(_spam_tracker[user_id]) >= SPAM_THRESHOLD:
            _spam_tracker[user_id] = []  # Reset after triggering

            # Auto-warn the member
            async with await get_session() as session:
                warning = Warning(
                    guild_id=message.guild.id,
                    user_id=user_id,
                    moderator_id=self.bot.user.id,
                    reason="Auto-warn: Spam detected (5+ messages in 3 seconds)",
                    created_at=datetime.utcnow(),
                )
                session.add(warning)
                await session.commit()

                result = await session.execute(
                    select(func.count()).where(
                        Warning.guild_id == message.guild.id,
                        Warning.user_id == user_id,
                    )
                )
                strike = result.scalar()

            action_taken = await apply_escalation(
                message.author, message.guild.me, strike,
                "Auto-warn: Spam detected", message.guild
            )

            # DM the member
            try:
                dm_embed = discord.Embed(
                    title="⚠️  Auto-Warning — The Richmen's Estate",
                    description=(
                        f"You have been automatically warned for **spam**.\n"
                        f"**Strike:** {strike} of 5\n\n"
                        "Sending 5+ messages in 3 seconds is not permitted.\n"
                        "Further violations will result in escalating consequences."
                    ),
                    colour=0xF39C12,
                )
                await message.author.send(embed=dm_embed)
            except discord.Forbidden:
                pass

            # Log to incident-logs
            log_embed = mod_embed(
                action="warn",
                target=message.author,
                moderator=message.guild.me,
                reason="Auto-warn: Spam detected (5+ messages in 3 seconds)",
            )
            log_embed.add_field(name="Strike", value=f"{strike} of 5", inline=True)
            log_embed.add_field(name="Auto Action", value=action_taken, inline=True)
            await post_to_incident_log(message.guild, log_embed)
            log.info(f"🔨 [MODERATION] Franklin acted on spam from {message.author} (strike {strike})")

        # ── Slowmode Suggestion ────────────────────────────────
        ch_timestamps = _msg_tracker.setdefault(channel_id, [])
        ch_timestamps.append(now)
        _msg_tracker[channel_id] = [t for t in ch_timestamps if (now - t).total_seconds() < SLOWMODE_WINDOW]

        if len(_msg_tracker[channel_id]) >= SLOWMODE_THRESHOLD:
            _msg_tracker[channel_id] = []  # Reset after triggering

            # Post suggestion to incident-logs for staff to see
            suggest_embed = server_log(
                "⚡ Slowmode Suggestion",
                (
                    f"**Channel:** {message.channel.mention}\n"
                    f"**Activity:** {SLOWMODE_THRESHOLD}+ messages in {SLOWMODE_WINDOW} seconds\n\n"
                    f"Consider running `/slowmode 10` or `/slowmode 30` in that channel to reduce noise."
                ),
                0xF39C12,
            )
            await post_to_incident_log(message.guild, suggest_embed)
            log.info(f"Slowmode suggestion triggered for #{message.channel.name}")


    # ── /slowmode suggest ─────────────────────────────────────

    @discord.slash_command(
        name="slowsuggest",
        description="Analyse a channel and suggest a slowmode setting. Staff only.",
        default_member_permissions=discord.Permissions(manage_channels=True),
    )
    async def slowsuggest(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to analyse (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, MOD):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /slowsuggest by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Soldier or above only")
            embed = permission_denied_embed(
                command_name="slowsuggest",
                required_rank="The Soldier or above (Moderator)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer", "The Soldier"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        target = channel or ctx.channel

        # Fetch last 50 messages and analyse timing
        messages = []
        async for msg in target.history(limit=50):
            if not msg.author.bot:
                messages.append(msg.created_at)

        if len(messages) < 5:
            ctx.action_denied = True
            log.warning(f"🚫 [REJECTED] /slowsuggest on #{target.name} by @{ctx.author} — Insufficient message history (< 5 messages)")
            await ctx.respond("❌ Not enough message history to analyse.", ephemeral=True)
            return

        messages.sort()
        gaps = [(messages[i+1] - messages[i]).total_seconds() for i in range(len(messages)-1)]
        avg_gap = sum(gaps) / len(gaps)

        if avg_gap < 2:
            suggestion = 10
            label = "Very active — high slowmode recommended"
        elif avg_gap < 5:
            suggestion = 5
            label = "Active channel — moderate slowmode recommended"
        elif avg_gap < 15:
            suggestion = 3
            label = "Moderate activity — light slowmode recommended"
        else:
            suggestion = 0
            label = "Low activity — no slowmode needed"

        current = target.slowmode_delay
        embed = discord.Embed(
            title=f"📊  Slowmode Analysis — #{target.name}",
            colour=0xC9A84C,
        )
        embed.add_field(name="Current Slowmode", value=f"`{current}s`", inline=True)
        embed.add_field(name="Suggested Slowmode", value=f"`{suggestion}s`", inline=True)
        embed.add_field(name="Assessment", value=label, inline=False)
        embed.add_field(name="Avg Message Gap", value=f"`{avg_gap:.1f}s` (last 50 messages)", inline=False)
        embed.set_footer(text="Use /slowmode to apply the suggestion · The Richmen's")
        await ctx.respond(embed=embed, ephemeral=True)
        log.info(f"✅ [ACTION] {ctx.author} ran slowmode analysis on #{target.name} (Suggested: {suggestion}s)")