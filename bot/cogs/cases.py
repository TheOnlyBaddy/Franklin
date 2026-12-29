# ============================================================
#  THE ARCHITECT BOT — cogs/cases.py
#  Moderation Case Files, Persistent Staff Notes, and Mass Mention Auto-Mute
# ============================================================

import logging
from datetime import datetime, timezone, timedelta
import discord
from discord.ext import commands
from sqlalchemy import select

import config
from config import Channels, Colours
from database.db import get_session
from database.models import Warning as WarningModel, StaffNote, ModerationAction
from utils.checks import is_staff
from utils.embeds import server_log, mod_action

log = logging.getLogger("architect.cases")

CH_INCIDENT_LOGS = Channels.INCIDENT_LOGS

# Mass mention config
MASS_MENTION_LIMIT = 5
MASS_MENTION_TIMEOUT_MINUTES = 10


class CasesCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    # ── /note group ───────────────────────────────────────────
    note_group = discord.SlashCommandGroup(
        name="note",
        description="Manage persistent staff notes. Staff only.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )

    @note_group.command(name="add", description="Add a persistent staff note for a member. Staff only.")
    @is_staff()
    async def note_add(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to add a note to", required=True),
        note: discord.Option(str, "The note content", required=True, max_length=1000),
    ) -> None:
        await ctx.defer(ephemeral=True)
        if member.bot:
            await ctx.respond("❌ You cannot add notes to bots.", ephemeral=True)
            return

        async with await get_session() as session:
            db_note = StaffNote(
                guild_id=ctx.guild.id,
                user_id=member.id,
                moderator_id=ctx.author.id,
                note=note,
                created_at=datetime.utcnow(),
            )
            session.add(db_note)
            await session.commit()

        # Log to incident-logs
        log_embed = server_log(
            "Staff Note Added",
            f"**Member:** {member.mention} (`{member.id}`)\n"
            f"**Added By:** {ctx.author.mention}\n"
            f"**Note:** {note}",
            Colours.GOLD
        )
        ch = config.get_log_channel(ctx.guild, "MOD_NOTES", "mod-notes", "incident-logs")
        if ch:
            try:
                await ch.send(embed=log_embed)
            except discord.HTTPException as e:
                log.error(f"Failed to post note log: {e}")

        await ctx.respond(f"✅ Persistent note added to **{member.display_name}**.", ephemeral=True)
        log.info(f"{ctx.author} added a note for {member}")

    @note_group.command(name="clear", description="Clear all staff notes for a member. Staff only.")
    @is_staff()
    async def clearnotes(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to clear notes for", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            result = await session.execute(
                select(StaffNote).where(
                    StaffNote.guild_id == ctx.guild.id,
                    StaffNote.user_id == member.id,
                )
            )
            notes = result.scalars().all()
            count = len(notes)
            for db_note in notes:
                await session.delete(db_note)
            await session.commit()

        # Log to incident-logs
        log_embed = server_log(
            "Staff Notes Cleared",
            f"**Member:** {member.mention} (`{member.id}`)\n"
            f"**Cleared By:** {ctx.author.mention}\n"
            f"**Notes Removed:** {count}",
            Colours.DANGER
        )
        ch = config.get_incident_log_channel(ctx.guild)
        if ch:
            try:
                await ch.send(embed=log_embed)
            except discord.HTTPException as e:
                log.error(f"Failed to post clearnotes log: {e}")

        await ctx.respond(f"✅ Cleared **{count}** persistent note(s) for **{member.display_name}**.", ephemeral=True)
        log.info(f"{ctx.author} cleared {count} notes for {member}")

    # ── /case command ──────────────────────────────────────────
    @discord.slash_command(
        name="case",
        description="View a member's case file of warnings, actions, and notes. Staff only.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    @is_staff()
    async def case(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to check", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            # 1. Fetch warnings
            warnings_result = await session.execute(
                select(WarningModel).where(
                    WarningModel.guild_id == ctx.guild.id,
                    WarningModel.user_id == member.id,
                ).order_by(WarningModel.created_at.asc())
            )
            warns = warnings_result.scalars().all()

            # 2. Fetch staff notes
            notes_result = await session.execute(
                select(StaffNote).where(
                    StaffNote.guild_id == ctx.guild.id,
                    StaffNote.user_id == member.id,
                ).order_by(StaffNote.created_at.asc())
            )
            notes = notes_result.scalars().all()

            # 3. Fetch moderation actions
            actions_result = await session.execute(
                select(ModerationAction).where(
                    ModerationAction.guild_id == ctx.guild.id,
                    ModerationAction.user_id == member.id,
                ).order_by(ModerationAction.created_at.asc())
            )
            actions = actions_result.scalars().all()

        embed = discord.Embed(
            title=f"📁  Case File — {member.display_name}",
            description=f"**User:** {member.mention} | `{member.id}`\n**Joined Estate:** <t:{int(member.joined_at.timestamp())}:D>",
            colour=Colours.GOLD,
            timestamp=datetime.utcnow()
        )
        if member.display_avatar:
            embed.set_thumbnail(url=member.display_avatar.url)

        # Warnings Section
        if warns:
            warn_lines = []
            for i, w in enumerate(warns, 1):
                mod = ctx.guild.get_member(w.moderator_id)
                mod_name = mod.mention if mod else f"Unknown (`{w.moderator_id}`)"
                warn_lines.append(f"**Strike {i}** | <t:{int(w.created_at.replace(tzinfo=timezone.utc).timestamp())}:d> | By {mod_name}\n└ *{w.reason}*")
            embed.add_field(name=f"⚠️  Warnings ({len(warns)} of 5)", value="\n".join(warn_lines), inline=False)
        else:
            embed.add_field(name="⚠️  Warnings (0 of 5)", value="*No warnings on record.*", inline=False)

        # Moderation Actions Section
        if actions:
            action_lines = []
            for act in actions:
                mod = ctx.guild.get_member(act.moderator_id)
                mod_name = mod.mention if mod else f"Unknown (`{act.moderator_id}`)"
                duration_str = f" ({act.duration})" if act.duration else ""
                action_lines.append(f"• **{act.action.upper()}{duration_str}** | <t:{int(act.created_at.replace(tzinfo=timezone.utc).timestamp())}:d> | By {mod_name}\n  └ *Reason: {act.reason or 'No reason provided.'}*")
            embed.add_field(name=f"🛡️  Moderation Actions ({len(actions)})", value="\n".join(action_lines), inline=False)
        else:
            embed.add_field(name="🛡️  Moderation Actions", value="*No actions on record.*", inline=False)

        # Staff Notes Section
        if notes:
            note_lines = []
            for n in notes:
                mod = ctx.guild.get_member(n.moderator_id)
                mod_name = mod.mention if mod else f"Unknown (`{n.moderator_id}`)"
                note_lines.append(f"• <t:{int(n.created_at.replace(tzinfo=timezone.utc).timestamp())}:d> | By {mod_name}\n  └ *{n.note}*")
            embed.add_field(name=f"📌  Staff Notes ({len(notes)})", value="\n".join(note_lines), inline=False)
        else:
            embed.add_field(name="📌  Staff Notes", value="*No notes on record.*", inline=False)

        embed.set_footer(text=config.EMBED_FOOTER)
        await ctx.respond(embed=embed, ephemeral=True)

    # ── Auto-Mute: Mass Mentions Listener ───────────────────────
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return

        # Exempt staff
        from utils.checks import STAFF_ROLES
        if any(r.name in STAFF_ROLES for r in message.author.roles):
            return

        # Extract unique mentioned members (excluding bots and self)
        mentioned_members = {m for m in message.mentions if not m.bot and m.id != message.author.id}
        has_everyone_ping = message.mention_everyone or "@everyone" in message.content or "@here" in message.content

        if len(mentioned_members) >= MASS_MENTION_LIMIT or has_everyone_ping:
            try:
                # Delete the message
                await message.delete()
            except discord.HTTPException:
                log.warning(f"Could not delete message for mass mention: {message.id} due to missing permissions.")

            # Apply timeout (mute) for 10 minutes
            until = datetime.now(timezone.utc) + timedelta(minutes=MASS_MENTION_TIMEOUT_MINUTES)
            action_taken = f"Auto-timeout applied for {MASS_MENTION_TIMEOUT_MINUTES} minutes."
            
            # Determine mod reason
            if len(mentioned_members) >= MASS_MENTION_LIMIT:
                violation_reason = f"Auto-mute: Mass mention detected ({len(mentioned_members)} unique mentions)"
                dm_desc = f"Mentioning {len(mentioned_members)} members in a single message is not permitted."
            else:
                violation_reason = "Auto-mute: Unauthorized @everyone/@here mention attempt"
                dm_desc = "Attempting to mention @everyone or @here is strictly prohibited."

            try:
                await message.author.timeout(until, reason=violation_reason)
            except discord.Forbidden:
                action_taken = "Could not apply timeout (Missing permissions)"

            # DM the member
            try:
                dm_embed = discord.Embed(
                    title="⚠️  Muted — Mention Violation",
                    description=(
                        f"You have been automatically muted in **{message.guild.name}** for 10 minutes.\n\n"
                        f"**Reason:** {dm_desc}\n"
                        f"Please review the rules in 📜・the-constitution."
                    ),
                    colour=Colours.DANGER
                )
                dm_embed.set_footer(text=config.EMBED_FOOTER)
                await message.author.send(embed=dm_embed)
            except discord.Forbidden:
                pass

            # Log to DB as a Moderation Action
            try:
                async with await get_session() as session:
                    mod_act = ModerationAction(
                        guild_id=message.guild.id,
                        user_id=message.author.id,
                        moderator_id=self.bot.user.id,
                        action="mute",
                        reason=violation_reason,
                        duration=f"{MASS_MENTION_TIMEOUT_MINUTES}m",
                        created_at=datetime.utcnow(),
                        active=True
                    )
                    session.add(mod_act)
                    await session.commit()
            except Exception as e:
                log.error(f"Failed to log auto-mute action to database: {e}")

            # Log to incident-logs channel
            log_embed = mod_action(
                action="mute",
                target=message.author,
                moderator=message.guild.me,
                reason=violation_reason,
                duration=f"{MASS_MENTION_TIMEOUT_MINUTES}m"
            )
            log_embed.add_field(name="Auto Action", value=action_taken, inline=True)
            
            ch = config.get_incident_log_channel(message.guild)
            if ch:
                try:
                    await ch.send(embed=log_embed)
                except discord.HTTPException as e:
                    log.error(f"Failed to post mass-mention log: {e}")

            log.info(f"🔨 [MODERATION] Franklin timed out {message.author} — {violation_reason}")


def setup(bot: discord.Bot):
    bot.add_cog(CasesCog(bot))