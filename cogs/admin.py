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
import re

from dataclasses import dataclass, field
from datetime import datetime, timezone

import discord
import config


from utils.checks import is_staff, is_moderator, is_godfather, check_is_godfather, is_bot_role, is_dot_role, check_is_dot_role


def auto_resolve_mentions(
    text: str | None,
    guild: discord.Guild | None,
    is_title: bool = False,
) -> tuple[str | None, list[discord.Role | discord.Member]]:
    """Auto-detect @Role and @Member plain text handles in modal text inputs.

    Returns (resolved_text, list_of_extracted_targets).
    If is_title is True, replaces handle with @DisplayName or @RoleName for clean embed title rendering,
    and returns extracted objects so they can be appended to message content pings.
    If is_title is False, replaces handle with <@id> or <@&id> for live blue mention pills in embed description.
    """
    if not text or not guild:
        return text, []

    roles_by_name = {}
    for role in sorted(guild.roles, key=lambda r: len(r.name), reverse=True):
        if is_bot_role(role):
            continue
        clean_key = role.name.lower().strip()
        if clean_key and clean_key not in roles_by_name:
            roles_by_name[clean_key] = role

    members_by_name = {}
    for member in sorted(guild.members, key=lambda m: len(m.display_name), reverse=True):
        if member.bot:
            continue
        display_key = member.display_name.lower().strip()
        user_key = member.name.lower().strip()
        if display_key and display_key not in members_by_name:
            members_by_name[display_key] = member
        if user_key and user_key not in members_by_name:
            members_by_name[user_key] = member

    extracted = []

    def replace_handle(match: re.Match) -> str:
        full_match = match.group(0)
        handle = match.group(1).strip()
        clean_handle = handle.lower()

        if clean_handle in ("everyone", "here"):
            return full_match

        target_obj = None
        if clean_handle in roles_by_name:
            target_obj = roles_by_name[clean_handle]
        elif clean_handle in members_by_name:
            target_obj = members_by_name[clean_handle]
        else:
            for r_name, r_obj in roles_by_name.items():
                if clean_handle == r_name or (len(clean_handle) >= 3 and r_name.startswith(clean_handle)):
                    target_obj = r_obj
                    break
            if not target_obj:
                for m_name, m_obj in members_by_name.items():
                    if clean_handle == m_name or (len(clean_handle) >= 3 and m_name.startswith(clean_handle)):
                        target_obj = m_obj
                        break

        if target_obj:
            if target_obj not in extracted:
                extracted.append(target_obj)
            if is_title:
                if isinstance(target_obj, discord.Role):
                    return f"@{target_obj.name}"
                elif isinstance(target_obj, discord.Member):
                    return f"@{target_obj.display_name}"
            else:
                return target_obj.mention

        return full_match

    pattern = r"(?<!<)@([A-Za-z0-9_.\- ]{2,32})(?![\w>])"
    resolved_text = re.sub(pattern, replace_handle, text)
    return resolved_text, extracted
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
    return check_is_dot_role(author)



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


def get_announcement_ping_role(
    guild: discord.Guild | None,
    extra_roles: list[discord.Role] | discord.Role | None = None,
    extra_member_pings: list[str] | None = None,
) -> str | None:
    """Find default announcement notification role ping (PING_ANNOUNCEMENTS / GENTLEMEN) and append any extra requested roles or member pings."""
    pings = []

    # Mandatory default ping: Announcement Notifications / Gentlemen
    ping_role_id = getattr(config.Roles, "PING_ANNOUNCEMENTS", None) or getattr(config.Roles, "GENTLEMEN", None)
    if ping_role_id and guild:
        role = guild.get_role(ping_role_id)
        if role:
            pings.append(role.mention)
        else:
            pings.append(f"<@&{ping_role_id}>")
    elif guild:
        for role in guild.roles:
            clean = role.name.lower()
            if "announcement" in clean:
                pings.append(role.mention)
                break

    # Add extra roles requested via UI
    if extra_roles:
        if isinstance(extra_roles, discord.Role):
            extra_roles = [extra_roles]
        for r in extra_roles:
            if r and r.mention not in pings:
                pings.append(r.mention)

    # Add extra member pings extracted from text mentions
    if extra_member_pings:
        for m_tag in extra_member_pings:
            if m_tag and m_tag not in pings:
                pings.append(m_tag)

    return " ".join(pings) if pings else None


@dataclass
class AnnouncementConfig:
    """Centralized configuration state model for announcement creation session."""
    title: str = "Unspecified Title"
    content: str | None = None
    image_url: str | None = None
    image_file: discord.Attachment | None = None
    target_channel: discord.TextChannel | None = None
    extra_roles: list[discord.Role] = field(default_factory=list)
    extra_member_pings: list[str] = field(default_factory=list)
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


