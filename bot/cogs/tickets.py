# ============================================================
#  THE ARCHITECT BOT — cogs/tickets.py
#  Full ticket system — private threads, staff claim,
#  transcript on close, logged to concierge-logs
# ============================================================

import asyncio
import logging
import io
from datetime import datetime, timezone
import discord
from utils import errors
import config
from config import Channels, Roles
from discord.ext import commands
from sqlalchemy import select, update
from database.db import get_session
from database.models import TicketRecord
from utils.checks import is_staff

log = logging.getLogger("architect.tickets")

CHANNEL_CONCIERGE_LOGS = Channels.CONCIERGE_LOGS
CHANNEL_SUPPORT        = 0  # ← paste your support/concierge channel ID

STAFF_ROLES = {
    "The Godfather", "The Underboss", "The Consigliere",
    "The Lawyer", "The Enforcer", "The Soldier",
}


async def close_ticket_record(thread_id: int, closed_by_id: int | None = None) -> None:
    """Mark a ticket closed. A thread that is no open ticket is left alone, so this is safe to call twice."""
    try:
        async with await get_session() as session:
            await session.execute(
                update(TicketRecord)
                .where(TicketRecord.thread_id == thread_id, TicketRecord.status == "OPEN")
                .values(
                    status="CLOSED",
                    closed_by_id=closed_by_id,
                    closed_at=datetime.now(timezone.utc).replace(tzinfo=None),
                )
            )
            await session.commit()
    except Exception as e:
        log.error(f"  ❌  Ticket DB     : Could not close ticket {thread_id} in DB — {e}")


def _runs_tickets(member: discord.Member) -> bool:
    return member.id == member.guild.owner_id or any(r.name in STAFF_ROLES for r in member.roles)


_opening: set[int] = set()  # members whose ticket is being opened right now


async def create_support_ticket(interaction: discord.Interaction) -> None:
    """Create a private concierge support ticket thread. A second press while it opens is refused."""
    member_id = interaction.user.id
    if member_id in _opening:
        await interaction.response.send_message("⏳ Your ticket is already being opened.", ephemeral=True)
        return
    _opening.add(member_id)
    try:
        await _create_support_ticket(interaction)
    finally:
        _opening.discard(member_id)


async def _create_support_ticket(interaction: discord.Interaction) -> None:
    try:
        await interaction.response.defer(ephemeral=True)
    except Exception:
        pass

    guild  = interaction.guild
    member = interaction.user
    if not guild or not isinstance(member, discord.Member):
        await interaction.followup.send("❌ This action must be performed inside the server.", ephemeral=True)
        return

    # Check if member already has an open ticket
    for thread in guild.threads:
        if thread.name == f"ticket-{member.name}" and not thread.archived:
            await interaction.followup.send(
                f"✅ You already have an open ticket: {thread.mention}",
                ephemeral=True,
            )
            return

    # Create private thread
    channel = guild.get_channel(CHANNEL_SUPPORT) or interaction.channel
    try:
        thread = await channel.create_thread(
            name=f"ticket-{member.name}",
            type=discord.ChannelType.private_thread,
            reason=f"Support ticket opened by {member}",
        )
    except discord.Forbidden as e:
        await interaction.followup.send(errors.report(f"Tickets         : Could not open a ticket for {member}", e).text, ephemeral=True)
        return

    # Add member to thread
    await thread.add_user(member)

    # Opening embed
    embed = discord.Embed(
        title="🎫  Support Ticket Opened",
        description=(
            f"Welcome {member.mention}.\n\n"
            "Please describe your issue in detail and a staff member will assist you shortly.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "Use the buttons below to manage this ticket."
        ),
        colour=0xC9A84C,
        timestamp=datetime.utcnow(),
    )
    embed.set_footer(text="The Richmen's · Est. 2024")

    await thread.send(
        content=f"{member.mention}",
        embed=embed,
        view=TicketControlView(),
    )

    # Log to concierge-logs
    log_channel = config.get_log_channel(guild, "CONCIERGE_LOGS", "concierge-logs", "ticket-logs")
    if log_channel:
        log_embed = discord.Embed(
            title="🎫  Ticket Opened",
            description=(
                f"**Member:** {member.mention} (`{member.id}`)\n"
                f"**Thread:** {thread.mention}\n"
                f"**Time:** <t:{int(datetime.now(timezone.utc).timestamp())}:R>"
            ),
            colour=0x2ECC71,
            timestamp=datetime.utcnow(),
        )
        log_embed.set_footer(text="The Richmen's · Est. 2024")
        await log_channel.send(embed=log_embed)

    # Save TicketRecord to DB
    try:
        async with await get_session() as session:
            t_rec = TicketRecord(
                guild_id=guild.id,
                channel_id=channel.id,
                thread_id=thread.id,
                user_id=member.id,
                status="OPEN",
            )
            session.add(t_rec)
            await session.commit()
    except Exception as e:
        log.error(f"  ❌  Ticket DB     : Could not save ticket {thread.id} of user {member.id} to DB — {e}")

    await interaction.followup.send(
        f"✅ Your ticket has been opened: {thread.mention}",
        ephemeral=True,
    )
    log.info(f"🎫 [TICKET] #{thread.name} opened by @{member}")


