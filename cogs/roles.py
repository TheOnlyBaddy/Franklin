# ============================================================
#  THE ARCHITECT BOT — cogs/roles.py
#  Handles all self-assignable role menus in #claim-your-status
#  Posts 5 separate button panels:
#  - Interest Roles
#  - Platform Roles
#  - Region Roles (exclusive — only one at a time)
#  - Ping Roles
#  - Age Roles (exclusive — only one at a time)
#
#  Staff command: /setup-roles  (posts all panels fresh)
# ============================================================

import logging
import discord
import re
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff

log = logging.getLogger("architect.roles")

# ── Channel ───────────────────────────────────────────────────
CHANNEL_CLAIM_STATUS = Channels.CLAIM_STATUS

# ── Castaway & Rank Role IDs ──────────────────────────────────
ROLE_CASTAWAY = Roles.CASTAWAY
ALL_RANK_ROLE_IDS = [
    Roles.CASTAWAY,  # Castaway     — Level 0
    Roles.DECKHAND,  # Deckhand     — Level 1
    Roles.CABIN_BOY,  # Cabin Boy    — Level 5
    Roles.ROOKIE,  # Rookie       — Level 10
    Roles.SUPERNOVA,  # Supernova    — Level 15
    Roles.VICE_ADMIRAL,  # Vice Admiral — Level 20
    Roles.FLEET_ADMIRAL,  # Fleet Admiral— Level 25
    Roles.WARLORD,  # Warlord      — Level 30
    Roles.YONKO,  # Yonko        — Level 35
    Roles.KING,  # The King         — Level 40
]

# ── Role Definitions ──────────────────────────────────────────

INTEREST_ROLES = [
    (Roles.GAMER, "🎮", "Gamer"),
    (Roles.BROADCASTER, "🎙️", "The Broadcaster"),
    (Roles.SETUP_BARON, "🖥️", "The Setup Baron"),
]

GAME_ROLES = [
    (Roles.GTA, "🚗", "Grand Theft Auto"),
    (Roles.VALORANT, "🎯", "Valorant"),
    (Roles.MINECRAFT, "⛏️", "Minecraft"),
]

PLATFORM_ROLES = [
    (Roles.PC, "🖥️", "PC Master Race"),
    (Roles.PLAYSTATION, "🎮", "PlayStation Nation"),
    (Roles.XBOX, "🟢", "Xbox Legion"),
    (Roles.NINTENDO, "🔴", "Nintendo Empire"),
    (Roles.MAC, "🍎", "Mac Society"),
    (Roles.LINUX, "🐧", "Linux Order"),
    (Roles.MOBILE, "📱", "Mobile Clan"),
    (Roles.HANDHELD, "🕹️", "Handheld Guild"),
]

REGION_ROLES = [
    (Roles.EASTERN, "🌊", "East Blue"),
    (Roles.EUROPEAN, "❄️", "North Blue"),
    (Roles.WESTERN, "🌅", "West Blue"),
    (Roles.SOUTHERN, "🌿", "South Blue"),
    (Roles.AFRICAN, "🌍", "African Sea"),
    (Roles.MIDDLE_EASTERN, "🌙", "Middle Blue"),
    (Roles.PACIFIC, "🌊", "Grand Line"),
]

PING_ROLES = [
    (Roles.PING_ANNOUNCEMENTS, "📣", "Empire Announcements"),
    (Roles.PING_PRIZES, "🎁", "Prize Notifications"),
    (Roles.PING_CREATORS, "📺", "Creator Notifications"),
    (Roles.PING_EVENTS, "🎉", "Event Notifications"),
    (Roles.PING_TOURNAMENTS, "🏆", "Tournament Notifications"),
]

AGE_ROLES = [
    (Roles.ADULT, "🧒", "18+"),
    (Roles.MINOR, "🔞", "18-"),
]

# IDs only — used for exclusive group enforcement
REGION_ROLE_IDS = [r[0] for r in REGION_ROLES]
AGE_ROLE_IDS    = [r[0] for r in AGE_ROLES]


# ── Game Rank Role Definitions & Helpers ────────────────────────

