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

import logging
from datetime import datetime, timedelta, timezone

import discord
from config import Channels, Roles
from discord.ext import commands
from sqlalchemy import select, func
from database.db import get_session
from database.models import ModerationAction, Warning
from utils.embeds import mod_action as mod_embed, server_log

log = logging.getLogger("architect.moderation")

# ── Channels ──────────────────────────────────────────────────
CH_INCIDENT_LOGS    = Channels.INCIDENT_LOGS
CH_REPORTS_INBOX    = Channels.REPORTS_INBOX
CH_CONCIERGE_LOGS   = Channels.CONCIERGE_LOGS
CH_ESTATE_ANALYTICS = Channels.ESTATE_ANALYTICS

# ── Staff Role IDs ────────────────────────────────────────────
ROLE_GODFATHER    = Roles.GODFATHER
ROLE_UNDERBOSS    = Roles.UNDERBOSS
ROLE_CONSIGLIERE  = Roles.CONSIGLIERE
ROLE_LAWYER       = Roles.LAWYER
ROLE_ENFORCER     = Roles.ENFORCER
ROLE_SOLDIER      = Roles.SOLDIER
ROLE_ASSOCIATE    = Roles.ASSOCIATE
ROLE_PROSPECT     = Roles.PROSPECT

# ── Role Hierarchy Sets ───────────────────────────────────────
FULL_ADMIN    = {ROLE_GODFATHER, ROLE_UNDERBOSS}
SENIOR_ADMIN  = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE}
ADMIN         = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER}
SENIOR_MOD    = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER, ROLE_ENFORCER}
MOD           = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER, ROLE_ENFORCER, ROLE_SOLDIER}
JUNIOR_MOD    = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER, ROLE_ENFORCER, ROLE_SOLDIER, ROLE_ASSOCIATE}
ALL_STAFF     = {ROLE_GODFATHER, ROLE_UNDERBOSS, ROLE_CONSIGLIERE, ROLE_LAWYER, ROLE_ENFORCER, ROLE_SOLDIER, ROLE_ASSOCIATE, ROLE_PROSPECT}


def has_any(member: discord.Member, role_set: set) -> bool:
    return any(r.id in role_set for r in member.roles)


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
    member_ids = {r.id for r in member.roles}
    for role_id, name in order:
        if role_id in member_ids:
            return name
    return "Member"


