# ============================================================
#  THE ARCHITECT BOT — cogs/giveaway.py
#  /giveaway — Giveaway Control Center with live embed preview
# ============================================================

import logging
import asyncio
import json
import random
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import discord
from discord.ext import commands
from sqlalchemy import select, update
import config
from database.db import get_session
from database.models import GiveawayData
from utils.checks import is_staff, check_is_staff, is_moderator, is_bot_role

log = logging.getLogger("architect.giveaway")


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



@dataclass
class GiveawayConfig:
    """Centralized configuration state model for giveaway creation session."""
    prize: str = "Unspecified Prize"
    description: str | None = None
    image_url: str | None = None
    image_file: discord.Attachment | None = None
    duration_str: str = "24h"
    winner_count: int = 1
    sponsor_user: discord.Member | None = None
    extra_roles: list[discord.Role] = field(default_factory=list)
    extra_member_pings: list[str] = field(default_factory=list)
    host: discord.Member | None = None
    target_channel: discord.TextChannel | None = None
    entry_method: str = "reaction"


def get_active_giveaways_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find the #active-giveaways channel via configured ID or fuzzy name matching."""
    if config.Channels.ACTIVE_GIVEAWAYS:
        ch = guild.get_channel(config.Channels.ACTIVE_GIVEAWAYS)
        if ch and isinstance(ch, discord.TextChannel):
            return ch
    for ch in guild.text_channels:
        clean = ch.name.lower().replace(" ", "-")
        if "active-giveaway" in clean or "active_giveaway" in clean or "giveaways" in clean:
            return ch
    return None


def get_past_winners_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find the #past-winners channel via configured ID or fuzzy name matching."""
    if config.Channels.PAST_WINNERS:
        ch = guild.get_channel(config.Channels.PAST_WINNERS)
        if ch and isinstance(ch, discord.TextChannel):
            return ch
    for ch in guild.text_channels:
        clean = ch.name.lower().replace(" ", "-")
        if "past-winner" in clean or "past_winner" in clean or "pastwinner" in clean or "winners" in clean:
            return ch
    return None


def get_giveaway_rules_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Find the #giveaway-rules / #terms-of-entry channel via configured ID or fuzzy name matching."""
    rules_id = getattr(config.Channels, "GIVEAWAY_RULES", None)
    if rules_id:
        ch = guild.get_channel(rules_id)
        if ch and isinstance(ch, discord.TextChannel):
            return ch
    for ch in guild.text_channels:
        clean = ch.name.lower().replace(" ", "-").replace("_", "-")
        if (
            "terms-of-entry" in clean
            or "term-of-entry" in clean
            or "terms-of-enter" in clean
            or "term-of-enter" in clean
            or ("term" in clean and ("enter" in clean or "entry" in clean))
            or "giveaway-rule" in clean
            or "giveaway_rule" in clean
            or "prize-room-rule" in clean
            or "giveaway-codex" in clean
        ):
            return ch
    return None


def get_member_highest_staff_role(member: discord.Member | discord.User | None) -> str:
    """Returns the mention of the member's highest staff role tag, falling back to member mention."""
    if not member:
        return "@Staff"
    if not isinstance(member, discord.Member):
        return member.mention

    staff_hierarchy_ids = [
        getattr(config.Roles, "GODFATHER", None),
        getattr(config.Roles, "UNDERBOSS", None),
        getattr(config.Roles, "CONSIGLIERE", None),
        getattr(config.Roles, "LAWYER", None),
        getattr(config.Roles, "ENFORCER", None),
        getattr(config.Roles, "SOLDIER", None),
        getattr(config.Roles, "ASSOCIATE", None),
        getattr(config.Roles, "PROSPECT", None),
    ]
    staff_hierarchy_names = [
        "the godfather",
        "the underboss",
        "the consigliere",
        "the lawyer",
        "the enforcer",
        "the soldier",
        "the associate",
        "the prospect",
    ]

    # First try matching by ID priority
    member_role_ids = {r.id: r for r in member.roles}
    for role_id in staff_hierarchy_ids:
        if role_id and role_id in member_role_ids:
            return member_role_ids[role_id].mention

    # Second try matching by name priority
    member_role_names = {r.name.lower(): r for r in member.roles}
    for name in staff_hierarchy_names:
        if name in member_role_names:
            return member_role_names[name].mention

    # Fall back to highest non-@everyone role if present
    top_roles = [r for r in member.roles if not r.is_default()]
    if top_roles:
        return top_roles[-1].mention

    return member.mention