GTA_RANKS = [
    ("Noob", "🌱", Roles.GTA_NOOB),
    ("Rookie", "🔰", Roles.GTA_ROOKIE),
    ("Street Racer", "🏎️", Roles.GTA_STREET_RACER),
    ("Hustler", "💼", Roles.GTA_HUSTLER),
    ("Gangster", "🔫", Roles.GTA_GANGSTER),
    ("Kingpin", "💎", Roles.GTA_KINGPIN),
    ("Crime Lord", "👑", Roles.GTA_CRIME_LORD),
    ("Veteran", "🏅", Roles.GTA_VETERAN),
]

VALORANT_RANKS = [
    ("Plastic", "🪵", Roles.VAL_PLASTIC),
    ("Iron", "🪙", Roles.VAL_IRON),
    ("Bronze", "🥉", Roles.VAL_BRONZE),
    ("Silver", "🥈", Roles.VAL_SILVER),
    ("Gold", "🥇", Roles.VAL_GOLD),
    ("Platinum", "💎", Roles.VAL_PLATINUM),
    ("Diamond", "🔷", Roles.VAL_DIAMOND),
    ("Ascendant", "👑", Roles.VAL_ASCENDANT),
    ("Immortal", "🔥", Roles.VAL_IMMORTAL),
    ("Radiant", "🏆", Roles.VAL_RADIANT),
]

MINECRAFT_RANKS = [
    ("Woodcutter", "🪵", Roles.MC_WOODCUTTER),
    ("Miner", "⛏️", Roles.MC_MINER),
    ("Smelter", "🔥", Roles.MC_SMELTER),
    ("Fighter", "⚔️", Roles.MC_FIGHTER),
    ("Farmer", "🌾", Roles.MC_FARMER),
    ("Builder", "🏰", Roles.MC_BUILDER),
    ("Enchanter", "🧙", Roles.MC_ENCHANTER),
    ("Diamond Lord", "💎", Roles.MC_DIAMOND_LORD),
    ("Overlord", "👑", Roles.MC_OVERLORD),
]


async def find_role_by_config_or_name(guild: discord.Guild, role_id: int, name: str) -> discord.Role | None:
    """
    Finds a role by ID if configured (> 0).
    Otherwise, searches the guild's roles for a role matching the name case-insensitively,
    supporting names both with and without emojis (e.g. "Woodcutter" matches "🪵 Woodcutter").
    """
    if role_id and role_id > 0:
        role = guild.get_role(role_id)
        if role:
            return role

    # Fallback to name search
    name_lower = name.lower()
    for role in guild.roles:
        # Exact match
        if role.name.lower() == name_lower:
            return role
        # Match without emojis / symbols (stripping standard emojis/whitespaces)
        clean_role_name = "".join(c for c in role.name if c.isalnum() or c.isspace()).strip().lower()
        clean_search_name = "".join(c for c in name if c.isalnum() or c.isspace()).strip().lower()
        if clean_role_name == clean_search_name:
            return role
            
    return None


def clean_role_name(role_name: str) -> str:
    """
    Strip any leading emojis, symbols, and accompanying whitespace
    from the start of the role name (e.g. '🌱 🌱 Noob' -> 'Noob').
    """
    cleaned = re.sub(r'^([^\w\s\(\)\-\+\#\.\/]+|\s+)+', '', role_name)
    return cleaned.strip()


# ── Castaway Helper ───────────────────────────────────────────

async def assign_castaway_if_needed(member: discord.Member, guild: discord.Guild) -> None:
    """
    Assigns Castaway (Level 0) to a member if they have
    no rank role yet. Called on first claim-your-status interaction.
    """
    castaway = guild.get_role(ROLE_CASTAWAY)
    if not castaway or castaway in member.roles:
        return
    has_any_rank = any(r.id in ALL_RANK_ROLE_IDS for r in member.roles)
    if not has_any_rank:
        try:
            await member.add_roles(castaway, reason="First role claim — Level 0 Castaway")
            log.info(f"Assigned Castaway to {member} via claim-your-status")
        except discord.Forbidden:
            log.error(f"Missing permissions to assign Castaway to {member}")


# ── Button View Builders ──────────────────────────────────────