async def send_punishment_dm(
    member: discord.Member | discord.User,
    guild: discord.Guild,
    action: str,
    reason: str,
    duration: str | None = None,
    extra_details: str | None = None,
) -> bool:
    """
    Sends a formal luxury disciplinary DM to the member before punishment is executed.
    Returns True if successfully delivered, False if DMs are closed or blocked.
    """
    now_ts = int(datetime.now(timezone.utc).timestamp())
    embed = discord.Embed(
        title="🏛️ Notice of Disciplinary Action — The Richmen's Estate",
        description=(
            f"A formal disciplinary decree has been issued regarding your residency in **{guild.name}**.\n\n"
            f"• **Action Taken:** `{action.upper()}` ⚖️\n"
            f"• **Stated Reason:** {reason}\n"
            + (f"• **Duration:** {duration}\n" if duration else "")
            + (f"• **Notice:** {extra_details}\n" if extra_details else "")
            + f"• **Issued At:** <t:{now_ts}:F>\n\n"
            "📜 *Please refer to the Estate Constitution in the directory for estate conduct bylaws and governance standards.*"
        ),
        colour=0xE74C3C,
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Formal Governance Dispatch", icon_url=guild.icon.url if guild.icon else None)

    try:
        await member.send(embed=embed)
        log.info(f"📨 Successfully delivered {action} DM to {member} ({member.id})")
        return True
    except discord.Forbidden as e:
        if getattr(e, "code", None) == 50278:
            log.warning(f"⚠️ Could not DM {member} ({member.id}) for {action} — user no longer shares a mutual guild with bot (Discord Error 50278).")
        else:
            log.warning(f"⚠️ Could not DM {member} ({member.id}) for {action} — user has direct messages disabled or blocked.")
        return False
    except Exception as e:
        log.warning(f"⚠️ Failed sending {action} DM to {member} ({member.id}): {e}")
        return False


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
    Returns a string describing what action was taken.
    """
    action_taken = "Warning logged."

    if strike == 2:
        # 1 hour timeout
        until = datetime.now(timezone.utc) + timedelta(hours=1)
        try:
            await member.timeout(until, reason=f"Strike 2 auto-timeout | {reason}")
            action_taken = "Auto-timeout applied for 1 hour."
        except discord.Forbidden:
            action_taken = "Warning logged. (Could not apply timeout — check permissions)"

    elif strike == 3:
        # 24 hour timeout
        until = datetime.now(timezone.utc) + timedelta(hours=24)
        try:
            await member.timeout(until, reason=f"Strike 3 auto-timeout | {reason}")
            action_taken = "Auto-timeout applied for 24 hours."
        except discord.Forbidden:
            action_taken = "Warning logged. (Could not apply timeout — check permissions)"

    elif strike == 4:
        # Kick
        try:
            await member.send(
                embed=discord.Embed(
                    title="You have been kicked from The Richmen's Estate.",
                    description=(
                        f"**Reason:** {reason}\n"
                        f"**Strike:** 4 of 5\n\n"
                        "You may rejoin with an invite link.\n"
                        "One more strike will result in a permanent ban."
                    ),
                    colour=0xE74C3C,
                )
            )
        except discord.Forbidden:
            pass
        try:
            await member.kick(reason=f"Strike 4 auto-kick | {reason}")
            action_taken = "Auto-kick applied. Member may rejoin."
        except discord.Forbidden:
            action_taken = "Warning logged. (Could not kick — check permissions)"

    elif strike >= 5:
        # Permanent ban
        try:
            await member.send(
                embed=discord.Embed(
                    title="You have been permanently banned from The Richmen's Estate.",
                    description=(
                        f"**Reason:** {reason}\n"
                        f"**Strike:** 5\n\n"
                        "This action is permanent."
                    ),
                    colour=0xE74C3C,
                )
            )
        except discord.Forbidden:
            pass
        try:
            await member.ban(reason=f"Strike 5 auto-ban | {reason}", delete_message_days=0)
            action_taken = "Permanent ban applied."
        except discord.Forbidden:
            action_taken = "Warning logged. (Could not ban — check permissions)"

    return action_taken


# ── Log Helper ────────────────────────────────────────────────

async def post_to_incident_log(guild: discord.Guild, embed: discord.Embed) -> None:
    channel = guild.get_channel(CH_INCIDENT_LOGS)
    if channel:
        try:
            await channel.send(embed=embed)
        except discord.HTTPException as e:
            log.error(f"Failed to post to incident-logs: {e}")


# ── Cog ───────────────────────────────────────────────────────

class ModerationCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    # ── /warn ─────────────────────────────────────────────────

    @discord.slash_command(name="warn", description="Issue a warning to a member.")
    async def warn(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to warn", required=True),
        reason: discord.Option(str, "Reason for the warning", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ALL_STAFF):
            await ctx.respond("❌ You don't have permission to issue warnings.", ephemeral=True)
            return

        if member.bot:
            await ctx.respond("❌ You cannot warn a bot.", ephemeral=True)
            return

        if member.id == ctx.author.id:
            await ctx.respond("❌ You cannot warn yourself.", ephemeral=True)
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
        log.info(f"{ctx.author} warned {member} (strike {strike}) — {reason}")

    # ── /warnings ─────────────────────────────────────────────

    @discord.slash_command(name="warnings", description="View all warnings for a member.")
    async def warnings(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to check", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ALL_STAFF):
            await ctx.respond("❌ Staff only.", ephemeral=True)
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

    # ── /clearwarnings ────────────────────────────────────────

    @discord.slash_command(name="clearwarnings", description="Clear all warnings for a member. Consigliere+ only.")
    async def clearwarnings(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to clear", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, SENIOR_ADMIN):
            await ctx.respond("❌ Consigliere or above only.", ephemeral=True)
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

    # ── /timeout ──────────────────────────────────────────────

    @discord.slash_command(name="timeout", description="Timeout a member.")
    async def timeout(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to timeout", required=True),
        duration: discord.Option(str, "Duration: 10m, 1h, 12h, 24h", required=True),
        reason: discord.Option(str, "Reason", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, MOD):
            await ctx.respond("❌ Soldier or above only.", ephemeral=True)
            return

        # Parse duration
        unit = duration[-1].lower()
        try:
            amount = int(duration[:-1])
        except ValueError:
            await ctx.respond("❌ Invalid duration. Use format: `10m`, `1h`, `12h`, `24h`", ephemeral=True)
            return

        if unit == "m":
            delta = timedelta(minutes=amount)
        elif unit == "h":
            delta = timedelta(hours=amount)
        elif unit == "d":
            delta = timedelta(days=amount)
        else:
            await ctx.respond("❌ Use `m` for minutes, `h` for hours, `d` for days.", ephemeral=True)
            return

        # Soldiers capped at 1 hour
        if has_any(ctx.author, {ROLE_SOLDIER}) and not has_any(ctx.author, SENIOR_MOD):
            if delta > timedelta(hours=1):
                await ctx.respond("❌ Soldiers can only timeout up to 1 hour.", ephemeral=True)
                return

        # Enforcers capped at 24 hours
        if has_any(ctx.author, {ROLE_ENFORCER}) and not has_any(ctx.author, ADMIN):
            if delta > timedelta(hours=24):
                await ctx.respond("❌ Enforcers can only timeout up to 24 hours.", ephemeral=True)
                return

        until = datetime.now(timezone.utc) + delta

        # Send DM before timeout
        dm_sent = await send_punishment_dm(
            member=member,
            guild=ctx.guild,
            action="Timeout",
            reason=reason,
            duration=duration,
            extra_details=f"Your voice & chat permissions will be restored <t:{int(until.timestamp())}:R>.",
        )

        try:
            await member.timeout(until, reason=reason)
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to timeout this member.", ephemeral=True)
            return

        dm_note = "📨 DM notification delivered." if dm_sent else "⚠️ Member could not be DMed (DMs closed or disabled)."
        log_embed = mod_embed("mute", member, ctx.author, reason, duration)
        log_embed.add_field(name="DM Delivery", value=dm_note, inline=True)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{member.display_name}** timed out for **{duration}**.\n*{dm_note}*", ephemeral=True)
        log.info(f"{ctx.author} timed out {member} for {duration} — {reason} [{dm_note}]")

    # ── /untimeout ────────────────────────────────────────────

    @discord.slash_command(name="untimeout", description="Remove a timeout from a member.")
    async def untimeout(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to un-timeout", required=True),
        reason: discord.Option(str, "Reason", required=False, default="No reason provided"),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, MOD):
            await ctx.respond("❌ Soldier or above only.", ephemeral=True)
            return

        try:
            await member.timeout(None, reason=reason)
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions.", ephemeral=True)
            return

        log_embed = mod_embed("unmute", member, ctx.author, reason)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ Timeout removed from **{member.display_name}**.", ephemeral=True)

    # ── /kick ─────────────────────────────────────────────────

    @discord.slash_command(name="kick", description="Kick a member from the server. Enforcer+ only.")
    async def kick(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to kick", required=True),
        reason: discord.Option(str, "Reason", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, SENIOR_MOD):
            await ctx.respond("❌ Enforcer or above only.", ephemeral=True)
            return

        # Send formal luxury DM before kicking while member is still in guild
        dm_sent = await send_punishment_dm(
            member=member,
            guild=ctx.guild,
            action="Kick",
            reason=reason,
            extra_details="You have been removed from the server. You may rejoin with an active invite link.",
        )

        try:
            await member.kick(reason=reason)
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to kick this member.", ephemeral=True)
            return

        dm_note = "📨 DM notification delivered to user." if dm_sent else "⚠️ Could not DM user (their direct messages are closed or disabled)."
        log_embed = mod_embed("kick", member, ctx.author, reason)
        log_embed.add_field(name="DM Delivery", value=dm_note, inline=True)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{member.display_name}** has been kicked.\n*{dm_note}*", ephemeral=True)
        log.info(f"{ctx.author} kicked {member} — {reason} [{dm_note}]")

    # ── /ban ──────────────────────────────────────────────────

    @discord.slash_command(name="ban", description="Ban a member from the server. Lawyer+ only.")
    async def ban(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to ban", required=True),
        reason: discord.Option(str, "Reason", required=True),
        delete_days: discord.Option(int, "Days of messages to delete (0-7)", required=False, default=0),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ADMIN):
            await ctx.respond("❌ Lawyer or above only.", ephemeral=True)
            return

        # Send formal luxury DM before banning while member is still in guild
        dm_sent = await send_punishment_dm(
            member=member,
            guild=ctx.guild,
            action="Permanent Ban",
            reason=reason,
            extra_details="This ban is permanent. You cannot rejoin unless appealed to Estate Command.",
        )

        try:
            await member.ban(reason=reason, delete_message_days=delete_days)
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to ban this member.", ephemeral=True)
            return

        dm_note = "📨 DM notification delivered to user." if dm_sent else "⚠️ Could not DM user (their direct messages are closed or disabled)."
        log_embed = mod_embed("ban", member, ctx.author, reason)
        log_embed.add_field(name="DM Delivery", value=dm_note, inline=True)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{member.display_name}** has been banned.\n*{dm_note}*", ephemeral=True)
        log.info(f"{ctx.author} banned {member} — {reason} [{dm_note}]")

    # ── /unban ────────────────────────────────────────────────

    @discord.slash_command(name="unban", description="Unban a user. Lawyer+ only.")
    async def unban(
        self,
        ctx: discord.ApplicationContext,
        user_id: discord.Option(str, "User ID to unban", required=True),
        reason: discord.Option(str, "Reason", required=False, default="No reason provided"),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ADMIN):
            await ctx.respond("❌ Lawyer or above only.", ephemeral=True)
            return

        try:
            uid = int(user_id)
            user = await self.bot.fetch_user(uid)
            await ctx.guild.unban(user, reason=reason)
        except ValueError:
            await ctx.respond("❌ Invalid user ID.", ephemeral=True)
            return
        except discord.NotFound:
            await ctx.respond("❌ User not found or not banned.", ephemeral=True)
            return
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to unban.", ephemeral=True)
            return

        log_embed = mod_embed("unban", user, ctx.author, reason)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{user}** has been unbanned.", ephemeral=True)
        log.info(f"{ctx.author} unbanned {user} — {reason}")

    # ── /purge ────────────────────────────────────────────────

    @discord.slash_command(name="purge", description="Delete messages in bulk in this channel or voice chat. Soldier+ only.")
    async def purge(
        self,
        ctx: discord.ApplicationContext,
        amount: discord.Option(int, "Number of messages to delete (1–100)", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, MOD):
            await ctx.respond("❌ Soldier or above only.", ephemeral=True)
            return

        target = ctx.channel
        if not hasattr(target, "purge"):
            await ctx.respond("❌ This channel does not support message purging.", ephemeral=True)
            return

        amount = max(1, min(amount, 100))
        try:
            deleted = await target.purge(limit=amount)
        except discord.Forbidden:
            await ctx.respond(f"❌ Permission Denied: I lack permission to manage messages in {target.mention}.", ephemeral=True)
            return
        except discord.HTTPException as e:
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



    # ── /report ───────────────────────────────────────────────

    @discord.slash_command(name="report", description="Report a member to staff.")
    async def report(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to report", required=True),
        reason: discord.Option(str, "What did they do?", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        channel = ctx.guild.get_channel(CH_REPORTS_INBOX)
        if not channel:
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
        log.info(f"{ctx.author} reported {member} — {reason}")

    # ── Auto-Log: Message Delete ───────────────────────────────

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild:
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
        if before.author.bot or not before.guild:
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
        await channel.send(embed=embed)

        # Update estate-analytics channel topic with live census
        try:
            new_topic = f"📊 Estate Population: {humans} Members | {bots} Bots | {total} Total"
            if channel.topic != new_topic:
                await channel.edit(topic=new_topic, reason="Automated: Updated live estate analytics census")
        except Exception:
            pass

    # ── Auto-Log: Member Leave & Manual Kick Detection ────────
    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        channel = member.guild.get_channel(CH_ESTATE_ANALYTICS)
        if channel:
            bots = sum(1 for m in member.guild.members if m.bot)
            humans = member.guild.member_count - bots
            total = member.guild.member_count

            title = "Bot Removed" if member.bot else "Member Left"
            target_label = "**Bot:**" if member.bot else "**Member:**"

            embed = server_log(
                title,
                (
                    f"{target_label} {member.name} (`{member.id}`)\n"
                    f"**Members:** {humans}\n"
                    f"**Bots:** {bots}\n"
                    f"**Total:** {total}"
                ),
                0xE74C3C,
            )
            await channel.send(embed=embed)

            # Update estate-analytics channel topic with live census
            try:
                new_topic = f"📊 Estate Population: {humans} Members | {bots} Bots | {total} Total"
                if channel.topic != new_topic:
                    await channel.edit(topic=new_topic, reason="Automated: Updated live estate analytics census")
            except Exception:
                pass

        # Check audit log to detect if this removal was a manual Discord kick
        try:
            await asyncio.sleep(1.0)
            async for entry in member.guild.audit_logs(limit=5, action=discord.AuditLogAction.kick):
                time_diff = (datetime.now(timezone.utc) - entry.created_at).total_seconds()
                if entry.target and entry.target.id == member.id and abs(time_diff) < 90:
                    if entry.user and entry.user.id != self.bot.user.id:
                        reason = entry.reason or "No reason specified"
                        log.info(f"🚨 [Manual Kick Detected] {entry.user} kicked {member} via Discord UI — {reason}")

                        # Attempt to DM the member
                        dm_sent = await send_punishment_dm(
                            member=member,
                            guild=member.guild,
                            action="Kick",
                            reason=reason,
                            extra_details="You were kicked directly via Discord. You may rejoin with an active invite link.",
                        )

                        dm_status_str = "📨 DM notification delivered to user." if dm_sent else "⚠️ Blocked by Discord (User has no mutual guild with bot after native kick — use `/kick` to DM before removal)."
                        log_embed = mod_embed("kick", member, entry.user, f"[Manual Discord Kick] {reason}")
                        log_embed.add_field(name="DM Delivery", value=dm_status_str, inline=False)
                        await post_to_incident_log(member.guild, log_embed)
                    break
        except Exception as e:
            log.warning(f"Audit log kick check notice: {e}")

    # ── Auto-Log: Manual Discord Ban & Unban Detection ─────────

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User | discord.Member) -> None:
        """Detects bans executed directly via Discord client UI, attempts DM, and logs to incident logs."""
        try:
            await asyncio.sleep(1.0)
            async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.ban):
                time_diff = (datetime.now(timezone.utc) - entry.created_at).total_seconds()
                if entry.target and entry.target.id == user.id and abs(time_diff) < 90:
                    if entry.user and entry.user.id != self.bot.user.id:
                        reason = entry.reason or "No reason specified"
                        log.info(f"🚨 [Manual Ban Detected] {entry.user} banned {user} via Discord UI — {reason}")

                        # Attempt to DM the banned user
                        dm_sent = await send_punishment_dm(
                            member=user,
                            guild=guild,
                            action="Permanent Ban",
                            reason=reason,
                            extra_details="You were banned directly via Discord. You cannot rejoin unless appealed to Estate Command.",
                        )

                        dm_status_str = (
                            "📨 DM notification delivered to user."
                            if dm_sent
                            else "⚠️ Blocked by Discord (User has no mutual guild with bot after native ban — use `/ban` to DM before removal)."
                        )
                        log_embed = mod_embed("ban", user, entry.user, f"[Manual Discord Ban] {reason}")
                        log_embed.add_field(name="DM Delivery", value=dm_status_str, inline=False)
                        await post_to_incident_log(guild, log_embed)
                    break
        except Exception as e:
            log.warning(f"Audit log ban check notice: {e}")

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User) -> None:
        """Detects unbans executed directly via Discord client UI and logs to incident logs."""
        try:
            await asyncio.sleep(1.0)
            async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.unban):
                time_diff = (datetime.now(timezone.utc) - entry.created_at).total_seconds()
                if entry.target and entry.target.id == user.id and abs(time_diff) < 90:
                    if entry.user and entry.user.id != self.bot.user.id:
                        reason = entry.reason or "No reason specified"
                        log.info(f"⚖️ [Manual Unban Detected] {entry.user} unbanned {user} via Discord UI — {reason}")
                        log_embed = mod_embed("unban", user, entry.user, f"[Manual Discord Unban] {reason}")
                        await post_to_incident_log(guild, log_embed)
                    break
        except Exception as e:
            log.warning(f"Audit log unban check notice: {e}")

    # ── /tempban ──────────────────────────────────────────────

    @discord.slash_command(name="tempban", description="Temporarily ban a member. Lawyer+ only.")
    async def tempban(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to temp-ban", required=True),
        duration: discord.Option(str, "Duration: 1h, 12h, 1d, 7d", required=True),
        reason: discord.Option(str, "Reason", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, ADMIN):
            await ctx.respond("❌ Lawyer or above only.", ephemeral=True)
            return

        unit = duration[-1].lower()
        try:
            amount = int(duration[:-1])
        except ValueError:
            await ctx.respond("❌ Invalid duration. Use: 1h, 12h, 1d, 7d", ephemeral=True)
            return

        if unit == "h":
            delta = timedelta(hours=amount)
        elif unit == "d":
            delta = timedelta(days=amount)
        else:
            await ctx.respond("❌ Use h for hours or d for days. Example: 12h or 7d", ephemeral=True)
            return

        unban_at = datetime.now(timezone.utc) + delta

        # Send formal luxury DM before banning
        dm_sent = await send_punishment_dm(
            member=member,
            guild=ctx.guild,
            action="Temporary Ban",
            reason=reason,
            duration=duration,
            extra_details=f"Your temporary ban expires on <t:{int(unban_at.timestamp())}:F> (<t:{int(unban_at.timestamp())}:R>).",
        )

        try:
            await member.ban(reason=f"Temp-ban ({duration}) | {reason}", delete_message_days=0)
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to ban.", ephemeral=True)
            return

        dm_note = "📨 DM notification delivered to user." if dm_sent else "⚠️ Could not DM user (their direct messages are closed or disabled)."
        log_embed = mod_embed("tempban", member, ctx.author, reason, duration)
        log_embed.add_field(name="DM Delivery", value=dm_note, inline=True)
        log_embed.add_field(name="Unban At", value=f"<t:{int(unban_at.timestamp())}:R>", inline=True)
        await post_to_incident_log(ctx.guild, log_embed)
        await ctx.respond(f"✅ **{member.display_name}** temp-banned for **{duration}**.\n*{dm_note}*", ephemeral=True)
        log.info(f"{ctx.author} temp-banned {member} for {duration} — {reason} [{dm_note}]")

        # Schedule auto-unban
        self.bot.loop.create_task(self._schedule_unban(ctx.guild, member.id, delta, reason))

        await ctx.respond(
            f"✅ **{member.display_name}** temp-banned for **{duration}**. Auto-unban scheduled.",
            ephemeral=True,
        )
        log.info(f"{ctx.author} temp-banned {member} for {duration}")

    async def _schedule_unban(self, guild: discord.Guild, user_id: int, delta: timedelta, reason: str) -> None:
        import asyncio
        await asyncio.sleep(delta.total_seconds())
        try:
            user = await self.bot.fetch_user(user_id)
            await guild.unban(user, reason=f"Temp-ban expired | {reason}")
            log_embed = server_log(
                "Temp-Ban Expired",
                f"**User:** {user.mention} (`{user.id}`) has been automatically unbanned.",
                0x2ECC71,
            )
            await post_to_incident_log(guild, log_embed)
            log.info(f"Auto-unbanned {user} after temp-ban expiry")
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
        if message.author.bot or not message.guild:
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
            log.info(f"Anti-spam triggered for {message.author} (strike {strike})")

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

    @discord.slash_command(name="slowsuggest", description="Analyse a channel and suggest a slowmode setting. Staff only.")
    async def slowsuggest(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to analyse (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not has_any(ctx.author, MOD):
            await ctx.respond("❌ Soldier or above only.", ephemeral=True)
            return

        target = channel or ctx.channel

        # Fetch last 50 messages and analyse timing
        messages = []
        async for msg in target.history(limit=50):
            if not msg.author.bot:
                messages.append(msg.created_at)

        if len(messages) < 5:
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