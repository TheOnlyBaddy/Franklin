# ============================================================
#  THE ARCHITECT BOT — cogs/utility.py
#  Member and staff utility commands
#
#  /suggest   — Members submit suggestions to a staff channel
#  /poll      — Staff creates a poll with reactions
#  /reminder  — Members set personal reminders
# ============================================================

import logging
import asyncio
from datetime import datetime, timedelta

import discord
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff

log = logging.getLogger("architect.utility")

# ── Channels ──────────────────────────────────────────────────
# Create a #suggestions channel in your Records Room and paste its ID here
CHANNEL_SUGGESTIONS = Channels.REPORTS_INBOX  # Using reports-inbox for now — update with suggestions channel ID


class UtilityCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # Active reminders: {(user_id, time): message}
        self._reminders: list = []

    # ── /suggest ──────────────────────────────────────────────

    @discord.slash_command(name="suggest", description="Submit a suggestion to the staff team.")
    async def suggest(
        self,
        ctx: discord.ApplicationContext,
        suggestion: discord.Option(str, "Your suggestion", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        channel = ctx.guild.get_channel(CHANNEL_SUGGESTIONS)
        if not channel:
            await ctx.respond("❌ Suggestions channel not found. Contact staff.", ephemeral=True)
            return

        embed = discord.Embed(
            title="💡  New Suggestion",
            description=suggestion,
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.add_field(name="Submitted by", value=f"{ctx.author.mention} (`{ctx.author.id}`)", inline=False)
        embed.set_footer(text="The Richmen's · Est. 2024")
        if ctx.author.display_avatar:
            embed.set_thumbnail(url=ctx.author.display_avatar.url)

        msg = await channel.send(embed=embed)

        # Add vote reactions
        await msg.add_reaction("✅")
        await msg.add_reaction("❌")
        await msg.add_reaction("🤷")

        await ctx.respond(
            "✅ Your suggestion has been submitted. Staff will review it shortly.",
            ephemeral=True,
        )
        log.info(f"{ctx.author} submitted a suggestion: {suggestion[:50]}")

    # ── /poll ─────────────────────────────────────────────────

    @discord.slash_command(
        name="poll",
        description="Create a poll with reactions. Staff only.",
        default_member_permissions=discord.Permissions(manage_messages=True),
    )
    @is_staff()
    async def poll(
        self,
        ctx: discord.ApplicationContext,
        question: discord.Option(str, "The poll question", required=True),
        option1: discord.Option(str, "Option 1", required=True),
        option2: discord.Option(str, "Option 2", required=True),
        option3: discord.Option(str, "Option 3 (optional)", required=False, default=None),
        option4: discord.Option(str, "Option 4 (optional)", required=False, default=None),
    ) -> None:
        await ctx.defer(ephemeral=False)

        options = [option1, option2]
        if option3:
            options.append(option3)
        if option4:
            options.append(option4)

        number_emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣"]

        embed = discord.Embed(
            title=f"📊  {question}",
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        description_lines = []
        for i, option in enumerate(options):
            description_lines.append(f"{number_emojis[i]}  {option}")

        embed.description = "\n\n".join(description_lines)
        embed.set_footer(text=f"Poll by {ctx.author.display_name} · The Richmen's")

        await ctx.respond(embed=embed)
        real_msg = await ctx.interaction.original_response()

        for i in range(len(options)):
            await real_msg.add_reaction(number_emojis[i])

        log.info(f"{ctx.author} created a poll: {question[:50]}")

    # ── /reminder ─────────────────────────────────────────────

    @discord.slash_command(name="reminder", description="Set a personal reminder. The bot will DM you.")
    async def reminder(
        self,
        ctx: discord.ApplicationContext,
        duration: discord.Option(str, "When to remind you: 10m, 1h, 2h, 1d", required=True),
        message: discord.Option(str, "What to remind you about", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        unit = duration[-1].lower()
        try:
            amount = int(duration[:-1])
        except ValueError:
            await ctx.respond("❌ Invalid format. Use: `10m`, `1h`, `2h`, `1d`", ephemeral=True)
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

        # Cap at 7 days
        if delta > timedelta(days=7):
            await ctx.respond("❌ Maximum reminder duration is 7 days.", ephemeral=True)
            return

        remind_at = datetime.utcnow() + delta

        await ctx.respond(
            f"✅ Reminder set! I'll DM you in **{duration}** about:\n> {message}",
            ephemeral=True,
        )

        # Schedule the reminder
        self.bot.loop.create_task(
            self._send_reminder(ctx.author, delta, message, remind_at)
        )
        log.info(f"Reminder set for {ctx.author} in {duration}: {message[:50]}")

    async def _send_reminder(
        self,
        user: discord.User,
        delta: timedelta,
        message: str,
        remind_at: datetime,
    ) -> None:
        await asyncio.sleep(delta.total_seconds())

        embed = discord.Embed(
            title="⏰  Reminder — The Richmen's",
            description=f"You asked me to remind you about:\n\n> {message}",
            colour=0xC9A84C,
            timestamp=remind_at,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")

        try:
            await user.send(embed=embed)
            log.info(f"Sent reminder to {user}: {message[:50]}")
        except discord.Forbidden:
            log.info(f"Could not DM reminder to {user} — DMs disabled")



    # ── /embed ────────────────────────────────────────────────

    @discord.slash_command(
        name="embed",
        description="Build and post a custom embed. Staff only.",
        default_member_permissions=discord.Permissions(manage_messages=True),
    )
    @is_staff()
    async def embed(
        self,
        ctx: discord.ApplicationContext,
        title: discord.Option(str, "Embed title", required=True),
        description: discord.Option(str, "Embed description", required=True),
        colour: discord.Option(str, "Hex colour e.g. C9A84C", required=False, default="C9A84C"),
        image_url: discord.Option(str, "Image URL (optional)", required=False, default=None),
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False, default=None),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = channel or ctx.channel

        try:
            colour_int = int(colour.strip("#"), 16)
        except ValueError:
            colour_int = 0xC9A84C

        e = discord.Embed(title=title, description=description, colour=colour_int)
        e.set_footer(text="The Richmen's · Est. 2024")
        if image_url:
            e.set_image(url=image_url)

        try:
            await target.send(embed=e)
            await ctx.respond(f"✅ Embed posted to {target.mention}.", ephemeral=True)
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to post in that channel.", ephemeral=True)

    # ── /dm ───────────────────────────────────────────────────

    @discord.slash_command(
        name="dm",
        description="Send an official DM to a member from the bot. Staff only.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    @is_staff()
    async def dm(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to DM", required=True),
        message: discord.Option(str, "Message to send", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        embed = discord.Embed(
            title="📬  Message from The Richmen's Staff",
            description=message,
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")

        try:
            await member.send(embed=embed)
            await ctx.respond(f"✅ DM sent to **{member.display_name}**.", ephemeral=True)
            log.info(f"{ctx.author} sent official DM to {member}: {message[:50]}")
        except discord.Forbidden:
            await ctx.respond(f"❌ Could not DM **{member.display_name}** — they may have DMs disabled.", ephemeral=True)

    # ── /pfp & /avatar ────────────────────────────────────────

    @discord.slash_command(
        name="pfp",
        description="Display a member's profile picture / avatar.",
    )
    async def pfp(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member whose PFP to view (default: yourself)", required=False, default=None),
    ) -> None:
        """Display high-resolution profile picture for a member."""
        await ctx.defer(ephemeral=False)

        target = member or ctx.author

        if not target.display_avatar:
            await ctx.respond("❌ Member does not have an avatar.", ephemeral=True)
            return

        avatar_url = target.display_avatar.with_size(1024).url

        embed = discord.Embed(
            title=f"🖼️  {target.display_name}'s Profile Picture",
            colour=0xC9A84C,
        )
        embed.set_image(url=avatar_url)

        png_url = target.display_avatar.with_format("png").with_size(1024).url
        jpg_url = target.display_avatar.with_format("jpeg").with_size(1024).url
        webp_url = target.display_avatar.with_format("webp").with_size(1024).url

        format_links = f"[PNG]({png_url}) • [JPG]({jpg_url}) • [WEBP]({webp_url})"
        if target.display_avatar.is_animated():
            gif_url = target.display_avatar.with_format("gif").with_size(1024).url
            format_links += f" • [GIF]({gif_url})"

        embed.description = f"**Download Formats:** {format_links}"
        embed.set_footer(text="The Richmen's Estate · Utility Core")

        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Open High-Res PFP", url=avatar_url, emoji="🖼️"))

        await ctx.respond(embed=embed, view=view)

    @discord.slash_command(
        name="avatar",
        description="Display a member's profile picture / avatar.",
    )
    async def avatar(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member whose avatar to view (default: yourself)", required=False, default=None),
    ) -> None:
        """Alias for /pfp command."""
        await self.pfp(ctx, member)


def setup(bot: discord.Bot):
    bot.add_cog(UtilityCog(bot))