def _role_button(role_id: int, emoji: str, label: str, style=discord.ButtonStyle.secondary):
    """Create a single role toggle button."""

    class RoleButton(discord.ui.Button):
        def __init__(self):
            super().__init__(
                label=label,
                emoji=emoji,
                style=style,
                custom_id=f"role_toggle_{role_id}",
            )
            self._role_id = role_id

        async def callback(self, interaction: discord.Interaction):
            await interaction.response.defer(ephemeral=True)
            member = interaction.user
            guild  = interaction.guild
            role   = guild.get_role(self._role_id)

            if not role:
                await interaction.followup.send("Role not found. Please contact staff.", ephemeral=True)
                return

            await assign_castaway_if_needed(member, guild)

            if role in member.roles:
                await member.remove_roles(role, reason="Self-removed via role menu")
                
                # If they removed a game role, also remove their rank roles for that game to be clean!
                all_game_ranks = []
                game_name = ""
                if self._role_id == Roles.GTA:
                    all_game_ranks = GTA_RANKS
                    game_name = "GTA"
                elif self._role_id == Roles.VALORANT:
                    all_game_ranks = VALORANT_RANKS
                    game_name = "Valorant"
                elif self._role_id == Roles.MINECRAFT:
                    all_game_ranks = MINECRAFT_RANKS
                    game_name = "Minecraft"
                    
                if all_game_ranks:
                    to_remove = []
                    for name, _, r_id in all_game_ranks:
                        r = await find_role_by_config_or_name(guild, r_id, name)
                        if r and r in member.roles:
                            to_remove.append(r)
                    if to_remove:
                        await member.remove_roles(*to_remove, reason=f"Removed {game_name} interest — clearing ranks")
                
                await interaction.followup.send(f"✅ **{role.name}** removed from your profile.", ephemeral=True)
            else:
                await member.add_roles(role, reason="Self-assigned via role menu")
                
                # Auto-assign Gamer role if they add any specific game role
                if self._role_id in (Roles.GTA, Roles.VALORANT, Roles.MINECRAFT):
                    gamer_role = guild.get_role(Roles.GAMER)
                    if gamer_role and gamer_role not in member.roles:
                        try:
                            await member.add_roles(gamer_role, reason="Auto-assigned Gamer role via game interest selection")
                            log.info(f"Auto-assigned Gamer role to {member} due to game role selection")
                        except discord.Forbidden:
                            log.error(f"Missing permissions to auto-assign Gamer role to {member}")

                # Check if it's a game role and construct a rank select menu
                all_game_ranks = []
                game_choice = ""
                title = ""
                description = ""
                if self._role_id == Roles.GTA:
                    all_game_ranks = GTA_RANKS
                    game_choice = "gta"
                    title = "🚗  GTA Rank Selection"
                    description = "Select your current rank in Grand Theft Auto.\n*Claiming a new GTA rank will replace your previous one.*"
                elif self._role_id == Roles.VALORANT:
                    all_game_ranks = VALORANT_RANKS
                    game_choice = "valorant"
                    title = "🎯  Valorant Rank Selection"
                    description = "Select your current rank in Valorant.\n*Claiming a new Valorant rank will replace your previous one.*"
                elif self._role_id == Roles.MINECRAFT:
                    all_game_ranks = MINECRAFT_RANKS
                    game_choice = "minecraft"
                    title = "⛏️  Minecraft Rank Selection"
                    description = "Select your current rank in Minecraft.\n*Claiming a new Minecraft rank will replace your previous one.*"
                    
                if all_game_ranks:
                    resolved_ranks = []
                    for name, emoji_char, role_id in all_game_ranks:
                        r = await find_role_by_config_or_name(guild, role_id, name)
                        if r:
                            resolved_ranks.append((r, emoji_char, name))
                    if resolved_ranks:
                        rank_select_view = GameRankClaimView(game_choice, all_game_ranks, resolved_ranks)
                        embed = discord.Embed(
                            title=title,
                            description=f"✅ **{role.name}** added to your profile!\n\n" + description,
                            colour=0xC9A84C
                        )
                        embed.set_footer(text="The Richmen's · Est. 2024")
                        await interaction.followup.send(embed=embed, view=rank_select_view, ephemeral=True)
                        return

                await interaction.followup.send(f"✅ **{role.name}** added to your profile.", ephemeral=True)

    return RoleButton()