class PublishAnnouncementFormModal(discord.ui.Modal):
    """Form modal for filling mandatory Title & Content, optional Image URL to publish an announcement."""
    def __init__(self, setup_view: "AnnouncementSetupView"):
        super().__init__(title="📢 Fill Announcement Details & Publish")
        self.setup_view = setup_view
        current_data = setup_view.config_data

        self.title_input = discord.ui.InputText(
            label="Announcement Title *",
            placeholder="e.g. Server Maintenance / Community Update",
            style=discord.InputTextStyle.short,
            value="" if current_data.title == "Unspecified Title" else current_data.title,
            required=True,
            max_length=256,
        )
        self.add_item(self.title_input)

        self.message_input = discord.ui.InputText(
            label="Announcement Content *",
            placeholder="Enter announcement text or markdown...",
            style=discord.InputTextStyle.paragraph,
            value=current_data.content or "",
            required=True,
            max_length=4000,
        )
        self.add_item(self.message_input)

        self.image_url_input = discord.ui.InputText(
            label="Banner Image URL (Optional)",
            placeholder="https://i.imgur.com/example.png",
            style=discord.InputTextStyle.short,
            value=current_data.image_url or "",
            required=False,
            max_length=500,
        )
        self.add_item(self.image_url_input)

    async def callback(self, interaction: discord.Interaction):
        raw_title = self.title_input.value.strip()
        raw_content = self.message_input.value.strip()
        image_url = self.image_url_input.value.strip() if self.image_url_input.value else None

        # Auto resolve @mentions for roles & members
        title, title_pings = auto_resolve_mentions(raw_title, interaction.guild, is_title=True)
        content, content_pings = auto_resolve_mentions(raw_content, interaction.guild, is_title=False)

        self.setup_view.config_data.title = title or raw_title
        self.setup_view.config_data.content = content or raw_content
        self.setup_view.config_data.image_url = image_url

        for obj in title_pings + content_pings:
            if isinstance(obj, discord.Role) and obj not in self.setup_view.config_data.extra_roles:
                self.setup_view.config_data.extra_roles.append(obj)
            elif isinstance(obj, discord.Member) and obj.mention not in self.setup_view.config_data.extra_member_pings:
                self.setup_view.config_data.extra_member_pings.append(obj.mention)

        await interaction.response.defer(ephemeral=True)
        await self.setup_view.execute_publish(interaction)


