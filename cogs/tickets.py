# ============================================================
#  THE ARCHITECT BOT — cogs/tickets.py
#  Full ticket system — private threads, staff claim,
#  transcript on close, logged to concierge-logs
# ============================================================

import logging
import io
from datetime import datetime
import discord
import config
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff

log = logging.getLogger("architect.tickets")

CHANNEL_CONCIERGE_LOGS = Channels.CONCIERGE_LOGS
CHANNEL_SUPPORT        = 0  # ← paste your support/concierge channel ID

STAFF_ROLES = {
    "The Godfather", "The Underboss", "The Consigliere",
    "The Lawyer", "The Enforcer", "The Soldier",
}


async def create_support_ticket(interaction: discord.Interaction) -> None:
    """Core logic to create a private concierge support ticket thread."""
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
    except discord.Forbidden:
        await interaction.followup.send(
            "❌ Could not create ticket. Contact staff directly.",
            ephemeral=True,
        )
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
                f"**Time:** <t:{int(datetime.utcnow().timestamp())}:R>"
            ),
            colour=0x2ECC71,
            timestamp=datetime.utcnow(),
        )
        log_embed.set_footer(text="The Richmen's · Est. 2024")
        await log_channel.send(embed=log_embed)

    # Save TicketRecord to DB
    try:
        from database.db import get_session
        from database.models import TicketRecord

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
        log.warning(f"  ⚠️  Ticket DB     : Could not save ticket to DB — {e}")

    await interaction.followup.send(
        f"✅ Your ticket has been opened: {thread.mention}",
        ephemeral=True,
    )
    log.info(f"✅ [ACTION] Ticket #{thread.name} opened by @{member}")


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
        is_staff_member = any(r.name in STAFF_ROLES for r in member.roles)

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
        log.info(f"✅ [ACTION] {member} claimed ticket #{interaction.channel.name}")

    @discord.ui.button(label="Close Ticket", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="close_ticket")
    async def close_ticket(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        member = interaction.user
        is_staff_member = any(r.name in STAFF_ROLES for r in member.roles)

        if not is_staff_member:
            log.warning(f"🚫 [DENIED] Ticket close attempt by non-staff @{member}")
            await interaction.followup.send("❌ Only staff can close tickets.", ephemeral=True)
            return

        thread = interaction.channel
        guild  = interaction.guild

        # Build transcript
        transcript_lines = [f"TICKET TRANSCRIPT — {thread.name}", f"Closed by: {member}", f"Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", "=" * 60, ""]
        async for msg in thread.history(limit=200, oldest_first=True):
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
        if log_channel:
            log_embed = discord.Embed(
                title="🔒  Ticket Closed",
                description=(
                    f"**Thread:** {thread.name}\n"
                    f"**Closed by:** {member.mention}\n"
                    f"**Time:** <t:{int(datetime.utcnow().timestamp())}:R>"
                ),
                colour=0xE74C3C,
                timestamp=datetime.utcnow(),
            )
            log_embed.set_footer(text="The Richmen's · Est. 2024")
            await log_channel.send(embed=log_embed, file=transcript_file)

        await thread.send(
            embed=discord.Embed(
                description=f"🔒 Ticket closed by {member.mention}. This thread will be archived.",
                colour=0xE74C3C,
            )
        )
        log.info(f"✅ [ACTION] Ticket #{thread.name} closed and archived by {member}")
        await thread.archive(locked=True)


class TicketsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        self.bot.add_view(OpenTicketButton())
        self.bot.add_view(TicketControlView())
        log.info("Ticket views registered.")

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