def _exclusive_role_button(role_id: int, emoji: str, label: str, exclusive_ids: list[int]):
    """
    Button that removes all other roles in the exclusive group
    before assigning the selected one. Used for Region and Age roles.
    """

    class ExclusiveRoleButton(discord.ui.Button):
        def __init__(self):
            super().__init__(
                label=label,
                emoji=emoji,
                style=discord.ButtonStyle.secondary,
                custom_id=f"role_exclusive_{role_id}",
            )
            self._role_id       = role_id
            self._exclusive_ids = exclusive_ids

        async def callback(self, interaction: discord.Interaction):
            await interaction.response.defer(ephemeral=True)
            member = interaction.user
            guild  = interaction.guild
            role   = guild.get_role(self._role_id)

            if not role:
                await interaction.followup.send("Role not found. Please contact staff.", ephemeral=True)
                return

            await assign_castaway_if_needed(member, guild)

            if role in member.roles:
                await member.remove_roles(role, reason="Self-removed via role menu")
                await interaction.followup.send(f"✅ **{role.name}** removed from your profile.", ephemeral=True)
                return

            to_remove = [guild.get_role(rid) for rid in self._exclusive_ids if rid != self._role_id]
            to_remove = [r for r in to_remove if r and r in member.roles]
            if to_remove:
                await member.remove_roles(*to_remove, reason="Exclusive role group — replacing")

            await member.add_roles(role, reason="Self-assigned via exclusive role menu")
            await interaction.followup.send(f"✅ You are now **{role.name}**.", ephemeral=True)

    return ExclusiveRoleButton()


def build_interest_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for role_id, emoji, label in INTEREST_ROLES:
        view.add_item(_role_button(role_id, emoji, label))
    return view


def build_game_roles_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for role_id, emoji, label in GAME_ROLES:
        view.add_item(_role_button(role_id, emoji, label))
    return view


def build_platform_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for role_id, emoji, label in PLATFORM_ROLES:
        view.add_item(_role_button(role_id, emoji, label))
    return view


def build_region_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for role_id, emoji, label in REGION_ROLES:
        view.add_item(_exclusive_role_button(role_id, emoji, label, REGION_ROLE_IDS))
    return view


def build_ping_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for role_id, emoji, label in PING_ROLES:
        view.add_item(_role_button(role_id, emoji, label, discord.ButtonStyle.primary))
    return view


def build_age_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for role_id, emoji, label in AGE_ROLES:
        view.add_item(_exclusive_role_button(role_id, emoji, label, AGE_ROLE_IDS))
    return view


# ── Game Rank Role Claim Views ──────────────────────────────────


class RankButton(discord.ui.Button):
    def __init__(self, role: discord.Role, emoji_char: str, game_name: str, all_ranks: list):
        clean_label = clean_role_name(role.name)
        super().__init__(
            label=clean_label,
            emoji=emoji_char,
            style=discord.ButtonStyle.secondary,
            custom_id=f"rank_btn_{game_name}_{role.id}"
        )
        self.role = role
        self.game_name = game_name
        self.all_ranks = all_ranks

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        member = interaction.user

        await assign_castaway_if_needed(member, guild)

        all_game_roles = []
        for name, _, role_id in self.all_ranks:
            r = await find_role_by_config_or_name(guild, role_id, name)
            if r:
                all_game_roles.append(r)

        roles_to_remove = [r for r in all_game_roles if r in member.roles and r.id != self.role.id]

        try:
            if roles_to_remove:
                await member.remove_roles(*roles_to_remove, reason=f"Replacing {self.game_name} rank role")
            
            if self.role not in member.roles:
                await member.add_roles(self.role, reason=f"Self-assigned {self.game_name} rank role")
                await interaction.followup.send(
                    f"✅ **{self.role.name}** has been added to your profile!",
                    ephemeral=True
                )
            else:
                await interaction.followup.send(
                    f"ℹ️ You already have the **{self.role.name}** role.",
                    ephemeral=True
                )
        except discord.Forbidden:
            await interaction.followup.send(
                "❌ I don't have permission to modify your roles. Please check my bot role hierarchy position.",
                ephemeral=True
            )