class AnnouncementRoleSelect(discord.ui.Select):
    def __init__(self, config_data: AnnouncementConfig):
        self.config_data = config_data
        super().__init__(
            select_type=discord.ComponentType.role_select,
            placeholder="🏷️ Select Notification Ping Roles",
            min_values=0,
            max_values=5,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild and self.values:
            roles = []
            for item in self.values:
                r_obj = None
                if isinstance(item, discord.Role):
                    r_obj = item
                elif hasattr(item, "id") and interaction.guild:
                    r_obj = interaction.guild.get_role(item.id)
                elif isinstance(item, str) and item.isdigit() and interaction.guild:
                    r_obj = interaction.guild.get_role(int(item))

                if r_obj and not is_bot_role(r_obj):
                    roles.append(r_obj)
            self.config_data.extra_roles = roles
        else:
            self.config_data.extra_roles = []
        await self.view.update_view(interaction)


class AnnouncementSetupView(discord.ui.View):
    """Interactive control center view for creating and publishing server announcements."""
    def __init__(self, config_data: AnnouncementConfig, author: discord.Member, ctx_channel: discord.TextChannel | None = None):
        super().__init__(timeout=900)
        self.config_data = config_data
        self.author = author
        self.message: discord.InteractionMessage | None = None

        default_ch = config_data.target_channel or ctx_channel or get_default_announcement_channel(author.guild)
        self.config_data.target_channel = default_ch

        self.role_select = AnnouncementRoleSelect(config_data)
        self.add_item(self.role_select)

        self.btn_cancel = discord.ui.Button(label="Cancel", emoji="❌", style=discord.ButtonStyle.secondary, row=1)
        self.btn_cancel.callback = self._on_btn_cancel
        self.add_item(self.btn_cancel)

        self.btn_publish = discord.ui.Button(label="Publish Announcement", emoji="🚀", style=discord.ButtonStyle.success, row=1)
        self.btn_publish.callback = self._on_btn_publish
        self.add_item(self.btn_publish)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(
                "❌ Only the command author can control this Announcement Control Center session.",
                ephemeral=True
            )
            return False
        return True

    async def _on_btn_cancel(self, interaction: discord.Interaction):
        self.disable_all_items()
        content = "❌ **Announcement setup session cancelled.**"
        await interaction.response.edit_message(content=content, embed=None, view=self)
        self.stop()

    async def _on_btn_publish(self, interaction: discord.Interaction):
        modal = PublishAnnouncementFormModal(setup_view=self)
        await interaction.response.send_modal(modal)

    async def update_view(self, interaction: discord.Interaction):
        embed = build_announcement_preview_embed(self.config_data, interaction.guild)
        pings_str = get_announcement_ping_role(
            interaction.guild,
            extra_roles=self.config_data.extra_roles,
            extra_member_pings=self.config_data.extra_member_pings,
        ) or "@Announcements"
        target_ch_str = self.config_data.target_channel.mention if self.config_data.target_channel else "#announcements"

        header_text = (
            "📢 **ANNOUNCEMENT CONTROL CENTER**\n"
            "*Review your server announcement before publishing*\n\n"
            f"**Target Channel:** {target_ch_str}\n"
            f"**Target Pings:** {pings_str}"
        )

        if interaction.response.is_done():
            await interaction.followup.edit_message(message_id=interaction.message.id, content=header_text, embed=embed, view=self)
        else:
            await interaction.response.edit_message(content=header_text, embed=embed, view=self)

    async def execute_publish(self, interaction: discord.Interaction):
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

        content = get_announcement_ping_role(
            interaction.guild,
            extra_roles=self.config_data.extra_roles,
            extra_member_pings=self.config_data.extra_member_pings,
        )

        try:
            kwargs = {
                "content": content,
                "embed": embed,
                "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=True),
            }
            if file:
                kwargs["file"] = file

            pub_msg = await target.send(**kwargs)
            await interaction.followup.send(f"✅ Announcement posted successfully to {target.mention}!", ephemeral=True)
            log.info(f"  🛠️  Staff Action    : @{interaction.user.name} posted announcement to #{target.name}: '{self.config_data.title}'")

            # Save AnnouncementRecord to DB
            try:
                from database.db import get_session
                from database.models import AnnouncementRecord

                async with await get_session() as session:
                    ann_rec = AnnouncementRecord(
                        guild_id=interaction.guild.id if interaction.guild else 0,
                        channel_id=target.id,
                        message_id=pub_msg.id,
                        author_id=interaction.user.id,
                        category="ANNOUNCEMENT",
                        title=self.config_data.title,
                        content=self.config_data.content or "",
                        image_url=self.config_data.image_url,
                        pings=content,
                    )
                    session.add(ann_rec)
                    await session.commit()
            except Exception as e:
                log.warning(f"  ⚠️  Staff Action    : Could not save announcement record to DB — {e}")

            # Disable controls on main setup view
            self.disable_all_items()
            published_content = (
                "📢 **ANNOUNCEMENT CONTROL CENTER**\n"
                f"🎉 **ANNOUNCEMENT PUBLISHED** by {interaction.user.mention} in {target.mention}!\n\n"
                f"**Title:** {self.config_data.title}\n"
                f"**Target Channel:** {target.mention}\n"
                f"**Target Pings:** {content or 'None'}"
            )
            try:
                if self.message:
                    await self.message.edit(content=published_content, embed=embed, view=self)
            except Exception:
                pass
            self.stop()
        except discord.Forbidden:
            log.error(f"  ❌  Command Failed  : /announce by @{interaction.user.name} — Bot lacks permission to post in #{target.name}")
            await interaction.followup.send("❌ Missing permissions to post in target channel.", ephemeral=True)
        except Exception as e:
            log.error(f"  ❌  Command Failed  : /announce by @{interaction.user.name} — {e}")
            await interaction.followup.send(f"❌ Failed to post announcement: {e}", ephemeral=True)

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
        target_ch = get_default_announcement_channel(ctx.guild) or (ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None)
        config_data = AnnouncementConfig(
            author=ctx.author if isinstance(ctx.author, discord.Member) else None,
            image_file=image,
            target_channel=target_ch,
        )

        setup_view = AnnouncementSetupView(config_data=config_data, author=ctx.author, ctx_channel=target_ch)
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

    @discord.slash_command(name="botinfo", description="View Architect Bot status and Operations Center telemetry.")
    async def botinfo(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

        from cogs.stats import fetch_telemetry_snapshot, build_operations_center_embed, OperationsCenterView

        async with await get_session() as session:
            snapshot = await fetch_telemetry_snapshot(self.bot, session)
            embed = build_operations_center_embed(snapshot, self.bot)

        view = OperationsCenterView(self.bot)
        await ctx.respond(embed=embed, view=view)

    # ── /reset ───────────────────────────────────────────────

    @discord.slash_command(
        name="reset",
        description="Check text & VC channels for content, purge non-empty channels, and report skipped empty channels.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    @is_dot_role()
    async def reset(self, ctx: discord.ApplicationContext) -> None:
        """
        Securely reset the server by inspecting text & VC channels for content.
        Purges non-empty channels, skips empty channels, and logs a full report.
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
                    description="Scanning text & VC channels for content... Please wait.",
                    colour=0xFEE75C,
                )
                await interaction.response.edit_message(embed=init_embed, view=None)
                
                log.info(f"  🚨  Server Reset    : Server reset initiated by @{ctx.author.name} ({ctx.author.id}) in guild '{interaction.guild.name}'")

                import time
                last_edit_time = [0.0]

                async def progress_update(channel_name: str, current_idx: int, total_count: int, status_text: str = "Checking for content..."):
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
                                f"**Current Channel ({current_idx}/{total_count}):** #{channel_name}\n"
                                f"**Status:** {status_text}\n\n"
                                f"`[{bar}]` **{pct}%**\n\n"
                                f"*(Scanning text & VC channels. Empty channels will be skipped and reported.)*"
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
                
                total_scanned = len(results)
                cleared_channels = sum(1 for res in results.values() if res["status"] == "cleared")
                skipped_channels = sum(1 for res in results.values() if res["status"] == "skipped")
                total_purged_messages = sum(res["count"] for res in results.values() if res["count"] > 0)
                denied_count = sum(1 for res in results.values() if res["status"] == "forbidden")
                error_count = sum(1 for res in results.values() if res["status"] == "error")

                log.info(
                    f"  ✅  Server Reset    : Reset completed by @{ctx.author.name} — "
                    f"scanned {total_scanned}, cleared {cleared_channels}, skipped {skipped_channels} empty"
                )
                
                short_summary = (
                    f"• **Total Channels Scanned:** `{total_scanned}` text & VC channels\n"
                    f"• **Channels Cleared:** `{cleared_channels}` channels (`{total_purged_messages}` messages removed)\n"
                    f"• **Channels Skipped (Empty):** `{skipped_channels}` channels\n"
                    f"• **Permission Denied / Errors:** `{denied_count + error_count}`\n"
                    f"• **System Status:** `100% Reset & Reinitialized`"
                )
                
                # Detailed channel status breakdown for incident logs
                full_summary = []
                for ch_name, data in results.items():
                    st = data["status"]
                    cnt = data["count"]
                    if st == "cleared":
                        full_summary.append(f"• **{ch_name}**: 🗑️ Cleared {cnt} message(s)")
                    elif st == "skipped":
                        full_summary.append(f"• **{ch_name}**: ⏭️ Skipped (Empty — No content found)")
                    elif st == "forbidden":
                        full_summary.append(f"• **{ch_name}**: ❌ Permission Denied")
                    else:
                        full_summary.append(f"• **{ch_name}**: ⚠️ Error occurred")
                        
                full_summary_text = "\n".join(full_summary[:30]) + ("\n...and more channels" if len(full_summary) > 30 else "")
                
                log_embed = server_log(
                    "Server Reset Report",
                    f"**Initiated By:** {ctx.author.mention}\n"
                    f"**Total Scanned:** {total_scanned} channels\n"
                    f"**Cleared:** {cleared_channels} channels ({total_purged_messages} messages removed)\n"
                    f"**Skipped (Empty):** {skipped_channels} channels\n\n"
                    f"**Detailed Channel Breakdown:**\n{full_summary_text}",
                    0xE74C3C,
                )
                await post_incident(ctx.guild, log_embed)
                
                # Final response edit with summary
                final_embed = discord.Embed(
                    title="✅  SERVER RESET COMPLETE",
                    description=f"Scanned **{total_scanned}** text & VC channels successfully.\n\n**Purge Summary:**\n{short_summary}",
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
                "**You are about to inspect and reset ALL text and VC channels in the server.**\n\n"
                "• **Content Inspection:** The bot will check every text and VC channel for messages or active threads.\n"
                "• **Selective Purging:** Channels containing text will be **purged and cleared**.\n"
                "• **Smart Skipping:** Empty channels with no content will be **skipped** and recorded in the audit log.\n"
                "• All channel permissions, settings, webhooks, and channel IDs remain completely intact.\n"
                "• **Purged messages cannot be recovered.**\n\n"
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
    @is_dot_role()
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
    @is_dot_role()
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