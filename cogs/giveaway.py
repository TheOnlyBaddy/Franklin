# ============================================================
#  THE ARCHITECT BOT — cogs/giveaway.py
#  /giveaway — Giveaway Control Center with live embed preview
# ============================================================

import logging
import asyncio
import random
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import discord
from discord.ext import commands
import config
from utils.checks import is_staff, check_is_staff, is_moderator

log = logging.getLogger("architect.giveaway")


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
        log.info(f"  🎉  Giveaways       : Successfully posted victory ledger for '{prize}' to #{past_winners_ch.name}")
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


def get_giveaway_ping_role(guild: discord.Guild | None, extra_roles: list[discord.Role] | discord.Role | None = None) -> str | None:
    """Find the giveaway notification role ping (PING_PRIZES) and append any extra requested roles."""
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


class GiveawayView(discord.ui.View):
    """Interactive control view for active giveaways with Enter, Roll, and Entrants buttons."""
    def __init__(self, cog: "GiveawayCog", prize: str, winner_count: int, host_id: int):
        super().__init__(timeout=None)
        self.cog = cog
        self.prize = prize
        self.winner_count = winner_count
        self.host_id = host_id
        self.btn_entrants: set[int] = set()

    @discord.ui.button(label="Enter Giveaway", emoji="🎉", style=discord.ButtonStyle.success, custom_id="gw_enter_btn")
    async def enter_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        user_id = interaction.user.id
        if user_id in self.btn_entrants:
            self.btn_entrants.remove(user_id)
            await interaction.response.send_message(f"ℹ️ You have removed your entry for **{self.prize}**.", ephemeral=True)
        else:
            self.btn_entrants.add(user_id)
            await interaction.response.send_message(f"🎉 You have entered the giveaway for **{self.prize}**! Good luck!", ephemeral=True)

    @discord.ui.button(label="Roll Winner", emoji="🎲", style=discord.ButtonStyle.primary, custom_id="gw_roll_btn")
    async def roll_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        member = interaction.user if isinstance(interaction.user, discord.Member) else (interaction.guild.get_member(interaction.user.id) if interaction.guild else None)
        if not member or not check_is_staff(member):
            await interaction.response.send_message("❌ Only Staff members (Soldier+) can roll giveaway results.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        msg = interaction.message
        await self.cog._trigger_roll_from_ui(interaction, msg, self.prize, self.winner_count, self.btn_entrants)

    @discord.ui.button(label="Entrants", emoji="👥", style=discord.ButtonStyle.secondary, custom_id="gw_entrants_btn")
    async def entrants_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        msg = interaction.message
        entrants = set(self.btn_entrants)
        if msg:
            for rx in msg.reactions:
                if str(rx.emoji) == "🎉":
                    async for u in rx.users():
                        if not u.bot:
                            entrants.add(u.id)

        await interaction.response.send_message(
            f"📊 **Giveaway Entrants:** `{len(entrants)} total participant(s)` entered for **{self.prize}**.",
            ephemeral=True,
        )


class ConcludedGiveawayView(discord.ui.View):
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


class EditGiveawayModal(discord.ui.Modal):
    """Modal for inputting or editing Giveaway Prize Title, Description/Rules, and Banner Image URL."""
    def __init__(self, setup_view: "GiveawaySetupView", current_title: str = "", current_desc: str = "", current_image_url: str = ""):
        super().__init__(title="📝 Edit Giveaway")
        self.setup_view = setup_view

        self.prize_input = discord.ui.InputText(
            label="Prize Title",
            placeholder="e.g. $50 Steam Gift Card",
            style=discord.InputTextStyle.short,
            value=current_title,
            required=True,
            max_length=256,
        )
        self.add_item(self.prize_input)

        self.description_input = discord.ui.InputText(
            label="Description & Claim Rules (Optional)",
            placeholder="e.g. Must claim ticket within 24h...",
            style=discord.InputTextStyle.paragraph,
            value=current_desc,
            required=False,
            max_length=2000,
        )
        self.add_item(self.description_input)

        self.image_url_input = discord.ui.InputText(
            label="Banner Image URL (Optional)",
            placeholder="https://i.imgur.com/example.png",
            style=discord.InputTextStyle.short,
            value=current_image_url,
            required=False,
            max_length=500,
        )
        self.add_item(self.image_url_input)

    async def callback(self, interaction: discord.Interaction):
        self.setup_view.config_data.prize = self.prize_input.value.strip()
        self.setup_view.config_data.description = self.description_input.value.strip() if self.description_input.value else None
        self.setup_view.config_data.image_url = self.image_url_input.value.strip() if self.image_url_input.value else None
        await self.setup_view.update_preview(interaction)


class GiveawayLaunchConfirmView(discord.ui.View):
    """Confirmation view dialog before broadcasting the giveaway to the public channel."""
    def __init__(self, setup_view: "GiveawaySetupView"):
        super().__init__(timeout=180)
        self.setup_view = setup_view

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="❌", row=0)
    async def btn_cancel(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.send_message("ℹ️ Giveaway launch cancelled. You can continue editing in the Control Center.", ephemeral=True)

    @discord.ui.button(label="Confirm Launch", style=discord.ButtonStyle.success, emoji="🚀", row=0)
    async def btn_confirm(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await self.setup_view.execute_launch(interaction)


class GiveawaySetupView(discord.ui.View):
    """🎁 GIVEAWAY CONTROL CENTER — Interactive setup panel with live preview, status indicator, and configuration controls."""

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

        # 1. Duration Select Menu
        self.duration_select = discord.ui.Select(
            placeholder="⏱️ Duration",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label="15 Minutes", value="15m", description="15 Minutes duration"),
                discord.SelectOption(label="1 Hour", value="1h", description="1 Hour duration"),
                discord.SelectOption(label="6 Hours", value="6h", description="6 Hours duration"),
                discord.SelectOption(label="12 Hours", value="12h", description="12 Hours duration"),
                discord.SelectOption(label="24 Hours", value="24h", description="1 Day duration (Recommended)", default=True),
                discord.SelectOption(label="3 Days", value="3d", description="3 Days duration"),
                discord.SelectOption(label="7 Days", value="7d", description="1 Week duration"),
            ],
            row=0,
        )
        self.duration_select.callback = self._on_duration_select
        self.add_item(self.duration_select)

        # 2. Sponsor User Select (Humans Only)
        human_members = [m for m in self.guild.members if not m.bot] if self.guild else []
        human_members.sort(key=lambda m: m.display_name.lower())
        sponsor_options = [
            discord.SelectOption(
                label=m.display_name[:100],
                value=str(m.id),
                description=f"@{m.name}"[:100],
                default=(self.config_data.sponsor_user and m.id == self.config_data.sponsor_user.id)
            )
            for m in human_members[:25]
        ]
        if not sponsor_options:
            sponsor_options = [discord.SelectOption(label="No members found", value="none")]

        self.sponsor_select = discord.ui.Select(
            placeholder="💰 Sponsor",
            min_values=1,
            max_values=1,
            options=sponsor_options,
            row=1,
        )
        self.sponsor_select.callback = self._on_sponsor_select
        self.add_item(self.sponsor_select)

        # 3. Notification Roles Select Menu (Assignable Server Roles Only)
        server_roles = []
        if self.guild:
            for r in self.guild.roles:
                if r.is_default() or r.managed:
                    continue
                clean_name = r.name.lower()
                if "bot" in clean_name or "franklin" in clean_name or "carl-bot" in clean_name or "dyno" in clean_name or "mee6" in clean_name:
                    continue
                server_roles.append(r)

        server_roles.sort(key=lambda r: r.position, reverse=True)

        role_options = [
            discord.SelectOption(
                label=r.name[:100],
                value=str(r.id),
                description=f"{len(r.members)} member(s)"[:100],
            )
            for r in server_roles[:25]
        ]
        if not role_options:
            role_options = [discord.SelectOption(label="No extra roles available", value="none")]

        self.role_select = discord.ui.Select(
            placeholder="🏷️ Notification Roles",
            min_values=0,
            max_values=min(3, len(role_options)),
            options=role_options,
            row=2,
        )
        self.role_select.callback = self._on_role_select
        self.add_item(self.role_select)

        # 4. Action Row 3: Winner Stepper & Edit Giveaway Button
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

        self.btn_edit = discord.ui.Button(label="Edit Giveaway", emoji="📝", style=discord.ButtonStyle.primary, row=3)
        self.btn_edit.callback = self._on_btn_edit
        self.add_item(self.btn_edit)

        # 5. Action Row 4: Launch Giveaway Primary Button
        self.btn_launch = discord.ui.Button(label="Launch Giveaway", emoji="🚀", style=discord.ButtonStyle.success, row=4)
        self.btn_launch.callback = self._on_btn_launch
        self.add_item(self.btn_launch)

    def build_preview_response(self, guild: discord.Guild | None) -> tuple[str, discord.Embed]:
        """Build the full control center header text, status indicator, and preview embed."""
        is_valid, status_text = validate_giveaway_config(self.config_data)
        ping_content = get_giveaway_ping_role(guild, extra_roles=self.config_data.extra_roles)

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
            self.config_data.duration_str = self.duration_select.values[0]
            for opt in self.duration_select.options:
                opt.default = (opt.value == self.config_data.duration_str)
        await self.update_preview(interaction)

    async def _on_sponsor_select(self, interaction: discord.Interaction):
        if self.sponsor_select.values and self.sponsor_select.values[0] != "none":
            user_id = int(self.sponsor_select.values[0])
            self.config_data.sponsor_user = interaction.guild.get_member(user_id) if interaction.guild else None
            for opt in self.sponsor_select.options:
                opt.default = (opt.value == str(user_id))
        else:
            self.config_data.sponsor_user = self.config_data.host
        await self.update_preview(interaction)

    async def _on_role_select(self, interaction: discord.Interaction):
        self.config_data.extra_roles = []
        if interaction.guild:
            selected_ids = set(self.role_select.values)
            for val in selected_ids:
                if val != "none" and val.isdigit():
                    r = interaction.guild.get_role(int(val))
                    if r:
                        self.config_data.extra_roles.append(r)
            for opt in self.role_select.options:
                opt.default = (opt.value in selected_ids)
        await self.update_preview(interaction)

    async def _on_btn_minus(self, interaction: discord.Interaction):
        if self.config_data.winner_count > 1:
            self.config_data.winner_count -= 1
        await self.update_preview(interaction)

    async def _on_btn_plus(self, interaction: discord.Interaction):
        if self.config_data.winner_count < 50:
            self.config_data.winner_count += 1
        await self.update_preview(interaction)

    async def _on_btn_edit(self, interaction: discord.Interaction):
        modal = EditGiveawayModal(
            setup_view=self,
            current_title="" if self.config_data.prize == "Unspecified Prize" else self.config_data.prize,
            current_desc=self.config_data.description or "",
            current_image_url=self.config_data.image_url or "",
        )
        await interaction.response.send_modal(modal)

    async def _on_btn_launch(self, interaction: discord.Interaction):
        is_valid, status_text = validate_giveaway_config(self.config_data)
        if not is_valid:
            await interaction.response.send_message(f"❌ Cannot launch giveaway: `{status_text}`. Please click `📝 Edit Giveaway` to enter a Prize Title.", ephemeral=True)
            return

        target = self.config_data.target_channel
        if not target and interaction.guild:
            target = get_active_giveaways_channel(interaction.guild)
        if not target:
            target = interaction.channel

        if not target or not isinstance(target, discord.TextChannel):
            await interaction.response.send_message("❌ Target giveaway channel not found or inaccessible.", ephemeral=True)
            return

        host_role_tag = get_member_highest_staff_role(self.config_data.host)
        sponsor_str = self.config_data.sponsor_user.mention if self.config_data.sponsor_user else (self.config_data.host.mention if self.config_data.host else "@Staff")
        ping_content = get_giveaway_ping_role(interaction.guild, extra_roles=self.config_data.extra_roles) or "@Prize Notifications"

        confirm_embed = discord.Embed(
            title="🚀  READY TO LAUNCH GIVEAWAY?  🚀",
            description=(
                "Review the final configuration details before broadcasting to the public channel:\n\n"
                f"• **Target Channel:** {target.mention}\n"
                f"• **Prize:** `{self.config_data.prize}`\n"
                f"• **Executive Host:** {host_role_tag}\n"
                f"• **Generous Sponsor:** {sponsor_str}\n"
                f"• **Victor(s):** `{self.config_data.winner_count}`\n"
                f"• **Duration:** `{self.config_data.duration_str}`\n"
                f"• **Target Pings:** {ping_content}\n"
            ),
            colour=0x2ECC71,
        )
        if interaction.guild and interaction.guild.icon:
            confirm_embed.set_footer(text="Giveaway Control Center · Launch Verification", icon_url=interaction.guild.icon.url)

        confirm_view = GiveawayLaunchConfirmView(setup_view=self)
        await interaction.response.send_message(embed=confirm_embed, view=confirm_view, ephemeral=True)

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

        ping_content = get_giveaway_ping_role(interaction.guild, extra_roles=self.config_data.extra_roles)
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
            await msg.add_reaction("🎉")

            self.cog._active[msg.id] = {
                "prize": self.config_data.prize,
                "winners": self.config_data.winner_count,
                "host": self.config_data.host or interaction.user,
                "sponsor": sponsor_str,
                "end_time": end_ts,
                "channel_id": target.id,
            }

            await interaction.followup.send(f"✅ **Giveaway Successfully Launched in {target.mention}!**", ephemeral=True)

            self.cog.bot.loop.create_task(
                self.cog._end_giveaway(msg, self.config_data.prize, self.config_data.winner_count, self.config_data.host or interaction.user, delta)
            )
            log.info(f"  🎉  Giveaways       : @{interaction.user.name} launched giveaway '{self.config_data.prize}' ({self.config_data.duration_str}) in #{target.name}")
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
        await asyncio.sleep(delta.total_seconds())

        try:
            msg = await msg.channel.fetch_message(msg.id)
        except discord.NotFound:
            self._active.pop(msg.id, None)
            return

        if msg.embeds and "CONCLUDED" in (msg.embeds[0].title or "").upper():
            self._active.pop(msg.id, None)
            return

        entrants = []
        for reaction in msg.reactions:
            if str(reaction.emoji) == "🎉":
                async for user in reaction.users():
                    if not user.bot:
                        entrants.append(user)

        if not entrants:
            ended_empty = discord.Embed(
                title="🎁  GIVEAWAY CONCLUDED  🎁",
                description=f"### 🏆 Prize: **{prize}**\n\nThe giveaway concluded with no valid entries.\n\n*Hosted by {host.display_name}*",
                colour=0x555555,
            )
            await msg.edit(embed=ended_empty)
            self._active.pop(msg.id, None)
            return

        winners = random.sample(entrants, min(winner_count, len(entrants)))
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
        await msg.edit(embed=ended_embed, view=concluded_view)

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

        data = self._active.get(msg.id, {})
        sponsor_str = data.get("sponsor") or host.mention
        if getattr(host, "guild", None):
            await post_victory_ledger(host.guild, prize, winners, host, giveaway_msg=msg, sponsor=sponsor_str)

        self._active.pop(msg.id, None)
        log.info(f"  🎉  Giveaways       : Giveaway concluded — '{prize}' won by {[w.name for w in winners]}")

    async def _trigger_roll_from_ui(
        self,
        interaction: discord.Interaction,
        msg: discord.Message,
        prize: str,
        winner_count: int,
        btn_entrants: set[int],
    ) -> None:
        """Roll giveaway winner(s) directly from UI button click."""
        data = self._active.get(msg.id, {})
        sponsor_str = data.get("sponsor") or interaction.user.mention

        entrants_map: dict[int, discord.Member | discord.User] = {}
        for reaction in msg.reactions:
            if str(reaction.emoji) == "🎉":
                async for user in reaction.users():
                    if not user.bot:
                        entrants_map[user.id] = user

        for user_id in btn_entrants:
            if user_id not in entrants_map and interaction.guild:
                member = interaction.guild.get_member(user_id)
                if member and not member.bot:
                    entrants_map[user_id] = member

        entrants = list(entrants_map.values())

        if not entrants:
            await interaction.followup.send(f"❌ No valid entrants found on giveaway for **{prize}**.", ephemeral=True)
            return

        selected_winners = random.sample(entrants, min(winner_count, len(entrants)))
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
        await msg.edit(embed=ended_embed, view=concluded_view)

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

        self._active.pop(msg.id, None)
        await interaction.followup.send(f"✅ Successfully rolled **{prize}**! Victor(s): {winner_mentions} announced {ledger_note}.", ephemeral=True)
        log.info(f"  🎉  Giveaways       : @{interaction.user.name} rolled giveaway '{prize}' via UI — won by {[w.name for w in selected_winners]}")

    async def _trigger_reroll_from_ui(
        self,
        interaction: discord.Interaction,
        msg: discord.Message,
        prize: str,
        winner_count: int,
    ) -> None:
        """Reroll a new giveaway winner directly from UI button click."""
        entrants = []
        for reaction in msg.reactions:
            if str(reaction.emoji) == "🎉":
                async for user in reaction.users():
                    if not user.bot:
                        entrants.append(user)

        if not entrants:
            await interaction.followup.send(f"❌ No valid entrants found on giveaway for **{prize}**.", ephemeral=True)
            return

        selected_winners = random.sample(entrants, min(winner_count, len(entrants)))
        winner_mentions = " ".join(w.mention for w in selected_winners)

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
        log.info(f"  🎉  Giveaways       : @{interaction.user.name} rerolled giveaway '{prize}' via UI — won by {[w.name for w in selected_winners]}")


def setup(bot: discord.Bot):
    bot.add_cog(GiveawayCog(bot))