class ClearRankButton(discord.ui.Button):
    def __init__(self, game_name: str, all_ranks: list):
        super().__init__(
            label="Clear Rank Role",
            emoji="❌",
            style=discord.ButtonStyle.danger,
            custom_id=f"rank_clear_{game_name}"
        )
        self.game_name = game_name
        self.all_ranks = all_ranks

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        member = interaction.user

        await assign_castaway_if_needed(member, guild)

        all_game_roles = []
        for name, _, role_id in self.all_ranks:
            r = await find_role_by_config_or_name(guild, role_id, name)
            if r:
                all_game_roles.append(r)

        roles_to_remove = [r for r in all_game_roles if r in member.roles]

        if roles_to_remove:
            try:
                await member.remove_roles(*roles_to_remove, reason=f"Self-cleared {self.game_name} rank via button")
                await interaction.followup.send(
                    f"✅ Removed your **{self.game_name.upper()}** rank role from your profile.",
                    ephemeral=True
                )
            except discord.Forbidden:
                await interaction.followup.send(
                    "❌ I don't have permission to modify your roles. Please contact an admin.",
                    ephemeral=True
                )
        else:
            await interaction.followup.send(
                f"ℹ️ You don't have any **{self.game_name.upper()}** rank roles assigned.",
                ephemeral=True
            )


class GameRankClaimView(discord.ui.View):
    def __init__(self, game: str, ranks: list, resolved_ranks: list):
        super().__init__(timeout=180)
        self.game = game
        self.ranks = ranks
        
        for role, emoji_char, _ in resolved_ranks:
            self.add_item(RankButton(role, emoji_char, game, ranks))
            
        self.add_item(ClearRankButton(game, ranks))





# ── Gender Role Definitions & Views ─────────────────────────────

GENDER_ROLES = [
    ("Male", "♂️", Roles.GENDER_MALE),
    ("Female", "♀️", Roles.GENDER_FEMALE),
    ("Rather Not Say", "🤫", Roles.GENDER_OTHER),
]


def _gender_role_button(role_key: int, emoji: str, label: str):
    """
    Button that removes all other gender roles
    before assigning the selected one.
    """
    btn_id = label.lower().replace(" ", "_")
    class GenderRoleButton(discord.ui.Button):
        def __init__(self):
            super().__init__(
                label=label,
                emoji=emoji,
                style=discord.ButtonStyle.secondary,
                custom_id=f"role_gender_{btn_id}",
            )
            self._role_key = role_key
            self._label = label
            
        async def callback(self, interaction: discord.Interaction):
            await interaction.response.defer(ephemeral=True)
            member = interaction.user
            guild = interaction.guild
            
            # Try to find the target role dynamically or by config
            role = await find_role_by_config_or_name(guild, self._role_key, self._label)
            if not role:
                await interaction.followup.send(
                    f"❌ Role **{self._label}** not found in the server. Please contact staff.",
                    ephemeral=True
                )
                return
                
            await assign_castaway_if_needed(member, guild)
            
            if role in member.roles:
                await member.remove_roles(role, reason="Self-removed gender role")
                await interaction.followup.send(f"✅ **{role.name}** removed from your profile.", ephemeral=True)
                return
                
            # Identify and remove all other gender roles
            to_remove = []
            for name, _, key in GENDER_ROLES:
                if name != self._label:
                    other_role = await find_role_by_config_or_name(guild, key, name)
                    if other_role and other_role in member.roles:
                        to_remove.append(other_role)
                        
            if to_remove:
                await member.remove_roles(*to_remove, reason="Exclusive gender group — replacing")
                
            await member.add_roles(role, reason="Self-assigned gender role")
            await interaction.followup.send(f"✅ You are now **{role.name}**.", ephemeral=True)
            
    return GenderRoleButton()


def build_gender_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for label, emoji, role_key in GENDER_ROLES:
        view.add_item(_gender_role_button(role_key, emoji, label))
    return view


# ── Panel Embeds ──────────────────────────────────────────────

def _panel(title: str, description: str, colour: int = 0xC9A84C) -> discord.Embed:
    e = discord.Embed(title=title, description=description, colour=colour)
    e.set_footer(text="The Richmen's · Est. 2024")
    return e


