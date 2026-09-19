# ============================================================
#  THE ARCHITECT BOT — cogs/admin.py
#  Staff utility commands for The Richmen's Estate
#
#  Commands:
#  /announce       — Post a formal announcement embed
#  /lock           — Lock a channel (members cannot send)
#  /unlock         — Unlock a channel
#  /slowmode       — Set slowmode on a channel
#  /setnick        — Change a member's nickname
#  /roleinfo       — Info about a role
#  /memberinfo     — Info about a member
#  /serverinfo     — Server stats overview
#  /botinfo        — Bot status and uptime
#  /sync           — Force sync slash commands (Godfather only)
#  /shutdown       — Cleanly shut down the bot (Godfather only)
# ============================================================

import asyncio
import logging
import os
import platform

from dataclasses import dataclass, field
from datetime import datetime, timezone

import discord
import config
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff, is_moderator, is_godfather, check_is_godfather
from utils.embeds import success, error, info, server_log
from database.db import get_session
from database.models import MemberXP, Warning
from sqlalchemy import select, func

log = logging.getLogger("architect.admin")

# ── Channels ──────────────────────────────────────────────────
CH_INCIDENT_LOGS = Channels.INCIDENT_LOGS

# ── Startup Time ──────────────────────────────────────────────
BOT_START_TIME = datetime.now(timezone.utc)

def has_stop_role(author: discord.User | discord.Member) -> bool:
    """Dynamically verify if member is server owner, Godfather, possesses top '.' role, or has an administrative shutdown role."""
    if not isinstance(author, discord.Member):
        return False
    if check_is_godfather(author):
        return True
    if author.guild and author.guild.owner_id == author.id:
        return True
    if getattr(author.guild_permissions, "administrator", False):
        return True
    # Check for highest '.' role or top-most role in guild hierarchy
    if any(role.name.strip() == "." for role in author.roles):
        return True
    if author.guild and author.guild.roles and author.top_role == author.guild.roles[-1]:
        return True
    # Check for custom backend stop role dynamically from env or role name
    stop_role_env = os.getenv("RESTRICTED_STOP_ROLE_ID", "")
    if stop_role_env and stop_role_env.isdigit():
        if any(role.id == int(stop_role_env) for role in author.roles):
            return True
    stop_role_names = (".", "backend stop", "stop control", "godfather", "the godfather")
    return any(any(name == role.name.strip().lower() or name in role.name.lower() for name in stop_role_names) for role in author.roles)



async def post_incident(guild: discord.Guild, embed: discord.Embed) -> None:
    channel = config.get_incident_log_channel(guild)
    if channel:
        try:
            await channel.send(embed=embed)
            log.info(f"  📋  Audit Logs      : Audit record successfully posted to #{channel.name}")
        except discord.HTTPException as e:
            log.error(f"  ❌  Audit Logs      : Failed to post audit record to #{channel.name} — {e}")
    else:
        log.warning("  ⚠️  Audit Logs      : Could not locate incident logs channel to post audit record")


def get_announcement_ping_role(guild: discord.Guild | None, target_role: discord.Role | None = None) -> str | None:
    """Find the announcement notification role ping or default to Announcements / Gentlemen."""
    if target_role:
        return target_role.mention

    ping_role_id = getattr(config.Roles, "PING_ANNOUNCEMENTS", None) or getattr(config.Roles, "GENTLEMEN", None)
    if ping_role_id and guild:
        role = guild.get_role(ping_role_id)
        if role:
            return role.mention
        return f"<@&{ping_role_id}>"

    if guild:
        for role in guild.roles:
            clean = role.name.lower()
            if "announcement" in clean:
                return role.mention

    return None


@dataclass
class AnnouncementConfig:
    """Centralized configuration state model for announcement creation session."""
    title: str = "Unspecified Title"
    content: str | None = None
    image_url: str | None = None
    image_file: discord.Attachment | None = None
    target_channel: discord.TextChannel | None = None
    extra_roles: list[discord.Role] = field(default_factory=list)
    author: discord.Member | None = None


def get_default_announcement_channel(guild: discord.Guild | None) -> discord.TextChannel | None:
    """Find default #announcements channel via config or fuzzy name matching."""
    if not guild:
        return None
    target_ch_id = getattr(config.Channels, "ANNOUNCEMENTS", None)
    if target_ch_id:
        ch = guild.get_channel(target_ch_id)
        if ch and isinstance(ch, discord.TextChannel):
            return ch
    for ch in guild.text_channels:
        clean = ch.name.lower().replace(" ", "-")
        if "announcement" in clean or "announcements" in clean or "updates" in clean:
            return ch
    return None


def build_announcement_preview_embed(config_data: AnnouncementConfig, guild: discord.Guild | None) -> discord.Embed:
    """Build the official preview embed for server announcements."""
    title_text = config_data.title if config_data.title else "Unspecified Title"
    desc_text = config_data.content if config_data.content else "*No content set yet. Click '📝 Edit Content' below to enter announcement text.*"

    embed = discord.Embed(
        title=f"📣  {title_text}",
        description=desc_text,
        colour=0xC9A84C,
        timestamp=datetime.now(timezone.utc),
    )

    author_name = config_data.author.display_name if config_data.author else "Staff"
    author_icon = config_data.author.display_avatar.url if (config_data.author and config_data.author.display_avatar) else discord.Embed.Empty
    embed.set_footer(
        text=f"Announced by {author_name} · The Richmen's",
        icon_url=author_icon,
    )

    if config_data.image_file:
        embed.set_image(url=f"attachment://{config_data.image_file.filename}")
    elif config_data.image_url:
        embed.set_image(url=config_data.image_url)

    return embed