async def post_victory_ledger(
    guild: discord.Guild,
    prize: str,
    winners: list[discord.Member | discord.User],
    host: discord.Member | discord.User | None,
    giveaway_msg: discord.Message | None = None,
    reroll: bool = False,
    sponsor: str | None = None,
) -> bool:
    """Post an official victory ledger to #past-winners with full luxury formatting."""
    past_winners_ch = get_past_winners_channel(guild)
    if not past_winners_ch:
        log.warning(f"  ⚠️  Giveaways       : Could not find #past-winners channel in guild '{guild.name}' to record victory")
        return False

    winner_mentions = " ".join(w.mention for w in winners)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    support_ch = guild.get_channel(config.Channels.SUPPORT)
    ticket_mention = support_ch.mention if support_ch else "#open-a-request"
    host_tag = get_member_highest_staff_role(host) if host else "@Staff"
    sponsor_str = sponsor if sponsor else (host.mention if host else "@Staff")
    jump_str = f"[Jump to Announcement]({giveaway_msg.jump_url})" if giveaway_msg else "Archived Distribution"

    title = "🔄  Hall of Fortune — Giveaway Winner Rerolled  🔄" if reroll else "🏆  Hall of Fortune — Victory Ledger  🏆"
    colour = 0xF39C12 if reroll else 0xC9A84C

    embed = discord.Embed(
        title=title,
        description=(
            f"### 🏆 Prize: **{prize}**\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• **Victor(s):** {winner_mentions}\n"
            f"• **Executive Host:** {host_tag}\n"
            f"• **Generous Sponsor:** {sponsor_str}\n"
            f"• **Concluded:** <t:{now_ts}:F> (<t:{now_ts}:R>)\n"
            f"• **Giveaway Bulletin:** {jump_str}\n\n"
            f"🎟️ **Prize Redemption:**\n"
            f"Victors have **48 hours** to claim their prize by opening a ticket in {ticket_mention}.\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=colour,
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Imperial Prize Room", icon_url=guild.icon.url if guild.icon else None)

    try:
        header = f"🔄 **New Winner Rerolled:** {winner_mentions}" if reroll else f"🏆 **New Winner Recorded:** {winner_mentions}"
        await past_winners_ch.send(content=header, embed=embed)
        log.info(f"  🎁  Giveaways       : Successfully posted victory ledger for '{prize}' to #{past_winners_ch.name}")
        return True
    except Exception as e:
        log.error(f"  ❌  Giveaways       : Failed to post victory ledger to #{past_winners_ch.name} — {e}")
        return False


def parse_duration(duration_str: str) -> timedelta | None:
    """Parse duration strings like 10m, 1h, 12h, 1d, 3d into a timedelta object."""
    if not duration_str:
        return None
    match = re.match(r"^(\d+)\s*([smhd])$", duration_str.strip().lower())
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    if unit == "s":
        return timedelta(seconds=amount)
    elif unit == "m":
        return timedelta(minutes=amount)
    elif unit == "h":
        return timedelta(hours=amount)
    elif unit == "d":
        return timedelta(days=amount)
    return None


def get_giveaway_ping_role(
    guild: discord.Guild | None,
    extra_roles: list[discord.Role] | discord.Role | None = None,
    extra_member_pings: list[str] | None = None,
) -> str | None:
    """Find the giveaway notification role ping (PING_PRIZES) and append any extra requested roles or member pings."""
    pings = []

    # Mandatory default ping: Prize Notifications
    ping_role_id = getattr(config.Roles, "PING_PRIZES", None) or getattr(config.Roles, "GENTLEMEN", None)
    if ping_role_id and guild:
        role = guild.get_role(ping_role_id)
        if role:
            pings.append(role.mention)
        else:
            pings.append(f"<@&{ping_role_id}>")
    elif guild:
        for role in guild.roles:
            clean = role.name.lower()
            if "prize" in clean or "giveaway" in clean:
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


def build_giveaway_preview_embed(config_data: GiveawayConfig, guild: discord.Guild | None) -> discord.Embed:
    """Build the public giveaway announcement embed based on GiveawayConfig state."""
    delta = parse_duration(config_data.duration_str) or timedelta(hours=24)
    end_ts = int((datetime.now(timezone.utc) + delta).timestamp())

    host_role_tag = get_member_highest_staff_role(config_data.host)
    sponsor_str = config_data.sponsor_user.mention if config_data.sponsor_user else (config_data.host.mention if config_data.host else "@Staff")

    desc_body = f"### 🏆 Prize: **{config_data.prize}**\n\n"
    if config_data.description:
        desc_body += f"{config_data.description}\n\n"
    desc_body += (
        f"• **Executive Host:** {host_role_tag}\n"
        f"• **Generous Sponsor:** {sponsor_str}\n"
        f"• **Victor(s):** {config_data.winner_count}\n"
        f"• **Duration:** Ends <t:{end_ts}:F> (<t:{end_ts}:R>)\n\n"
        "👉 **How to Enter:** Click the 🎉 reaction or button below to participate!"
    )

    embed = discord.Embed(
        title="🎁  IMPERIAL GIVEAWAY ANNOUNCEMENT  🎁",
        description=desc_body,
        colour=0xC9A84C,
        timestamp=datetime.now(timezone.utc),
    )

    if guild and guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(
        text="The Richmen's Estate · The Prize Room (Live Setup Preview)",
        icon_url=guild.icon.url if guild and guild.icon else None,
    )
    if config_data.image_url:
        embed.set_image(url=config_data.image_url)

    return embed


def validate_giveaway_config(config_data: GiveawayConfig) -> tuple[bool, str]:
    """Validate current GiveawayConfig state and return readiness status tuple."""
    if not config_data.prize or config_data.prize == "Unspecified Prize":
        return False, "⚠️ INCOMPLETE — Prize Title Required"
    if config_data.winner_count < 1:
        return False, "⚠️ INCOMPLETE — Invalid Winner Count"
    if not parse_duration(config_data.duration_str):
        return False, "⚠️ INCOMPLETE — Invalid Duration"
    return True, "✓ READY TO LAUNCH"


class _GiveawayButtons(discord.ui.View):
    async def on_error(self, error: Exception, item: discord.ui.Item, interaction: discord.Interaction) -> None:
        """Every button that reads or saves entries defers first, so a follow-up always reaches the person."""
        log.error(f"  ❌  Giveaways       : Button '{item.custom_id}' failed on giveaway #{interaction.message.id} — {error}", exc_info=error)
        if interaction.response.is_done():
            await interaction.followup.send("❌ That did not work. Please try again in a moment.", ephemeral=True)


class GiveawayView(_GiveawayButtons):
    """Interactive control view for active giveaways with Enter, Roll, and Entrants buttons."""
    def __init__(self, cog: "GiveawayCog", prize: str, winner_count: int, host_id: int):
        super().__init__(timeout=None)
        self.cog = cog
        self.prize = prize
        self.winner_count = winner_count
        self.host_id = host_id

    @discord.ui.button(label="Enter Giveaway", emoji="🎉", style=discord.ButtonStyle.success, custom_id="gw_enter_btn")
    async def enter_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        entered = await self.cog.toggle_entry(interaction.message.id, interaction.user.id)
        if entered is None:
            text = f"❌ The giveaway for **{self.prize}** has already ended."
        elif entered:
            text = f"🎉 You have entered the giveaway for **{self.prize}**! Good luck!"
        else:
            text = f"ℹ️ You have removed your entry for **{self.prize}**."
        await interaction.followup.send(text, ephemeral=True)

    @discord.ui.button(label="Roll Winner", emoji="🎲", style=discord.ButtonStyle.primary, custom_id="gw_roll_btn")
    async def roll_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        member = interaction.user if isinstance(interaction.user, discord.Member) else (interaction.guild.get_member(interaction.user.id) if interaction.guild else None)
        if not member or not check_is_staff(member):
            await interaction.response.send_message("❌ Only Staff members (Soldier+) can roll giveaway results.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        msg = interaction.message
        await self.cog._trigger_roll_from_ui(interaction, msg, self.prize, self.winner_count)

    @discord.ui.button(label="Entrants", emoji="👥", style=discord.ButtonStyle.secondary, custom_id="gw_entrants_btn")
    async def entrants_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        entrants = await self.cog.get_entrants(interaction.message)
        await interaction.followup.send(
            f"📊 **Giveaway Entrants:** `{len(entrants)} total participant(s)` entered for **{self.prize}**.",
            ephemeral=True,
        )


class ConcludedGiveawayView(_GiveawayButtons):
    """Interactive view for concluded giveaways featuring a Reroll button."""
    def __init__(self, cog: "GiveawayCog", prize: str, winner_count: int):
        super().__init__(timeout=None)
        self.cog = cog
        self.prize = prize
        self.winner_count = winner_count

    @discord.ui.button(label="Reroll Winner", emoji="🔄", style=discord.ButtonStyle.secondary, custom_id="gw_reroll_btn")
    async def reroll_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        member = interaction.user if isinstance(interaction.user, discord.Member) else (interaction.guild.get_member(interaction.user.id) if interaction.guild else None)
        if not member or not check_is_staff(member):
            await interaction.response.send_message("❌ Only Staff members (Soldier+) can reroll giveaway results.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        msg = interaction.message
        await self.cog._trigger_reroll_from_ui(interaction, msg, self.prize, self.winner_count)


class LaunchGiveawayFormModal(discord.ui.Modal):
    """Form modal for filling mandatory Title & Description, optional Rules, and optional Image URL to launch a giveaway."""
    def __init__(self, setup_view: "GiveawaySetupView"):
        super().__init__(title="🚀 Fill Giveaway Details & Launch")
        self.setup_view = setup_view
        current_data = setup_view.config_data

        self.prize_input = discord.ui.InputText(
            label="Prize Title *",
            placeholder="e.g. $50 Steam Gift Card / Discord Nitro",
            style=discord.InputTextStyle.short,
            value="" if current_data.prize == "Unspecified Prize" else current_data.prize,
            required=True,
            max_length=256,
        )
        self.add_item(self.prize_input)

        self.description_input = discord.ui.InputText(
            label="Giveaway Description *",
            placeholder="Enter details about this giveaway...",
            style=discord.InputTextStyle.paragraph,
            value=current_data.description or "",
            required=True,
            max_length=2000,
        )
        self.add_item(self.description_input)

        self.rules_input = discord.ui.InputText(
            label="Claim Rules & Instructions (Optional)",
            placeholder="e.g. Winner must claim in #open-a-request within 48 hours...",
            style=discord.InputTextStyle.paragraph,
            value="",
            required=False,
            max_length=1000,
        )
        self.add_item(self.rules_input)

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
        guild = interaction.guild
        raw_title = self.prize_input.value.strip()
        raw_desc = self.description_input.value.strip()
        raw_rules = self.rules_input.value.strip() if self.rules_input.value else None
        image_url = self.image_url_input.value.strip() if self.image_url_input.value else None

        title, title_pings = auto_resolve_mentions(raw_title, guild, is_title=True)
        desc, desc_pings = auto_resolve_mentions(raw_desc, guild, is_title=False)
        rules, rules_pings = auto_resolve_mentions(raw_rules, guild, is_title=False) if raw_rules else (None, [])

        if rules:
            desc = f"{desc}\n\n**📜 Rules & Claim Instructions:**\n{rules}"

        self.setup_view.config_data.prize = title or raw_title
        self.setup_view.config_data.description = desc or raw_desc
        self.setup_view.config_data.image_url = image_url

        for obj in title_pings + desc_pings + rules_pings:
            if isinstance(obj, discord.Role) and obj not in self.setup_view.config_data.extra_roles:
                self.setup_view.config_data.extra_roles.append(obj)
            elif isinstance(obj, discord.Member) and obj.mention not in self.setup_view.config_data.extra_member_pings:
                self.setup_view.config_data.extra_member_pings.append(obj.mention)

        await interaction.response.defer(ephemeral=True)
        await self.setup_view.execute_launch(interaction)


class GiveawaySetupView(discord.ui.View):
    """🎁 GIVEAWAY CONTROL CENTER — Compact interactive setup panel with live preview and direct launch form modal."""

    DURATIONS_LIST = ["15m", "1h", "6h", "12h", "24h", "3d", "7d"]
    DURATION_LABELS = {
        "15m": "15 Mins",
        "1h": "1 Hour",
        "6h": "6 Hours",
        "12h": "12 Hours",
        "24h": "24 Hours",
        "3d": "3 Days",
        "7d": "7 Days",
    }

    def __init__(
        self,
        cog: "GiveawayCog",
        config_data: GiveawayConfig,
        guild: discord.Guild | None = None,
    ):
        super().__init__(timeout=900)
        self.cog = cog
        self.config_data = config_data
        self.guild = guild or (config_data.host.guild if config_data.host and isinstance(config_data.host, discord.Member) else None)

        # 1. Sponsor User Select (Native typable/searchable UserSelect - Row 0)
        self.sponsor_select = discord.ui.UserSelect(
            placeholder="💰 Select Sponsor Member (Type to search member)",
            min_values=0,
            max_values=1,
            row=0,
        )
        self.sponsor_select.callback = self._on_sponsor_select
        self.add_item(self.sponsor_select)

        # 2. Notification Roles Select Menu (Native typable/searchable RoleSelect - Row 1)
        self.role_select = discord.ui.RoleSelect(
            placeholder="🏷️ Select Notification Roles (Type to search roles)",
            min_values=0,
            max_values=5,
            row=1,
        )
        self.role_select.callback = self._on_role_select
        self.add_item(self.role_select)

        # 3. Duration Select Menu (Row 2)
        dur_options = [
            discord.SelectOption(label="15 Minutes", value="15m", emoji="⏱️", description="15 minute flash giveaway", default=self.config_data.duration_str == "15m"),
            discord.SelectOption(label="1 Hour", value="1h", emoji="⏱️", description="1 hour duration", default=self.config_data.duration_str == "1h"),
            discord.SelectOption(label="6 Hours", value="6h", emoji="⏱️", description="6 hours duration", default=self.config_data.duration_str == "6h"),
            discord.SelectOption(label="12 Hours", value="12h", emoji="⏱️", description="12 hours duration", default=self.config_data.duration_str == "12h"),
            discord.SelectOption(label="24 Hours", value="24h", emoji="⏱️", description="Standard 24-hour duration (Default)", default=self.config_data.duration_str == "24h"),
            discord.SelectOption(label="3 Days", value="3d", emoji="⏱️", description="3 days extended duration", default=self.config_data.duration_str == "3d"),
            discord.SelectOption(label="7 Days", value="7d", emoji="⏱️", description="7 days week-long duration", default=self.config_data.duration_str == "7d"),
        ]
        self.duration_select = discord.ui.Select(
            placeholder="⏱️ Select Giveaway Duration (Default: 24h)",
            min_values=1,
            max_values=1,
            options=dur_options,
            row=2,
        )
        self.duration_select.callback = self._on_duration_select
        self.add_item(self.duration_select)

        # 4. Action Row 3: Winner Stepper
        self.btn_minus = discord.ui.Button(label="➖", style=discord.ButtonStyle.secondary, row=3)
        self.btn_minus.callback = self._on_btn_minus
        self.add_item(self.btn_minus)

        self.btn_winner_display = discord.ui.Button(
            label=f"{self.config_data.winner_count} Winner{'s' if self.config_data.winner_count > 1 else ''}",
            style=discord.ButtonStyle.secondary,
            disabled=True,
            row=3,
        )
        self.add_item(self.btn_winner_display)

        self.btn_plus = discord.ui.Button(label="➕", style=discord.ButtonStyle.secondary, row=3)
        self.btn_plus.callback = self._on_btn_plus
        self.add_item(self.btn_plus)

        # 5. Action Row 4: Launch Giveaway Primary Button
        self.btn_launch = discord.ui.Button(label="Launch Giveaway", emoji="🚀", style=discord.ButtonStyle.success, row=4)
        self.btn_launch.callback = self._on_btn_launch
        self.add_item(self.btn_launch)

    def _format_duration_label(self, dur_str: str) -> str:
        return self.DURATION_LABELS.get(dur_str, dur_str)

    def build_preview_response(self, guild: discord.Guild | None) -> tuple[str, discord.Embed]:
        """Build the full control center header text, status indicator, and preview embed."""
        is_valid, status_text = validate_giveaway_config(self.config_data)
        ping_content = get_giveaway_ping_role(
            guild,
            extra_roles=self.config_data.extra_roles,
            extra_member_pings=self.config_data.extra_member_pings,
        )

        header_text = (
            "🎁 **GIVEAWAY CONTROL CENTER**\n"
            "*Review your giveaway before launching*\n\n"
            f"**Status:** `{status_text}`\n"
            f"**Target Pings:** {ping_content or '@Prize Notifications'}"
        )

        embed = build_giveaway_preview_embed(self.config_data, guild)
        return header_text, embed

    async def update_preview(self, interaction: discord.Interaction):
        """Update live preview message when any config value changes."""
        self.btn_winner_display.label = f"{self.config_data.winner_count} Winner{'s' if self.config_data.winner_count > 1 else ''}"
        is_valid, _ = validate_giveaway_config(self.config_data)
        self.btn_launch.style = discord.ButtonStyle.success if is_valid else discord.ButtonStyle.secondary

        text, embed = self.build_preview_response(interaction.guild)
        if interaction.response.is_done():
            await interaction.followup.edit_message(message_id=interaction.message.id, content=text, embed=embed, view=self)
        else:
            await interaction.response.edit_message(content=text, embed=embed, view=self)

    async def _on_duration_select(self, interaction: discord.Interaction):
        if self.duration_select.values:
            val = self.duration_select.values[0]
            self.config_data.duration_str = val
            for opt in self.duration_select.options:
                opt.default = (opt.value == val)
        await self.update_preview(interaction)

    async def _on_sponsor_select(self, interaction: discord.Interaction):
        if self.sponsor_select.values:
            val = self.sponsor_select.values[0]
            if isinstance(val, (discord.Member, discord.User)):
                if not getattr(val, "bot", False):
                    self.config_data.sponsor_user = val
                else:
                    self.config_data.sponsor_user = self.config_data.host
            elif hasattr(val, "id") and interaction.guild:
                m = interaction.guild.get_member(val.id)
                if m and not m.bot:
                    self.config_data.sponsor_user = m
                else:
                    self.config_data.sponsor_user = self.config_data.host
        else:
            self.config_data.sponsor_user = self.config_data.host

        await self.update_preview(interaction)

    async def _on_role_select(self, interaction: discord.Interaction):
        self.config_data.extra_roles = []
        if self.role_select.values:
            for item in self.role_select.values:
                r_obj = None
                if isinstance(item, discord.Role):
                    r_obj = item
                elif hasattr(item, "id") and interaction.guild:
                    r_obj = interaction.guild.get_role(item.id)
                elif isinstance(item, str) and item.isdigit() and interaction.guild:
                    r_obj = interaction.guild.get_role(int(item))

                if r_obj and not is_bot_role(r_obj):
                    self.config_data.extra_roles.append(r_obj)
        await self.update_preview(interaction)

    async def _on_btn_minus(self, interaction: discord.Interaction):
        if self.config_data.winner_count > 1:
            self.config_data.winner_count -= 1
        await self.update_preview(interaction)

    async def _on_btn_plus(self, interaction: discord.Interaction):
        if self.config_data.winner_count < 50:
            self.config_data.winner_count += 1
        await self.update_preview(interaction)

    async def _on_btn_launch(self, interaction: discord.Interaction):
        modal = LaunchGiveawayFormModal(setup_view=self)
        await interaction.response.send_modal(modal)

    async def execute_launch(self, interaction: discord.Interaction):
        target = self.config_data.target_channel
        if not target and interaction.guild:
            target = get_active_giveaways_channel(interaction.guild)
        if not target:
            target = interaction.channel

        if not target or not isinstance(target, discord.TextChannel):
            await interaction.followup.send("❌ Target giveaway channel not found or inaccessible.", ephemeral=True)
            return

        delta = parse_duration(self.config_data.duration_str) or timedelta(hours=24)
        end_ts = int((datetime.now(timezone.utc) + delta).timestamp())
        sponsor_str = self.config_data.sponsor_user.mention if self.config_data.sponsor_user else (self.config_data.host.mention if self.config_data.host else "@Staff")

        embed = build_giveaway_preview_embed(self.config_data, interaction.guild)
        # Update footer for public release
        embed.set_footer(
            text="The Richmen's Estate · The Prize Room",
            icon_url=interaction.guild.icon.url if interaction.guild and interaction.guild.icon else None,
        )

        file = None
        if self.config_data.image_file:
            try:
                file = await self.config_data.image_file.to_file()
                embed.set_image(url=f"attachment://{file.filename}")
            except Exception as e:
                log.warning(f"  ⚠️  Giveaways       : Could not convert image attachment — {e}")

        ping_content = get_giveaway_ping_role(
            interaction.guild,
            extra_roles=self.config_data.extra_roles,
            extra_member_pings=self.config_data.extra_member_pings,
        )
        view = GiveawayView(cog=self.cog, prize=self.config_data.prize, winner_count=self.config_data.winner_count, host_id=self.config_data.host.id if self.config_data.host else interaction.user.id)

        try:
            kwargs = {
                "content": ping_content,
                "embed": embed,
                "view": view,
                "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=True),
            }
            if file:
                kwargs["file"] = file

            msg = await target.send(**kwargs)
            self.cog._active[msg.id] = {
                "prize": self.config_data.prize,
                "winners": self.config_data.winner_count,
                "host": self.config_data.host or interaction.user,
                "sponsor": sponsor_str,
                "end_time": end_ts,
                "channel_id": target.id,
                "entrants": set(),
            }

            # Save Giveaway to DB
            try:
                ends_dt = datetime.fromtimestamp(end_ts, tz=timezone.utc).replace(tzinfo=None)
                async with self.cog._lock(msg.id), await get_session() as session:
                    gw_rec = GiveawayData(
                        guild_id=interaction.guild.id if interaction.guild else 0,
                        channel_id=target.id,
                        message_id=msg.id,
                        host_id=interaction.user.id,
                        prize=self.config_data.prize[:256],
                        description=self.config_data.description,
                        winner_count=self.config_data.winner_count,
                        ends_at=ends_dt,
                        status="ACTIVE",
                        entrant_ids_json=json.dumps(sorted(self.cog._active[msg.id]["entrants"])),
                        winner_ids_json="[]",
                    )
                    session.add(gw_rec)
                    await session.commit()
                    log.info(f"  🎁  Giveaway DB   : Saved giveaway #{msg.id} ('{self.config_data.prize}') to DB")
            except Exception as e:
                log.error(f"  ❌  Giveaway DB   : Could not save giveaway #{msg.id} to DB — {e}")

            self.cog.bot.loop.create_task(
                self.cog._end_giveaway(msg, self.config_data.prize, self.config_data.winner_count, self.config_data.host or interaction.user, delta)
            )
            try:
                await msg.add_reaction("🎉")
            except discord.HTTPException as e:
                log.warning(f"  ⚠️  Giveaways       : Could not add the 🎉 reaction to giveaway #{msg.id} — {e}")
            await interaction.followup.send(f"✅ **Giveaway Successfully Launched in {target.mention}!**", ephemeral=True)
            log.info(f"  🎁  Giveaways       : @{interaction.user.name} launched giveaway '{self.config_data.prize}' ({self.config_data.duration_str}) in #{target.name}")
        except discord.Forbidden:
            log.error(f"  ❌  Command Failed  : /giveaway by @{interaction.user.name} — Bot lacks permission to post in #{target.name}")
            await interaction.followup.send("❌ Missing permissions to post in target channel.", ephemeral=True)
        except Exception as e:
            log.error(f"  ❌  Command Failed  : /giveaway by @{interaction.user.name} — {e}")
            await interaction.followup.send(f"❌ Failed to launch giveaway: {e}", ephemeral=True)


class GiveawayCog(commands.Cog):
    """
    Giveaway Subsystem:
    - /giveaway (Launches Giveaway Control Center setup panel)
    """

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._active: dict[int, dict] = {}  # message_id: data
        self._locks: dict[int, asyncio.Lock] = {}  # message_id: lock around reading, changing and saving entries

    def _lock(self, message_id: int) -> asyncio.Lock:
        return self._locks.setdefault(message_id, asyncio.Lock())

    # ── Entries ───────────────────────────────────────────────

    async def toggle_entry(self, message_id: int, user_id: int) -> bool | None:
        """Add or remove a button entry. True: entered, False: removed, None: the giveaway is over."""
        async with self._lock(message_id), await get_session() as session:
            row = await session.scalar(select(GiveawayData).where(GiveawayData.message_id == message_id))
            if row:
                if row.status != "ACTIVE":
                    return None
                entries = set(json.loads(row.entrant_ids_json))
            elif message_id in self._active:
                entries = self._active[message_id]["entrants"]  # saving it at launch failed, so memory is all there is
            else:
                return None

            entries ^= {user_id}
            if row:
                row.entrant_ids_json = json.dumps(sorted(entries))
                await session.commit()
            return user_id in entries

    async def get_entrants(self, msg: discord.Message) -> list[discord.Member | discord.User]:
        """Everyone who entered with the button or the 🎉 reaction, without bots or duplicates."""
        async with await get_session() as session:
            saved = await session.scalar(select(GiveawayData.entrant_ids_json).where(GiveawayData.message_id == msg.id))
        button_ids = json.loads(saved) if saved is not None else self._active.get(msg.id, {}).get("entrants", ())

        entrants: dict[int, discord.Member | discord.User] = {}
        for reaction in msg.reactions:
            if str(reaction.emoji) == "🎉":
                async for user in reaction.users():
                    entrants[user.id] = user

        guild = msg.guild or self.bot.get_guild(config.GUILD_ID)
        for user_id in button_ids:
            if user_id not in entrants:
                try:
                    entrants[user_id] = guild.get_member(user_id) or await guild.fetch_member(user_id)
                except discord.NotFound:
                    pass  # left the server
        return [user for user in entrants.values() if not user.bot]

    # ── Endings ───────────────────────────────────────────────

    async def _claim_ending(self, message_id: int, status: str, **results: str) -> bool:
        """The one place a giveaway gets its final state. False: another ending was first."""
        claimed = None
        try:
            async with await get_session() as session:
                res = await session.execute(
                    update(GiveawayData)
                    .where(GiveawayData.message_id == message_id, GiveawayData.status == "ACTIVE")
                    .values(status=status, **results)
                )
                await session.commit()
                if res.rowcount:
                    claimed = True
                elif await session.scalar(select(GiveawayData.id).where(GiveawayData.message_id == message_id)):
                    claimed = False
        except Exception as e:
            log.error(f"  ❌  Giveaway DB   : Could not save the ending of giveaway #{message_id} — {e}")
        # No row, or no database: this process's own record decides, so it still ends exactly once.
        running = self._active.pop(message_id, None) is not None
        return running if claimed is None else claimed

    async def _draw(self, msg: discord.Message, winner_count: int, end_if_empty: bool) -> list[discord.Member | discord.User] | None:
        """Pick the winners and end the giveaway. None: another ending was first."""
        async with self._lock(msg.id):
            entrants = await self.get_entrants(msg)
            if not entrants and not end_if_empty:
                return []
            winners = random.sample(entrants, min(winner_count, len(entrants)))
            claimed = await self._claim_ending(
                msg.id,
                "CONCLUDED",
                entrant_ids_json=json.dumps(sorted(u.id for u in entrants)),
                winner_ids_json=json.dumps([w.id for w in winners]),
            )
            return winners if claimed else None

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        if payload.message_id in self._active:
            await self._claim_ending(payload.message_id, "CANCELLED")

    # ── Resume after a restart ────────────────────────────────

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Pick up saved giveaways this process is not running yet. Safe to repeat on every reconnect."""
        while True:
            try:
                async with await get_session() as session:
                    rows = (await session.scalars(
                        select(GiveawayData).where(GiveawayData.guild_id == config.GUILD_ID, GiveawayData.status == "ACTIVE")
                    )).all()
                break
            except Exception as e:
                log.error(f"  ❌  Giveaway DB   : Could not load running giveaways, trying again in 60s — {e}")
                await asyncio.sleep(60)

        for row in rows:
            if row.message_id in self._active:
                continue
            self._active[row.message_id] = {"prize": row.prize, "winners": row.winner_count, "entrants": set()}
            try:
                await self._resume(row)
            except Exception as e:
                self._active.pop(row.message_id, None)  # the next on_ready tries again
                log.error(f"  ❌  Giveaways       : Could not resume giveaway #{row.message_id} — {e}")

    async def _resume(self, row: GiveawayData) -> None:
        try:
            channel = self.bot.get_channel(row.channel_id) or await self.bot.fetch_channel(row.channel_id)
        except discord.NotFound:
            await self._claim_ending(row.message_id, "CANCELLED")
            return
        host = channel.guild.get_member(row.host_id) or await self.bot.fetch_user(row.host_id)
        # The sponsor is not stored, so the host stands in.
        self._active[row.message_id].update(host=host, sponsor=host.mention, channel_id=row.channel_id)

        view = GiveawayView(cog=self, prize=row.prize, winner_count=row.winner_count, host_id=row.host_id)
        self.bot.add_view(view, message_id=row.message_id)
        delta = row.ends_at - datetime.now(timezone.utc).replace(tzinfo=None)
        self.bot.loop.create_task(
            self._end_giveaway(channel.get_partial_message(row.message_id), row.prize, row.winner_count, host, delta)
        )
        log.info(f"  🎁  Giveaways       : Resumed giveaway #{row.message_id} ('{row.prize}')")

    @discord.slash_command(
        name="giveaway",
        description="Launch an official server giveaway setup panel. Moderator+ only.",
    )
    @is_moderator()
    async def giveaway(
        self,
        ctx: discord.ApplicationContext,
        image: discord.Option(discord.Attachment, "Image or banner attachment (optional)", required=False, default=None),
    ) -> None:
        member = ctx.author if isinstance(ctx.author, discord.Member) else (ctx.guild.get_member(ctx.author.id) if ctx.guild else None)
        if not member or not isinstance(member, discord.Member):
            await ctx.respond("❌ Server member context required to run this command.", ephemeral=True)
            return

        config_data = GiveawayConfig(
            host=member,
            sponsor_user=member,
            image_file=image,
        )

        setup_view = GiveawaySetupView(
            cog=self,
            config_data=config_data,
            guild=ctx.guild,
        )
        text, embed = setup_view.build_preview_response(ctx.guild)
        await ctx.respond(content=text, embed=embed, view=setup_view, ephemeral=True)

    async def _end_giveaway(
        self,
        msg: discord.Message,
        prize: str,
        winner_count: int,
        host: discord.Member | discord.User,
        delta: timedelta,
    ) -> None:
        await asyncio.sleep(max(0, delta.total_seconds()))
        sponsor_str = self._active.get(msg.id, {}).get("sponsor") or host.mention

        while True:
            try:
                msg = await msg.channel.fetch_message(msg.id)
                if msg.embeds and "CONCLUDED" in (msg.embeds[0].title or "").upper():
                    await self._claim_ending(msg.id, "CONCLUDED")
                    return
                winners = await self._draw(msg, winner_count, end_if_empty=True)
                break
            except discord.NotFound:
                await self._claim_ending(msg.id, "CANCELLED")
                return
            except Exception as e:
                # Nothing is drawn yet, so waiting is safe and nobody's entry is dropped.
                log.error(f"  ❌  Giveaways       : Could not end giveaway #{msg.id}, trying again in 60s — {e}")
                await asyncio.sleep(60)

        if winners is None:
            return

        if not winners:
            ended_empty = discord.Embed(
                title="🎁  GIVEAWAY CONCLUDED  🎁",
                description=f"### 🏆 Prize: **{prize}**\n\nThe giveaway concluded with no valid entries.\n\n*Hosted by {host.display_name}*",
                colour=0x555555,
            )
            await msg.edit(embed=ended_empty)
            return

        winner_mentions = " ".join(w.mention for w in winners)
        host_tag = get_member_highest_staff_role(host)

        ended_embed = discord.Embed(
            title="🎁  GIVEAWAY CONCLUDED  🎁",
            description=(
                f"### 🏆 Prize: **{prize}**\n\n"
                f"• **Victor(s):** {winner_mentions}\n"
                f"• **Executive Host:** {host_tag}\n"
                f"• **Status:** Concluded\n"
            ),
            colour=0x555555,
        )
        ended_embed.set_footer(text="The Richmen's Estate · The Prize Room", icon_url=host.guild.icon.url if getattr(host, "guild", None) and host.guild.icon else None)
        concluded_view = ConcludedGiveawayView(cog=self, prize=prize, winner_count=winner_count)
        await self._show_ended(msg, ended_embed, concluded_view)

        support_ch = host.guild.get_channel(config.Channels.SUPPORT) if getattr(host, "guild", None) else None
        ticket_mention = support_ch.mention if support_ch else "#open-a-request"

        await msg.channel.send(
            content=f"🎉 Congratulations {winner_mentions}! You won **{prize}**!",
            embed=discord.Embed(
                title="🏆  GIVEAWAY VICTORIOUS CELEBRATION  🏆",
                description=(
                    f"A grand salute to our victor(s): {winner_mentions}!\n\n"
                    f"• **Prize:** `{prize}`\n"
                    f"• **Claim Window:** 48 Hours\n"
                    f"• **Instructions:** Open an official request ticket in {ticket_mention} to collect your prize from {host.mention}."
                ),
                colour=0xC9A84C,
            ),
        )

        if msg.guild:
            await post_victory_ledger(msg.guild, prize, winners, host, giveaway_msg=msg, sponsor=sponsor_str)

        log.info(f"  🎁  Giveaways       : Giveaway concluded — '{prize}' won by {[w.name for w in winners]}")

    async def _show_ended(self, msg: discord.Message, embed: discord.Embed, view: discord.ui.View) -> None:
        """The winners are already saved, so a failed edit must not stop them from being announced."""
        try:
            await msg.edit(embed=embed, view=view)
        except discord.HTTPException as e:
            log.error(f"  ❌  Giveaways       : Could not update the message of giveaway #{msg.id} — {e}")

    async def _trigger_roll_from_ui(
        self,
        interaction: discord.Interaction,
        msg: discord.Message,
        prize: str,
        winner_count: int,
    ) -> None:
        """Roll giveaway winner(s) directly from UI button click."""
        data = self._active.get(msg.id, {})
        sponsor_str = data.get("sponsor") or interaction.user.mention

        selected_winners = await self._draw(msg, winner_count, end_if_empty=False)
        if selected_winners is None:
            await interaction.followup.send(f"❌ The giveaway for **{prize}** has already ended.", ephemeral=True)
            return
        if not selected_winners:
            await interaction.followup.send(f"❌ No valid entrants found on giveaway for **{prize}**.", ephemeral=True)
            return

        winner_mentions = " ".join(w.mention for w in selected_winners)
        host_tag = get_member_highest_staff_role(interaction.user)

        ended_embed = discord.Embed(
            title="🎁  GIVEAWAY CONCLUDED  🎁",
            description=(
                f"### 🏆 Prize: **{prize}**\n\n"
                f"• **Victor(s):** {winner_mentions}\n"
                f"• **Executive Host:** {host_tag}\n"
                f"• **Generous Sponsor:** {sponsor_str}\n"
                f"• **Status:** Concluded via Button Roll\n"
            ),
            colour=0x555555,
        )
        if interaction.guild and interaction.guild.icon:
            ended_embed.set_footer(text="The Richmen's Estate · The Prize Room", icon_url=interaction.guild.icon.url)

        concluded_view = ConcludedGiveawayView(cog=self, prize=prize, winner_count=winner_count)
        await self._show_ended(msg, ended_embed, concluded_view)

        support_ch = interaction.guild.get_channel(config.Channels.SUPPORT) if interaction.guild else None
        ticket_mention = support_ch.mention if support_ch else "#open-a-request"

        await msg.channel.send(
            content=f"🎉 Congratulations {winner_mentions}! You won **{prize}**!",
            embed=discord.Embed(
                title="🏆  GIVEAWAY VICTORIOUS CELEBRATION  🏆",
                description=(
                    f"A grand salute to our victor(s): {winner_mentions}!\n\n"
                    f"• **Prize:** `{prize}`\n"
                    f"• **Claim Window:** 48 Hours\n"
                    f"• **Instructions:** Open an official request ticket in {ticket_mention} to collect your prize from {interaction.user.mention}."
                ),
                colour=0xC9A84C,
            ),
        )

        if interaction.guild:
            posted = await post_victory_ledger(interaction.guild, prize, selected_winners, interaction.user, giveaway_msg=msg, sponsor=sponsor_str)
            past_winners_ch = get_past_winners_channel(interaction.guild)
            ledger_note = f"and recorded in {past_winners_ch.mention}" if posted and past_winners_ch else "in active channel"
        else:
            ledger_note = ""

        await interaction.followup.send(f"✅ Successfully rolled **{prize}**! Victor(s): {winner_mentions} announced {ledger_note}.", ephemeral=True)
        log.info(f"  🎁  Giveaways       : @{interaction.user.name} rolled giveaway '{prize}' via UI — won by {[w.name for w in selected_winners]}")

    async def _trigger_reroll_from_ui(
        self,
        interaction: discord.Interaction,
        msg: discord.Message,
        prize: str,
        winner_count: int,
    ) -> None:
        """Reroll a new giveaway winner directly from UI button click."""
        entrants = await self.get_entrants(msg)
        if not entrants:
            await interaction.followup.send(f"❌ No valid entrants found on giveaway for **{prize}**.", ephemeral=True)
            return

        selected_winners = random.sample(entrants, min(winner_count, len(entrants)))
        winner_mentions = " ".join(w.mention for w in selected_winners)
        try:
            async with await get_session() as session:
                await session.execute(
                    update(GiveawayData)
                    .where(GiveawayData.message_id == msg.id)
                    .values(winner_ids_json=json.dumps([w.id for w in selected_winners]))
                )
                await session.commit()
        except Exception as e:
            log.error(f"  ❌  Giveaway DB   : Could not save the reroll of giveaway #{msg.id} — {e}")

        support_ch = interaction.guild.get_channel(config.Channels.SUPPORT) if interaction.guild else None
        ticket_mention = support_ch.mention if support_ch else "#open-a-request"

        await msg.channel.send(
            content=f"🔄 Reroll Winner: Congratulations {winner_mentions}! You won **{prize}**!",
            embed=discord.Embed(
                title="🏆  GIVEAWAY REROLL VICTORIOUS CELEBRATION  🏆",
                description=(
                    f"A new victor has emerged: {winner_mentions}!\n\n"
                    f"• **Prize:** `{prize}`\n"
                    f"• **Claim Window:** 48 Hours\n"
                    f"• **Instructions:** Open an official request ticket in {ticket_mention} to collect your prize from {interaction.user.mention}."
                ),
                colour=0xF39C12,
            ),
        )

        if interaction.guild:
            await post_victory_ledger(interaction.guild, prize, selected_winners, interaction.user, giveaway_msg=msg, reroll=True)

        await interaction.followup.send(f"✅ Successfully rerolled **{prize}**! New victor(s): {winner_mentions}.", ephemeral=True)
        log.info(f"  🎁  Giveaways       : @{interaction.user.name} rerolled giveaway '{prize}' via UI — won by {[w.name for w in selected_winners]}")


def setup(bot: discord.Bot):
    bot.add_cog(GiveawayCog(bot))