PANELS = [
    (
        _panel(
            "✨  𝐆𝐄𝐍𝐄𝐑𝐀𝐋 𝐈𝐍𝐓𝐄𝐑𝐄𝐒𝐓𝐒",
            (
                "*Select the societies and clubs you wish to join within the Estate. Expand your presence across multiple circles.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "💼 `AVAILABLE GROUPS` — Broadcasters, Setup Barons, and Gamers."
            ),
        ),
        build_interest_view,
    ),
    (
        _panel(
            "🎮  𝐆𝐀𝐌𝐄 𝐓𝐈𝐓𝐋𝐄𝐒",
            (
                "*Unlock access to specific gaming divisions. Selecting a title automatically assigns the Gamer role and opens your rank dashboard.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "🏆 `ACTIVE LOBBIES` — Grand Theft Auto, Valorant, and Minecraft."
            ),
            0x3498DB,
        ),
        build_game_roles_view,
    ),
    (
        _panel(
            "🖥️  𝐏𝐋𝐀𝐓𝐅𝐎𝐑𝐌 𝐑𝐄𝐒𝐈𝐃𝐄𝐍𝐂𝐘",
            (
                "*Specify the hardware platforms you game, create, or develop on. Multiple platform tags are permitted.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "🖥️ `HARDWARE DEPARTMENTS` — PC, PlayStation, Xbox, Nintendo, Mac, Linux, and Mobile."
            ),
            0x5865F2,
        ),
        build_platform_view,
    ),
    (
        _panel(
            "🌍  𝐓𝐇𝐄 𝐒𝐄𝐀𝐒 & 𝐎𝐂𝐄𝐀𝐍𝐒",
            (
                "*Select the geographical ocean or sea of your residency. Only one active regional sea can be assigned at a time.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "🌊 `THE SEAS` — East Blue, North Blue, West Blue, South Blue, African Sea, Middle Blue, and Grand Line."
            ),
            0x57F287,
        ),
        build_region_view,
    ),
    (
        _panel(
            "📣  <b>𝐍𝝝𝐓𝐈𝐅𝐈𝐂𝐀𝐓𝐈𝝝𝐍 𝐏𝐈𝐍𝐆𝐒</b>",
            (
                "*Subscribe to direct announcements and updates. Customize which events notify your terminal.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "🔔 `DISPATCH LIST` — Server Announcements, Prizes, Creator Feeds, Events, and Tournaments."
            ),
            0xFEE75C,
        ),
        build_ping_view,
    ),
    (
        _panel(
            "🔞  𝐀𝐆𝐄 𝐃𝐄𝐂𝐋𝐀𝐑𝐀𝐓𝐈𝝝𝐍",
            (
                "*Declare your age bracket for access to maturity-restricted lounges. Choose one option.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "🔞 `ACCESS BRACKET` — Adult (18+) or Minor (18-)."
            ),
            0xED4245,
        ),
        build_age_view,
    ),
    (
        _panel(
            "⚧️  𝐆𝐄𝐍𝐃𝐄𝐑 𝐈𝐃𝐄𝐍𝐓𝐈𝐓𝐘",
            (
                "*Select your gender identity to personalize your resident credentials. Choose one option.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "⚧️ `IDENTITY TAGS` — Male, Female, or Rather Not Say."
            ),
            0xED49A8,
        ),
        build_gender_view,
    ),
]


# ── Cog ───────────────────────────────────────────────────────

class RolesCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        """Re-register all persistent views on bot restart so buttons stay active."""
        self.bot.add_view(build_interest_view())
        self.bot.add_view(build_game_roles_view())
        self.bot.add_view(build_platform_view())
        self.bot.add_view(build_region_view())
        self.bot.add_view(build_ping_view())
        self.bot.add_view(build_age_view())
        self.bot.add_view(build_gender_view())
        log.info("Persistent role menu views registered.")

    @discord.slash_command(
        name="setup-roles",
        description="Post all role selection panels to #claim-your-status. Staff only.",
    )
    @is_staff()
    async def setup_roles(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        channel = ctx.guild.get_channel(CHANNEL_CLAIM_STATUS)
        if not channel:
            await ctx.respond("❌ Could not find #claim-your-status channel.", ephemeral=True)
            return

        import config

        # Section 0: Top GIF Banner
        if config.ROLES_TOP_GIF:
            top_embed = discord.Embed(colour=0xC9A84C)
            top_embed.set_image(url=config.ROLES_TOP_GIF)
            await channel.send(embed=top_embed)

        # Header embed
        header = discord.Embed(
            title="⚜️  THE RESIDENT REGISTRY  ⚜️",
            description=(
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "*Welcome to the Estate registry. Define your identity, interests, platforms, regions, and credentials below. Your selections will customize your access, profile tags, and notifications across our luxury lounges.*\n\n"
                "📌  **ESSENTIAL GUIDANCE FOR RESIDENTS:**\n"
                "• **Interactions:** All buttons act as toggles. Click once to claim a role, click again to remove it.\n"
                "• **Exclusivity:** You may only claim **one Region, one Age, and one Gender** role at a time.\n"
                "• **Ranks Menu:** Activating any game title will auto-grant you the general `Gamer` role and pop up a temporary rank claim dashboard.\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━"
            ),
            colour=0xC9A84C,
        )
        header.set_footer(text="The Richmen's · Est. 2024")
        await channel.send(embed=header)

        for embed, view_builder in PANELS:
            await channel.send(embed=embed, view=view_builder())

        # Section 8: Bottom GIF Banner
        if config.ROLES_BOTTOM_GIF:
            bottom_embed = discord.Embed(colour=0xC9A84C)
            bottom_embed.set_image(url=config.ROLES_BOTTOM_GIF)
            await channel.send(embed=bottom_embed)

        await ctx.respond("✅ All role panels posted to #claim-your-status.", ephemeral=True)
        log.info(f"Role panels posted by {ctx.author}")

    @discord.slash_command(name="myroles", description="See which roles you currently have selected.")
    async def myroles(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        member = ctx.author
        member_role_ids = {r.id for r in member.roles}

        def check(roles):
            return [f"✅ {name}" if rid in member_role_ids else f"⬜ {name}" for rid, _, name in roles]

        # Check game rank roles
        async def check_game_rank(ranks):
            res = []
            for name, _, role_id in ranks:
                role = await find_role_by_config_or_name(ctx.guild, role_id, name)
                if role and role.id in member_role_ids:
                    res.append(f"✅ {role.name}")
            return res if res else ["⬜ *None*"]

        gta_val = await check_game_rank(GTA_RANKS)
        val_val = await check_game_rank(VALORANT_RANKS)
        mc_val  = await check_game_rank(MINECRAFT_RANKS)

        # Check gender roles
        async def check_gender_role():
            for name, _, key in GENDER_ROLES:
                role = await find_role_by_config_or_name(ctx.guild, key, name)
                if role and role.id in member_role_ids:
                    return f"✅ {role.name}"
            return "⬜ *None*"
            
        gender_val = await check_gender_role()

        embed = discord.Embed(
            title="💎  Your Current Roles",
            description="Here is everything you have selected in claim-your-status.",
            colour=0xC9A84C,
        )
        embed.add_field(name="🎮 Interests", value="\n".join(check(INTEREST_ROLES)), inline=True)
        embed.add_field(name="🕹️ Games",     value="\n".join(check(GAME_ROLES)),     inline=True)
        embed.add_field(name="🖥️ Platform", value="\n".join(check(PLATFORM_ROLES)), inline=True)
        embed.add_field(name="🌍 Region",   value="\n".join(check(REGION_ROLES)),   inline=False)
        embed.add_field(name="🚗 GTA Rank", value="\n".join(gta_val), inline=True)
        embed.add_field(name="🎯 Val Rank", value="\n".join(val_val), inline=True)
        embed.add_field(name="⛏️ MC Rank",  value="\n".join(mc_val),  inline=True)
        embed.add_field(name="📣 Pings",    value="\n".join(check(PING_ROLES)),     inline=True)
        embed.add_field(name="🔞 Age",      value="\n".join(check(AGE_ROLES)),      inline=True)
        embed.add_field(name="⚧️ Gender",    value=gender_val,                        inline=True)
        embed.set_footer(text="The Richmen's · Est. 2024")
        if member.display_avatar:
            embed.set_thumbnail(url=member.display_avatar.url)

        await ctx.respond(embed=embed, ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(RolesCog(bot))