def validate_announcement_config(config_data: AnnouncementConfig, guild: discord.Guild | None) -> tuple[bool, str]:
    """Validate announcement config before enabling publish button."""
    if not config_data.title or config_data.title.strip() == "" or config_data.title == "Unspecified Title":
        return False, "Title is required"
    if not config_data.content or config_data.content.strip() == "":
        return False, "Content text is required"
    if len(config_data.content) > 4000:
        return False, "Content exceeds 4000 characters limit"
    if config_data.image_url and not (config_data.image_url.startswith("http://") or config_data.image_url.startswith("https://")):
        return False, "Banner image URL must start with http:// or https://"
    target = config_data.target_channel or get_default_announcement_channel(guild)
    if not target:
        return False, "No valid target channel selected"
    if guild and guild.me:
        perms = target.permissions_for(guild.me)
        if not perms.send_messages or not perms.embed_links:
            return False, f"Bot lacks permissions to post in #{target.name}"
    return True, "Ready"


class EditAnnouncementModal(discord.ui.Modal):
    """Interactive modal for composing/editing announcement title, content, and image URL."""
    def __init__(self, config_data: AnnouncementConfig, parent_view: "AnnouncementSetupView"):
        super().__init__(title="📝 Edit Announcement")
        self.config_data = config_data
        self.parent_view = parent_view

        self.title_input = discord.ui.InputText(
            label="Announcement Title *",
            placeholder="e.g. Server Maintenance / Community Update",
            style=discord.InputTextStyle.short,
            required=True,
            max_length=256,
            value=config_data.title if config_data.title != "Unspecified Title" else "",
        )
        self.add_item(self.title_input)

        self.message_input = discord.ui.InputText(
            label="Announcement Content *",
            placeholder="Enter announcement text or markdown...",
            style=discord.InputTextStyle.paragraph,
            required=True,
            max_length=4000,
            value=config_data.content or "",
        )
        self.add_item(self.message_input)

        self.image_url_input = discord.ui.InputText(
            label="Banner Image URL (Optional)",
            placeholder="https://i.imgur.com/example.png",
            style=discord.InputTextStyle.short,
            required=False,
            max_length=500,
            value=config_data.image_url or "",
        )
        self.add_item(self.image_url_input)

    async def callback(self, interaction: discord.Interaction):
        self.config_data.title = self.title_input.value.strip() if self.title_input.value else "Unspecified Title"
        self.config_data.content = self.message_input.value.strip() if self.message_input.value else None
        self.config_data.image_url = self.image_url_input.value.strip() if self.image_url_input.value else None
        await self.parent_view.update_view(interaction)