class OpenTicketButton(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Open a Ticket",
        emoji="🎫",
        style=discord.ButtonStyle.primary,
        custom_id="open_ticket",
    )
    async def open_ticket_callback(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await create_support_ticket(interaction)


class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Claim Ticket", emoji="🛡️", style=discord.ButtonStyle.success, custom_id="claim_ticket")
    async def claim_ticket(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        member = interaction.user
        is_staff_member = _runs_tickets(member)

        if not is_staff_member:
            log.warning(f"🚫 [DENIED] Ticket claim attempt by non-staff @{member}")
            await interaction.followup.send("❌ Only staff can claim tickets.", ephemeral=True)
            return

        await interaction.channel.send(
            embed=discord.Embed(
                description=f"🛡️ This ticket has been claimed by {member.mention}.",
                colour=0x2ECC71,
            )
        )
        await interaction.followup.send("✅ You have claimed this ticket.", ephemeral=True)
        log.info(f"🎫 [TICKET] #{interaction.channel.name} claimed by {member}")

    @discord.ui.button(label="Close Ticket", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="close_ticket")
    async def close_ticket(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        member = interaction.user
        is_staff_member = _runs_tickets(member)

        if not is_staff_member:
            log.warning(f"🚫 [DENIED] Ticket close attempt by non-staff @{member}")
            await interaction.followup.send("❌ Only staff can close tickets.", ephemeral=True)
            return

        thread = interaction.channel
        guild  = interaction.guild

        # Build transcript
        transcript_lines = [f"TICKET TRANSCRIPT — {thread.name}", f"Closed by: {member}", f"Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", "=" * 60, ""]
        async for msg in thread.history(limit=None, oldest_first=True):
            timestamp = msg.created_at.strftime("%Y-%m-%d %H:%M")
            content   = msg.content or "[embed/attachment]"
            transcript_lines.append(f"[{timestamp}] {msg.author.display_name}: {content}")

        transcript_text = "\n".join(transcript_lines)
        transcript_file = discord.File(
            io.StringIO(transcript_text),
            filename=f"transcript-{thread.name}.txt",
        )

        # Post transcript to concierge-logs
        log_channel = config.get_log_channel(guild, "CONCIERGE_LOGS", "concierge-logs", "ticket-logs")
        posted = False
        if log_channel:
            log_embed = discord.Embed(
                title="🔒  Ticket Closed",
                description=(
                    f"**Thread:** {thread.name}\n"
                    f"**Closed by:** {member.mention}\n"
                    f"**Time:** <t:{int(datetime.now(timezone.utc).timestamp())}:R>"
                ),
                colour=0xE74C3C,
                timestamp=datetime.utcnow(),
            )
            log_embed.set_footer(text="The Richmen's · Est. 2024")
            try:
                await log_channel.send(embed=log_embed, file=transcript_file)
                posted = True
            except discord.HTTPException as e:
                log.error(f"  ❌  Ticket        : Could not post the transcript of #{thread.name} — {e}")

        note = "" if posted else "\n⚠️ The transcript could not be posted to the staff log, so keep this thread."
        await thread.send(
            embed=discord.Embed(
                description=f"🔒 Ticket closed by {member.mention}. This thread will be archived.{note}",
                colour=0xE74C3C,
            )
        )
        await close_ticket_record(thread.id, member.id)
        log.info(f"🎫 [TICKET] #{thread.name} closed and archived by {member}")
        await thread.archive(locked=True)


class TicketsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._checked_open_tickets = False

    @commands.Cog.listener()
    async def on_ready(self):
        self.bot.add_view(OpenTicketButton())
        self.bot.add_view(TicketControlView())
        log.info("Ticket views registered.")
        if not self._checked_open_tickets:
            self._checked_open_tickets = True
            await self._check_open_tickets()

    async def _check_open_tickets(self) -> None:
        """Close the rows of tickets that ended while Franklin was offline."""
        try:
            async with await get_session() as session:
                thread_ids = (await session.scalars(
                    select(TicketRecord.thread_id).where(
                        TicketRecord.guild_id == config.GUILD_ID, TicketRecord.status == "OPEN"
                    )
                )).all()
        except Exception as e:
            self._checked_open_tickets = False  # the next on_ready tries again
            log.error(f"  ❌  Ticket DB     : Could not load open tickets — {e}")
            return

        for thread_id in thread_ids:
            try:
                thread = await self.bot.fetch_channel(thread_id)
                ended = thread.archived and thread.locked
            except discord.NotFound:
                ended = True
            except Exception as e:
                ended = False
                log.warning(f"  ⚠️  Ticket DB     : Could not check ticket {thread_id}, leaving it open — {e}")
            if ended:
                await close_ticket_record(thread_id)
            await asyncio.sleep(1)

    @commands.Cog.listener()
    async def on_raw_thread_delete(self, payload: discord.RawThreadDeleteEvent) -> None:
        if payload.guild_id == config.GUILD_ID:
            await close_ticket_record(payload.thread_id)

    @commands.Cog.listener()
    async def on_raw_thread_update(self, payload: discord.RawThreadUpdateEvent) -> None:
        # Discord archives quiet threads by itself without locking them: those tickets are still open.
        state = payload.data.get("thread_metadata", {})
        if payload.guild_id == config.GUILD_ID and state.get("archived") and state.get("locked"):
            await close_ticket_record(payload.thread_id)

    @discord.slash_command(name="new", description="Open a new concierge support ticket request.")
    async def new_ticket(self, ctx: discord.ApplicationContext):
        """Slash command shortcut to open a new support ticket."""
        await create_support_ticket(ctx.interaction)

    @discord.slash_command(name="ticket", description="Open a new concierge support ticket request.")
    async def ticket_cmd(self, ctx: discord.ApplicationContext):
        """Slash command shortcut to open a new support ticket."""
        await create_support_ticket(ctx.interaction)


def setup(bot: discord.Bot):
    bot.add_cog(TicketsCog(bot))