class AnnouncementChannelSelect(discord.ui.Select):
    def __init__(self, config_data: AnnouncementConfig, default_channel: discord.TextChannel | None):
        self.config_data = config_data
        super().__init__(
            select_type=discord.ComponentType.channel_select,
            channel_types=[discord.ChannelType.text],
            placeholder="📺 Select Target Channel (Default: #announcements)",
            min_values=1,
            max_values=1,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if self.values and len(self.values) > 0:
            selected_ch = self.values[0]
            if isinstance(selected_ch, discord.TextChannel):
                self.config_data.target_channel = selected_ch
            elif interaction.guild:
                ch_obj = interaction.guild.get_channel(selected_ch.id)
                if isinstance(ch_obj, discord.TextChannel):
                    self.config_data.target_channel = ch_obj
        await self.view.update_view(interaction)


class AnnouncementRoleSelect(discord.ui.Select):
    def __init__(self, config_data: AnnouncementConfig):
        self.config_data = config_data
        super().__init__(
            select_type=discord.ComponentType.role_select,
            placeholder="🏷️ Select Notification Ping Roles (Default: @Announcements)",
            min_values=0,
            max_values=5,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild and self.values:
            roles = []
            for item in self.values:
                if isinstance(item, discord.Role):
                    roles.append(item)
                else:
                    r_obj = interaction.guild.get_role(item.id)
                    if r_obj:
                        roles.append(r_obj)
            self.config_data.extra_roles = roles
        else:
            self.config_data.extra_roles = []
        await self.view.update_view(interaction)


class AnnouncementPublishConfirmView(discord.ui.View):
    """Confirmation modal dialog before broadcasting announcement."""
    def __init__(self, setup_view: "AnnouncementSetupView"):
        super().__init__(timeout=120)
        self.setup_view = setup_view
        self.config_data = setup_view.config_data

    @discord.ui.button(label="🚀 Confirm & Broadcast", style=discord.ButtonStyle.success, custom_id="confirm_publish", row=0)
    async def confirm_publish(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        target = self.config_data.target_channel or get_default_announcement_channel(interaction.guild) or interaction.channel

        if not target or not isinstance(target, discord.TextChannel):
            await interaction.followup.send("❌ Target channel invalid or inaccessible.", ephemeral=True)
            return

        embed = build_announcement_preview_embed(self.config_data, interaction.guild)

        file = None
        if self.config_data.image_file:
            try:
                file = await self.config_data.image_file.to_file()
                embed.set_image(url=f"attachment://{file.filename}")
            except Exception as e:
                log.warning(f"  ⚠️  Staff Action    : Could not convert image attachment — {e}")
        elif self.config_data.image_url:
            embed.set_image(url=self.config_data.image_url)

        if self.config_data.extra_roles:
            content = " ".join([r.mention for r in self.config_data.extra_roles])
        else:
            content = get_announcement_ping_role(interaction.guild)

        try:
            kwargs = {
                "content": content,
                "embed": embed,
                "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=True),
            }
            if file:
                kwargs["file"] = file

            await target.send(**kwargs)
            await interaction.followup.send(f"✅ Announcement posted successfully to {target.mention}!", ephemeral=True)
            log.info(f"  🛠️  Staff Action    : @{interaction.user.name} posted announcement to #{target.name}: '{self.config_data.title}'")

            # Disable controls on main setup view
            self.setup_view.disable_all_items()
            published_content = (
                "📢 **ANNOUNCEMENT CONTROL CENTER**\n"
                f"🎉 **ANNOUNCEMENT PUBLISHED** by {interaction.user.mention} in {target.mention}!\n\n"
                f"**Title:** {self.config_data.title}\n"
                f"**Target Channel:** {target.mention}\n"
                f"**Target Pings:** {content or 'None'}"
            )
            try:
                if self.setup_view.message:
                    await self.setup_view.message.edit(content=published_content, embed=embed, view=self.setup_view)
            except Exception:
                pass
            self.stop()
        except discord.Forbidden:
            log.error(f"  ❌  Command Failed  : /announce by @{interaction.user.name} — Bot lacks permission to post in #{target.name}")
            await interaction.followup.send("❌ Missing permissions to post in target channel.", ephemeral=True)
        except Exception as e:
            log.error(f"  ❌  Command Failed  : /announce by @{interaction.user.name} — {e}")
            await interaction.followup.send(f"❌ Failed to post announcement: {e}", ephemeral=True)

    @discord.ui.button(label="❌ Cancel", style=discord.ButtonStyle.secondary, custom_id="cancel_publish", row=0)
    async def cancel_publish(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.send_message("❌ Announcement broadcast cancelled.", ephemeral=True)
        self.stop()


class AnnouncementSetupView(discord.ui.View):
    """Interactive control center view for creating and publishing server announcements."""
    def __init__(self, config_data: AnnouncementConfig, author: discord.Member):
        super().__init__(timeout=900)
        self.config_data = config_data
        self.author = author
        self.message: discord.InteractionMessage | None = None

        default_ch = config_data.target_channel or get_default_announcement_channel(author.guild)
        if default_ch and not config_data.target_channel:
            config_data.target_channel = default_ch

        self.channel_select = AnnouncementChannelSelect(config_data, default_ch)
        self.role_select = AnnouncementRoleSelect(config_data)

        self.add_item(self.channel_select)
        self.add_item(self.role_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(
                "❌ Only the command author can control this Announcement Control Center session.",
                ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="📝 Edit Content", style=discord.ButtonStyle.secondary, custom_id="announcement_edit_content", row=2)
    async def edit_content(self, button: discord.ui.Button, interaction: discord.Interaction):
        modal = EditAnnouncementModal(self.config_data, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="❌ Cancel", style=discord.ButtonStyle.danger, custom_id="announcement_cancel_setup", row=2)
    async def cancel_setup(self, button: discord.ui.Button, interaction: discord.Interaction):
        self.disable_all_items()
        content = "❌ **Announcement setup session cancelled.**"
        await interaction.response.edit_message(content=content, embed=None, view=self)
        self.stop()

    @discord.ui.button(label="🚀 Publish Announcement", style=discord.ButtonStyle.success, custom_id="announcement_publish_btn", row=3)
    async def publish_announcement(self, button: discord.ui.Button, interaction: discord.Interaction):
        is_valid, reason = validate_announcement_config(self.config_data, interaction.guild)
        if not is_valid:
            await interaction.response.send_message(f"❌ Cannot publish announcement: {reason}", ephemeral=True)
            return

        target = self.config_data.target_channel or get_default_announcement_channel(interaction.guild) or interaction.channel
        pings_str = ", ".join([r.mention for r in self.config_data.extra_roles]) if self.config_data.extra_roles else (get_announcement_ping_role(interaction.guild) or "@Announcements")

        confirm_embed = discord.Embed(
            title="🚀  READY TO PUBLISH ANNOUNCEMENT?",
            description=(
                f"**Target Channel:** {target.mention}\n"
                f"**Title:** {self.config_data.title}\n"
                f"**Notification Pings:** {pings_str}\n\n"
                "Please confirm to broadcast this announcement to the target channel."
            ),
            colour=0x2ECC71,
        )
        confirm_view = AnnouncementPublishConfirmView(self)
        await interaction.response.send_message(embed=confirm_embed, view=confirm_view, ephemeral=True)

    async def update_view(self, interaction: discord.Interaction):
        is_valid, reason = validate_announcement_config(self.config_data, interaction.guild)

        for item in self.children:
            if isinstance(item, discord.ui.Button) and item.custom_id == "announcement_publish_btn":
                item.disabled = not is_valid

        embed = build_announcement_preview_embed(self.config_data, interaction.guild)

        target_ch_str = self.config_data.target_channel.mention if self.config_data.target_channel else "#announcements (Default)"
        if self.config_data.extra_roles:
            pings_str = ", ".join([r.mention for r in self.config_data.extra_roles])
        else:
            pings_str = get_announcement_ping_role(interaction.guild) or "@Announcements"

        status_indicator = "🟢 **READY TO LAUNCH**" if is_valid else f"⚠️ **INCOMPLETE** — {reason}"

        header_text = (
            "📢 **ANNOUNCEMENT CONTROL CENTER**\n"
            "*Review your server announcement before publishing*\n\n"
            f"**Status:** {status_indicator}\n"
            f"**Target Channel:** {target_ch_str}\n"
            f"**Target Pings:** {pings_str}"
        )

        if interaction.response.is_done():
            await interaction.followup.edit_message(message_id=interaction.message.id, content=header_text, embed=embed, view=self)
        else:
            await interaction.response.edit_message(content=header_text, embed=embed, view=self)


class AdminCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    # ── /announce ─────────────────────────────────────────────

    @discord.slash_command(
        name="announce",
        description="Launch Announcement Control Center to compose and post an announcement. Soldier+ only.",
        default_member_permissions=discord.Permissions(mention_everyone=True),
    )
    @is_staff()
    async def announce(
        self,
        ctx: discord.ApplicationContext,
        image: discord.Option(discord.Attachment, "Image or banner attachment (optional)", required=False, default=None),
    ) -> None:
        config_data = AnnouncementConfig(
            author=ctx.author if isinstance(ctx.author, discord.Member) else None,
            image_file=image,
        )

        setup_view = AnnouncementSetupView(config_data=config_data, author=ctx.author)
        embed = build_announcement_preview_embed(config_data, ctx.guild)

        is_valid, reason = validate_announcement_config(config_data, ctx.guild)
        for item in setup_view.children:
            if isinstance(item, discord.ui.Button) and item.custom_id == "announcement_publish_btn":
                item.disabled = not is_valid

        target_ch_str = config_data.target_channel.mention if config_data.target_channel else "#announcements (Default)"
        pings_str = get_announcement_ping_role(ctx.guild) or "@Announcements"
        status_indicator = "🟢 **READY TO LAUNCH**" if is_valid else f"⚠️ **INCOMPLETE** — {reason}"

        header_text = (
            "📢 **ANNOUNCEMENT CONTROL CENTER**\n"
            "*Review your server announcement before publishing*\n\n"
            f"**Status:** {status_indicator}\n"
            f"**Target Channel:** {target_ch_str}\n"
            f"**Target Pings:** {pings_str}"
        )

        response = await ctx.respond(content=header_text, embed=embed, view=setup_view, ephemeral=True)
        if isinstance(response, discord.Interaction):
            msg = await response.original_response()
            setup_view.message = msg

    # ── /lock ─────────────────────────────────────────────────

    @discord.slash_command(
        name="lock",
        description="Lock a channel to prevent member messages. Soldier+ only.",
        default_member_permissions=discord.Permissions(manage_channels=True),
    )
    @is_staff()
    async def lock(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to lock (default: current)", required=False),
        reason: discord.Option(str, "Reason for lock", required=False, default="No reason provided"),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = channel or ctx.channel
        everyone = ctx.guild.default_role

        try:
            await target.set_permissions(everyone, send_messages=False, reason=reason)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"  ❌  Command Failed  : /lock by @{ctx.author.name} — Bot lacks permission to lock #{target.name}")
            await ctx.respond("❌ Missing permissions to lock that channel.", ephemeral=True)
            return

        lock_embed = discord.Embed(
            title="🔒  Channel Locked",
            description=f"This channel has been locked by staff.\n**Reason:** {reason}",
            colour=0xE74C3C,
        )
        lock_embed.set_footer(text="The Richmen's · Est. 2024")
        await target.send(embed=lock_embed)

        log_embed = server_log(
            "Channel Locked",
            f"**Channel:** {target.mention}\n**By:** {ctx.author.mention}\n**Reason:** {reason}",
            0xE74C3C,
        )
        await post_incident(ctx.guild, log_embed)
        await ctx.respond(f"✅ {target.mention} locked.", ephemeral=True)
        log.info(f"  🛠️  Staff Action    : @{ctx.author.name} locked #{target.name} — {reason}")

    # ── /unlock ───────────────────────────────────────────────

    @discord.slash_command(
        name="unlock",
        description="Unlock a previously locked channel. Soldier+ only.",
        default_member_permissions=discord.Permissions(manage_channels=True),
    )
    @is_staff()
    async def unlock(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to unlock (default: current)", required=False),
        reason: discord.Option(str, "Reason", required=False, default="No reason provided"),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = channel or ctx.channel
        everyone = ctx.guild.default_role

        try:
            await target.set_permissions(everyone, send_messages=None, reason=reason)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"  ❌  Command Failed  : /unlock by @{ctx.author.name} — Bot lacks permission to unlock #{target.name}")
            await ctx.respond("❌ Missing permissions to unlock that channel.", ephemeral=True)
            return

        unlock_embed = discord.Embed(
            title="🔓  Channel Unlocked",
            description="This channel has been unlocked. You may speak freely.",
            colour=0x2ECC71,
        )
        unlock_embed.set_footer(text="The Richmen's · Est. 2024")
        await target.send(embed=unlock_embed)

        log_embed = server_log(
            "Channel Unlocked",
            f"**Channel:** {target.mention}\n**By:** {ctx.author.mention}\n**Reason:** {reason}",
            0x2ECC71,
        )
        await post_incident(ctx.guild, log_embed)
        await ctx.respond(f"✅ {target.mention} unlocked.", ephemeral=True)
        log.info(f"  🛠️  Staff Action    : @{ctx.author.name} unlocked #{target.name} — {reason}")

    # ── /slowmode ─────────────────────────────────────────────

    @discord.slash_command(
        name="slowmode",
        description="Set slowmode on a channel. Soldier+ only.",
        default_member_permissions=discord.Permissions(manage_channels=True),
    )
    @is_staff()
    async def slowmode(
        self,
        ctx: discord.ApplicationContext,
        seconds: discord.Option(int, "Slowmode in seconds (0 to disable, max 21600)", required=True),
        channel: discord.Option(discord.TextChannel, "Channel (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = channel or ctx.channel
        seconds = max(0, min(seconds, 21600))

        try:
            await target.edit(slowmode_delay=seconds)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"  ❌  Command Failed  : /slowmode by @{ctx.author.name} — Bot lacks permission to set slowmode in #{target.name}")
            await ctx.respond("❌ Missing permissions.", ephemeral=True)
            return

        if seconds == 0:
            await ctx.respond(f"✅ Slowmode disabled in {target.mention}.", ephemeral=True)
        else:
            await ctx.respond(f"✅ Slowmode set to **{seconds}s** in {target.mention}.", ephemeral=True)
        log.info(f"  🛠️  Staff Action    : @{ctx.author.name} set slowmode to {seconds}s in #{target.name}")

    # ── /setnick ──────────────────────────────────────────────

    @discord.slash_command(
        name="setnick",
        description="Change a member's nickname. Soldier+ only.",
        default_member_permissions=discord.Permissions(manage_nicknames=True),
    )
    @is_staff()
    async def setnick(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to rename", required=True),
        nickname: discord.Option(str, "New nickname (leave empty to reset)", required=False, default=None),
    ) -> None:
        await ctx.defer(ephemeral=True)

        try:
            await member.edit(nick=nickname)
        except discord.Forbidden:
            ctx.action_denied = True
            log.error(f"  ❌  Command Failed  : /setnick by @{ctx.author.name} on @{member.name} — Bot lacks permission")
            await ctx.respond("❌ Cannot change nickname for this member — they may outrank the bot.", ephemeral=True)
            return

        if nickname:
            await ctx.respond(f"✅ **{member.display_name}**'s nickname set to **{nickname}**.", ephemeral=True)
            log.info(f"  🛠️  Staff Action    : @{ctx.author.name} changed @{member.name}'s nickname to '{nickname}'")
        else:
            await ctx.respond(f"✅ **{member.name}**'s nickname reset.", ephemeral=True)
            log.info(f"  🛠️  Staff Action    : @{ctx.author.name} reset @{member.name}'s nickname")

    # ── /memberinfo ───────────────────────────────────────────

    @discord.slash_command(
        name="memberinfo",
        description="View detailed info about a member.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    @is_staff()
    async def memberinfo(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to inspect", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = member or ctx.author

        # Fetch XP and warnings from DB
        async with await get_session() as session:
            xp_result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == target.id,
                )
            )
            xp_record = xp_result.scalar_one_or_none()

            warn_result = await session.execute(
                select(func.count()).where(
                    Warning.guild_id == ctx.guild.id,
                    Warning.user_id == target.id,
                )
            )
            warn_count = warn_result.scalar()

        embed = discord.Embed(
            title=f"👤  {target.display_name}",
            colour=target.colour if target.colour.value else 0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.set_thumbnail(url=target.display_avatar.url if target.display_avatar else discord.Embed.Empty)

        embed.add_field(
            name="Account",
            value=(
                f"**ID:** `{target.id}`\n"
                f"**Created:** <t:{int(target.created_at.timestamp())}:R>\n"
                f"**Joined:** <t:{int(target.joined_at.timestamp())}:R>"
            ),
            inline=True,
        )
        embed.add_field(
            name="Standing",
            value=(
                f"**Warnings:** {warn_count}/5\n"
                f"**Level:** {xp_record.current_level if xp_record else 0}\n"
                f"**Total XP:** {xp_record.total_xp if xp_record else 0:,}"
            ),
            inline=True,
        )

        roles = [r.mention for r in reversed(target.roles) if r.name != "@everyone"]
        embed.add_field(
            name=f"Roles ({len(roles)})",
            value=" ".join(roles[:10]) + ("..." if len(roles) > 10 else "") if roles else "None",
            inline=False,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── /roleinfo ─────────────────────────────────────────────

    @discord.slash_command(
        name="roleinfo",
        description="View info about a role.",
        default_member_permissions=discord.Permissions(manage_roles=True),
    )
    @is_staff()
    async def roleinfo(
        self,
        ctx: discord.ApplicationContext,
        role: discord.Option(discord.Role, "Role to inspect", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        embed = discord.Embed(
            title=f"🏷️  {role.name}",
            colour=role.colour if role.colour.value else 0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.add_field(name="ID", value=f"`{role.id}`", inline=True)
        embed.add_field(name="Members", value=str(len(role.members)), inline=True)
        embed.add_field(name="Colour", value=f"`#{role.colour.value:06X}`", inline=True)
        embed.add_field(name="Hoisted", value=str(role.hoist), inline=True)
        embed.add_field(name="Mentionable", value=str(role.mentionable), inline=True)
        embed.add_field(name="Position", value=str(role.position), inline=True)
        embed.add_field(
            name="Created",
            value=f"<t:{int(role.created_at.timestamp())}:R>",
            inline=False,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── /serverinfo ───────────────────────────────────────────

    @discord.slash_command(name="serverinfo", description="View server stats and overview.")
    async def serverinfo(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

        guild = ctx.guild
        bots    = sum(1 for m in guild.members if m.bot)
        humans  = guild.member_count - bots
        online  = sum(1 for m in guild.members if m.status != discord.Status.offline and not m.bot)

        embed = discord.Embed(
            title=f"🏛️  {guild.name}",
            description=guild.description or "The Richmen's Estate — Luxury Multi-Community Hub",
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        if guild.banner:
            embed.set_image(url=guild.banner.url)

        embed.add_field(
            name="Members",
            value=f"**Total:** {guild.member_count}\n**Humans:** {humans}\n**Bots:** {bots}\n**Online:** {online}",
            inline=True,
        )
        embed.add_field(
            name="Channels",
            value=(
                f"**Text:** {len(guild.text_channels)}\n"
                f"**Voice:** {len(guild.voice_channels)}\n"
                f"**Categories:** {len(guild.categories)}"
            ),
            inline=True,
        )
        embed.add_field(
            name="Server",
            value=(
                f"**Owner:** {guild.owner.mention if guild.owner else 'Unknown'}\n"
                f"**Boost Level:** {guild.premium_tier}\n"
                f"**Boosts:** {guild.premium_subscription_count}\n"
                f"**Roles:** {len(guild.roles)}"
            ),
            inline=True,
        )
        embed.add_field(
            name="Created",
            value=f"<t:{int(guild.created_at.timestamp())}:R>",
            inline=False,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /botinfo ──────────────────────────────────────────────

    @discord.slash_command(name="botinfo", description="View Architect Bot status and uptime.")
    async def botinfo(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

        uptime = datetime.now(timezone.utc) - BOT_START_TIME
        hours, remainder = divmod(int(uptime.total_seconds()), 3600)
        minutes, seconds = divmod(remainder, 60)

        embed = discord.Embed(
            title="⚙️  The Architect Bot",
            description="Master controller of The Richmen's Estate.",
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        if self.bot.user and self.bot.user.display_avatar:
            embed.set_thumbnail(url=self.bot.user.display_avatar.url)

        embed.add_field(
            name="Uptime",
            value=f"{hours}h {minutes}m {seconds}s",
            inline=True,
        )
        embed.add_field(
            name="Latency",
            value=f"{round(self.bot.latency * 1000)}ms",
            inline=True,
        )
        embed.add_field(
            name="Cogs Loaded",
            value=str(len(self.bot.cogs)),
            inline=True,
        )
        embed.add_field(
            name="Environment",
            value=(
                f"**Python:** {platform.python_version()}\n"
                f"**Pycord:** {discord.__version__}\n"
                f"**OS:** {platform.system()}"
            ),
            inline=True,
        )
        embed.add_field(
            name="Guilds",
            value=str(len(self.bot.guilds)),
            inline=True,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /reset ───────────────────────────────────────────────

    @discord.slash_command(
        name="reset",
        description="Reset server by clearing all message contents. Godfather only.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    @is_godfather()
    async def reset(self, ctx: discord.ApplicationContext) -> None:
        """
        Securely reset the server by purging all channel messages.
        Includes full dual-button confirm dialog.
        """
        class ConfirmResetView(discord.ui.View):
            def __init__(self, cog):
                super().__init__(timeout=60)
                self.cog = cog
                
            @discord.ui.button(label="Yes, Reset Server", style=discord.ButtonStyle.danger, emoji="⚠️")
            async def confirm(self, button: discord.ui.Button, interaction: discord.Interaction):
                if interaction.user.id != ctx.author.id:
                    await interaction.response.send_message("❌ This confirmation is not for you.", ephemeral=True)
                    return
                    
                # Edit original message immediately to remove buttons and show initial progress state
                init_embed = discord.Embed(
                    title="⏳  SERVER RESET IN PROGRESS",
                    description="Initializing channel purge sequence... Please wait.",
                    colour=0xFEE75C,
                )
                await interaction.response.edit_message(embed=init_embed, view=None)
                
                log.info(f"  🚨  Server Reset    : Server reset initiated by @{ctx.author.name} ({ctx.author.id}) in guild '{interaction.guild.name}'")

                import time
                last_edit_time = [0.0]

                async def progress_update(channel_name: str, current_idx: int, total_count: int):
                    now = time.time()
                    # Throttle Discord API edits (at most once every 1.5s or on final channel)
                    if now - last_edit_time[0] >= 1.5 or current_idx == total_count:
                        last_edit_time[0] = now
                        pct = int((current_idx / total_count) * 100)
                        filled = pct // 10
                        bar = "█" * filled + "░" * (10 - filled)
                        
                        prog_embed = discord.Embed(
                            title="⏳  SERVER RESET IN PROGRESS",
                            description=(
                                f"Currently Purging: **#{channel_name}** ({current_idx}/{total_count})\n\n"
                                f"`[{bar}]` **{pct}%**\n\n"
                                f"*(Please stay on this page. All channels are being purged safely.)*"
                            ),
                            colour=0xFEE75C,
                        )
                        prog_embed.set_footer(text="The Richmen's Estate · Executive Reset")
                        try:
                            await interaction.edit_original_response(embed=prog_embed, view=None)
                        except Exception as e:
                            log.debug(f"Failed to update reset progress embed: {e}")

                from utils.reboot_cleaner import perform_server_reboot
                results = await perform_server_reboot(interaction.guild, progress_callback=progress_update)
                
                log.info(f"  ✅  Server Reset    : Server reset completed by @{ctx.author.name} — cleared {len(results)} channels")

                total_purged_messages = sum(count for count in results.values() if count > 0)
                denied_count = sum(1 for count in results.values() if count == -1)
                
                short_summary = (
                    f"• **Total Channels Scanned:** `{len(results)}` channels\n"
                    f"• **Total Messages Removed:** `{total_purged_messages}` messages\n"
                    f"• **Permission Denied Errors:** `{denied_count}`\n"
                    f"• **System Status:** `100% Reset & Reinitialized`"
                )
                
                # Log incident with detailed channel breakdown to incident-logs
                full_summary = []
                for ch_name, count in results.items():
                    if count >= 0:
                        full_summary.append(f"• **{ch_name}**: Cleared {count} messages")
                    elif count == -1:
                        full_summary.append(f"• **{ch_name}**: ❌ Permission Denied")
                    else:
                        full_summary.append(f"• **{ch_name}**: ⚠️ Error occurred")
                        
                full_summary_text = "\n".join(full_summary[:25]) + ("\n...and more channels" if len(full_summary) > 25 else "")
                
                log_embed = server_log(
                    "Server Reset Cleared",
                    f"**By:** {ctx.author.mention}\n**Channels Cleared:** {len(results)}\n**Messages Removed:** {total_purged_messages}\n\n{full_summary_text}",
                    0xE74C3C,
                )
                await post_incident(ctx.guild, log_embed)
                
                # Final edit on the EXACT same message with short summary
                final_embed = discord.Embed(
                    title="✅  SERVER RESET COMPLETE",
                    description=f"All **{len(results)}** channels have been purged and cleared successfully.\n\n**Purge Summary:**\n{short_summary}",
                    colour=0x2ECC71,
                )
                final_embed.set_footer(text="The Richmen's Estate · Executive Reset", icon_url=ctx.guild.icon.url if ctx.guild.icon else None)
                
                try:
                    await interaction.edit_original_response(embed=final_embed, view=None)
                except Exception:
                    pass
                self.stop()
                
            @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
            async def cancel(self, button: discord.ui.Button, interaction: discord.Interaction):
                if interaction.user.id != ctx.author.id:
                    await interaction.response.send_message("❌ This confirmation is not for you.", ephemeral=True)
                    return
                cancel_embed = discord.Embed(
                    title="❌  SERVER RESET CANCELLED",
                    description="No channels or messages were deleted.",
                    colour=0xED4245,
                )
                await interaction.response.edit_message(embed=cancel_embed, view=None)
                self.stop()
                
        embed = discord.Embed(
            title="⚠️  CRITICAL WARNING: SERVER RESET",
            description=(
                "**You are about to clear the message history of ALL text channels.**\n\n"
                "• This **will not** delete or nuke any channels.\n"
                "• All permissions, channel IDs, webhooks, and settings will remain completely intact.\n"
                "• **ALL messages and chat logs will be permanently deleted.** This action is irreversible.\n\n"
                "Are you absolutely sure you want to proceed?"
            ),
            colour=0xE74C3C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, view=ConfirmResetView(self), ephemeral=True)

    # ── /stop ─────────────────────────────────────────────────

    @discord.slash_command(
        name="stop",
        description="Backend platform shutdown control. Restricted role required.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    async def stop(self, ctx: discord.ApplicationContext) -> None:
        """
        Backend platform shutdown control.
        Restricted to The Godfather, Server Owner, or designated backend administrator.
        Provides interactive dropdown choice between all Render cloud nodes and Local hosting.
        """
        # Strict requirement check — Godfather, Owner, or special backend stop role required
        if not has_stop_role(ctx.author):
            log.warning(f"  🚫  Access Denied   : Unauthorized /stop attempt by @{ctx.author.name} ({ctx.author.id})")
            await ctx.respond(
                "❌ **Access Denied.** You must be The Godfather, Server Owner, or authorized administrator to use this backend shutdown control.",
                ephemeral=True
            )
            return

        class StopPlatformSelect(discord.ui.Select):
            def __init__(self, cog: "AdminCog"):
                options = [
                    discord.SelectOption(
                        label="Render Main (Account 1)",
                        value="render-main",
                        description="Suspend render-main container service via Render API",
                        emoji="☁️",
                    ),
                    discord.SelectOption(
                        label="Render Secondary (Account 2)",
                        value="render-secondary",
                        description="Suspend render-secondary container service via Render API",
                        emoji="☁️",
                    ),
                    discord.SelectOption(
                        label="Render Baddy (Account 3)",
                        value="render-baddy",
                        description="Suspend render-baddy container service via Render API",
                        emoji="☁️",
                    ),
                    discord.SelectOption(
                        label="Render Micheal (Account 4)",
                        value="render-micheal",
                        description="Suspend render-micheal container service via Render API",
                        emoji="☁️",
                    ),
                    discord.SelectOption(
                        label="All Render Cloud Nodes",
                        value="all-render",
                        description="Suspend ALL 4 Render account services via API",
                        emoji="🌐",
                    ),
                    discord.SelectOption(
                        label="Local Host Machine",
                        value="local",
                        description="Terminate Python bot process on local machine",
                        emoji="💻",
                    ),
                ]
                super().__init__(
                    placeholder="Select hosting platform/instance to stop...",
                    min_values=1,
                    max_values=1,
                    options=options,
                    row=0,
                )
                self.cog = cog

            async def callback(self, interaction: discord.Interaction):
                if not has_stop_role(interaction.user):
                    await interaction.response.send_message("❌ **Access Denied.** Restricted role required.", ephemeral=True)
                    return

                selected = self.values[0]
                await interaction.response.defer(ephemeral=True)

                if selected == "local":
                    await interaction.followup.send(
                        "🛑 **Initiating Local Process Shutdown...** Closing bot instance on local host machine.",
                        ephemeral=True
                    )
                    self.view.stop()
                    await asyncio.sleep(1.5)
                    await self.cog.bot.close()

                elif selected == "all-render":
                    from database.failover import suspend_render_service
                    nodes = ["render-main", "render-secondary", "render-baddy", "render-micheal"]
                    results = []
                    for node in nodes:
                        try:
                            res = await suspend_render_service(node)
                            results.append(f"• **{node}**: {'✅ Successfully Suspended' if res else '⚠️ Failed / Unconfigured'}")
                        except Exception as e:
                            results.append(f"• **{node}**: ❌ Error ({e})")

                    res_msg = "\n".join(results)
                    await interaction.followup.send(
                        f"🔴 **Global Render Shutdown Summary:**\n{res_msg}\n\n🛑 Closing local process instance...",
                        ephemeral=True
                    )
                    self.view.stop()
                    await asyncio.sleep(1.5)
                    await self.cog.bot.close()

                else:
                    from database.failover import suspend_render_service
                    try:
                        res = await suspend_render_service(selected)
                        status_str = f"✅ **Successfully Suspended!** Render service `{selected}` has been suspended via API." if res else f"⚠️ API call returned false or service ID for `{selected}` not found."
                    except Exception as e:
                        status_str = f"❌ Error: {e}"

                    await interaction.followup.send(
                        f"🛑 **Render ({selected}) Shutdown Result:**\n{status_str}\n\nClosing process instance...",
                        ephemeral=True
                    )
                    self.view.stop()
                    await asyncio.sleep(1.5)
                    await self.cog.bot.close()

        class StopPlatformView(discord.ui.View):
            def __init__(self, cog: "AdminCog"):
                super().__init__(timeout=60)
                self.cog = cog
                self.add_item(StopPlatformSelect(cog))

            @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️", row=1)
            async def cancel(self, button: discord.ui.Button, interaction: discord.Interaction):
                if not has_stop_role(interaction.user):
                    await interaction.response.send_message("❌ **Access Denied.** Restricted role required.", ephemeral=True)
                    return
                await interaction.response.send_message("❌ **Backend shutdown operation cancelled.**", ephemeral=True)
                self.stop()

        embed = discord.Embed(
            title="🛑  BACKEND PLATFORM SHUTDOWN CONTROL",
            description=(
                "**Select the target hosting platform or node to stop:**\n\n"
                "• **☁️ Render Main (Account 1)**: Suspend render-main cloud container service.\n"
                "• **☁️ Render Secondary (Account 2)**: Suspend render-secondary cloud container service.\n"
                "• **☁️ Render Baddy (Account 3)**: Suspend render-baddy cloud container service.\n"
                "• **☁️ Render Micheal (Account 4)**: Suspend render-micheal cloud container service.\n"
                "• **🌐 All Render Cloud Nodes**: Suspend services across ALL 4 Render accounts.\n"
                "• **💻 Local (Host Machine)**: Gracefully terminate local Python bot process.\n\n"
                "*Notice: Restricted exclusively to authorized server administrators. Visible ONLY to you.*"
            ),
            colour=0x95A5A6,
        )
        embed.set_footer(text="The Richmen's · System Backend Control")
        await ctx.respond(embed=embed, view=StopPlatformView(self), ephemeral=True)

    # ── /start ────────────────────────────────────────────────

    @discord.slash_command(
        name="start",
        description="Backend platform startup and cloud node resume control. Restricted role required.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    async def start(self, ctx: discord.ApplicationContext) -> None:
        """
        Backend platform startup & resume control.
        Restricted to The Godfather, Server Owner, or designated backend administrator.
        Provides interactive dropdown choice between all Render cloud nodes and Local hosting.
        """
        if not has_stop_role(ctx.author):
            log.warning(f"  🚫  Access Denied   : Unauthorized /start attempt by @{ctx.author.name} ({ctx.author.id})")
            await ctx.respond(
                "❌ **Access Denied.** You must be The Godfather, Server Owner, or authorized administrator to use this backend startup control.",
                ephemeral=True
            )
            return

        class StartPlatformSelect(discord.ui.Select):
            def __init__(self, cog: "AdminCog"):
                options = [
                    discord.SelectOption(
                        label="Render Main (Account 1)",
                        value="render-main",
                        description="Resume render-main container service via Render API",
                        emoji="🟢",
                    ),
                    discord.SelectOption(
                        label="Render Secondary (Account 2)",
                        value="render-secondary",
                        description="Resume render-secondary container service via Render API",
                        emoji="🟢",
                    ),
                    discord.SelectOption(
                        label="Render Baddy (Account 3)",
                        value="render-baddy",
                        description="Resume render-baddy container service via Render API",
                        emoji="🟢",
                    ),
                    discord.SelectOption(
                        label="Render Micheal (Account 4)",
                        value="render-micheal",
                        description="Resume render-micheal container service via Render API",
                        emoji="🟢",
                    ),
                    discord.SelectOption(
                        label="All Render Cloud Nodes",
                        value="all-render",
                        description="Resume ALL 4 Render account services via API",
                        emoji="🌐",
                    ),
                    discord.SelectOption(
                        label="Local Host Machine",
                        value="local",
                        description="Launch / restart Python bot process on local machine",
                        emoji="💻",
                    ),
                ]
                super().__init__(
                    placeholder="Select hosting platform/instance to start or resume...",
                    min_values=1,
                    max_values=1,
                    options=options,
                    row=0,
                )
                self.cog = cog

            async def callback(self, interaction: discord.Interaction):
                if not has_stop_role(interaction.user):
                    await interaction.response.send_message("❌ **Access Denied.** Restricted role required.", ephemeral=True)
                    return

                selected = self.values[0]
                await interaction.response.defer(ephemeral=True)

                if selected == "local":
                    try:
                        import subprocess, sys
                        subprocess.Popen([sys.executable, "main.py"], cwd=os.getcwd())
                        await interaction.followup.send(
                            "🚀 **Initiating Local Process Startup...** Spawned bot process instance on local host machine.",
                            ephemeral=True
                        )
                    except Exception as e:
                        await interaction.followup.send(f"❌ Failed to launch local process: {e}", ephemeral=True)
                    self.view.stop()

                elif selected == "all-render":
                    from database.failover import resume_render_service
                    nodes = ["render-main", "render-secondary", "render-baddy", "render-micheal"]
                    results = []
                    for node in nodes:
                        try:
                            res = await resume_render_service(node)
                            results.append(f"• **{node}**: {'🟢 Successfully Resumed' if res else '⚠️ Failed / Unconfigured'}")
                        except Exception as e:
                            results.append(f"• **{node}**: ❌ Error ({e})")

                    res_msg = "\n".join(results)
                    await interaction.followup.send(
                        f"🟢 **Global Render Resume Summary:**\n{res_msg}",
                        ephemeral=True
                    )
                    self.view.stop()

                else:
                    from database.failover import resume_render_service
                    try:
                        res = await resume_render_service(selected)
                        status_str = f"🟢 **Successfully Resumed!** Render service `{selected}` has been waked up via API." if res else f"⚠️ API call returned false or service ID for `{selected}` not found."
                    except Exception as e:
                        status_str = f"❌ Error: {e}"

                    await interaction.followup.send(
                        f"🟢 **Render ({selected}) Startup Result:**\n{status_str}",
                        ephemeral=True
                    )
                    self.view.stop()

        class StartPlatformView(discord.ui.View):
            def __init__(self, cog: "AdminCog"):
                super().__init__(timeout=60)
                self.cog = cog
                self.add_item(StartPlatformSelect(cog))

            @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️", row=1)
            async def cancel(self, button: discord.ui.Button, interaction: discord.Interaction):
                if not has_stop_role(interaction.user):
                    await interaction.response.send_message("❌ **Access Denied.** Restricted role required.", ephemeral=True)
                    return
                await interaction.response.send_message("❌ **Backend startup operation cancelled.**", ephemeral=True)
                self.stop()

        embed = discord.Embed(
            title="🚀  BACKEND PLATFORM STARTUP & RESUME CONTROL",
            description=(
                "**Select the target hosting platform or node to start/resume:**\n\n"
                "• **🟢 Render Main (Account 1)**: Resume render-main cloud container service.\n"
                "• **🟢 Render Secondary (Account 2)**: Resume render-secondary cloud container service.\n"
                "• **🟢 Render Baddy (Account 3)**: Resume render-baddy cloud container service.\n"
                "• **🟢 Render Micheal (Account 4)**: Resume render-micheal cloud container service.\n"
                "• **🌐 All Render Cloud Nodes**: Resume services across ALL 4 Render accounts.\n"
                "• **💻 Local (Host Machine)**: Launch / restart Python bot process on local machine.\n\n"
                "*Notice: Restricted exclusively to authorized server administrators. Visible ONLY to you.*"
            ),
            colour=0x2ECC71,
        )
        embed.set_footer(text="The Richmen's · System Backend Control")
        await ctx.respond(embed=embed, view=StartPlatformView(self), ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(AdminCog(bot))