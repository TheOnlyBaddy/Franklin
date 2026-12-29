# ============================================================
#  THE ARCHITECT BOT — utils/embeds.py
#  Reusable embed builder with The Richmen's luxury aesthetic
#  Every embed posted by the bot flows through here.
# ============================================================

from __future__ import annotations

import discord
from datetime import datetime
import config
from config import Colours, EMBED_FOOTER, EMBED_FOOTER_ICON


def _base(colour: int) -> discord.Embed:
    """Create a base embed with the standard footer and timestamp."""
    embed = discord.Embed(colour=colour, timestamp=datetime.utcnow())
    embed.set_footer(text=EMBED_FOOTER, icon_url=EMBED_FOOTER_ICON or None)
    return embed


# ── General Purpose ───────────────────────────────────────────

def info(title: str, description: str = "", colour: int = Colours.GOLD) -> discord.Embed:
    """Standard informational embed. Default colour is brand gold."""
    e = _base(colour)
    e.title = title
    if description:
        e.description = description
    return e


def success(title: str, description: str = "") -> discord.Embed:
    """Green success embed — used for confirmations."""
    e = _base(Colours.SUCCESS)
    e.title = f"✅  {title}"
    if description:
        e.description = description
    return e


def warning(title: str, description: str = "") -> discord.Embed:
    """Amber warning embed — used for cautions and notices."""
    e = _base(Colours.WARNING)
    e.title = f"⚠️  {title}"
    if description:
        e.description = description
    return e


def error(title: str, description: str = "") -> discord.Embed:
    """Red error embed — used for failures and rejections."""
    e = _base(Colours.DANGER)
    e.title = f"🚫  {title}"
    if description:
        e.description = description
    return e


def permission_denied_embed(
    command_name: str,
    required_rank: str,
    member: discord.Member | discord.User | None = None,
    eligible_ranks: list[str] | None = None,
    extra_details: str | None = None,
) -> discord.Embed:
    """
    Luxury styled access denied embed specifying required authority,
    the user's current rank, and authorized ranks.
    """
    embed = discord.Embed(
        title="🚫  Insufficient Permissions",
        description=(
            f"You do not have the required rank or authority to execute **/{command_name}**.\n"
            f"This command is restricted by the Estate Security Protocol."
        ),
        colour=Colours.DANGER,
        timestamp=datetime.utcnow(),
    )
    embed.add_field(
        name="Required Authority",
        value=f"🛡️ **{required_rank}**",
        inline=True,
    )

    current_rank = "Member"
    if member and isinstance(member, discord.Member):
        order = [
            (config.Roles.GODFATHER,   "The Godfather"),
            (config.Roles.UNDERBOSS,   "The Underboss"),
            (config.Roles.CONSIGLIERE, "The Consigliere"),
            (config.Roles.LAWYER,      "The Lawyer"),
            (config.Roles.ENFORCER,    "The Enforcer"),
            (config.Roles.SOLDIER,     "The Soldier"),
            (config.Roles.ASSOCIATE,   "The Associate"),
            (config.Roles.PROSPECT,    "The Prospect"),
        ]
        member_ids = {r.id for r in member.roles if r.id}
        member_names = {r.name.strip().lower() for r in member.roles}
        found_staff = False
        for role_id, name in order:
            if (role_id and role_id in member_ids) or name.lower() in member_names:
                current_rank = name
                found_staff = True
                break
        if not found_staff:
            if member.top_role and member.top_role.name != "@everyone":
                current_rank = member.top_role.name
            else:
                current_rank = "Castaway (Level 0)"

    embed.add_field(
        name="Your Current Rank",
        value=f"👤 **{current_rank}**",
        inline=True,
    )

    if eligible_ranks:
        ranks_str = "\n".join(f"• **{r}**" for r in eligible_ranks)
        embed.add_field(
            name="Authorized Estate Ranks",
            value=ranks_str,
            inline=False,
        )

    if extra_details:
        embed.add_field(name="Notice", value=extra_details, inline=False)

    embed.set_footer(text=EMBED_FOOTER, icon_url=EMBED_FOOTER_ICON or None)
    return embed


# ── Welcome ───────────────────────────────────────────────────

# ── Welcome & Onboarding State ────────────────────────────────

def compute_onboarding_state(member: discord.Member) -> dict:
    """
    Computes real, non-hardcoded onboarding state for a member.
    Returns resident ID, verification status, status configuration state,
    completion step counts, progress percentage, and access badge strings.
    """
    guild = member.guild

    # 1. Stable Resident ID calculation based on historical join timestamp index
    bot_count = sum(1 for m in guild.members if getattr(m, "bot", False))
    if member.joined_at and guild.members:
        humans = [m for m in guild.members if not getattr(m, "bot", False) and m.joined_at]
        humans.sort(key=lambda m: m.joined_at or datetime.utcnow())
        try:
            resident_num = humans.index(member) + 1
        except ValueError:
            resident_num = max(1, len(humans))
    else:
        resident_num = max(1, (guild.member_count or len(guild.members)) - bot_count)

    resident_id_str = f"#{resident_num:03d}"

    # 2. Verification state
    gentlemen_role_id = getattr(config.Roles, "GENTLEMEN", 0)
    stranger_role_id = getattr(config.Roles, "STRANGER", 0)

    is_verified = False
    if gentlemen_role_id and any(r.id == gentlemen_role_id for r in member.roles):
        is_verified = True
    elif stranger_role_id and not any(r.id == stranger_role_id for r in member.roles) and len(member.roles) > 1:
        is_verified = True

    # 3. Status/Role configuration state
    all_status_role_ids = set()
    try:
        from cogs.roles import PING_ROLES, PLATFORM_ROLES, REGION_ROLES, INTEREST_ROLES, AGE_ROLES, GENDER_ROLES
        for r_list in (PING_ROLES, PLATFORM_ROLES, REGION_ROLES, INTEREST_ROLES, AGE_ROLES):
            for item in r_list:
                if isinstance(item, tuple) and len(item) > 0 and isinstance(item[0], int):
                    all_status_role_ids.add(item[0])
        for item in GENDER_ROLES:
            if isinstance(item, tuple) and len(item) >= 3 and isinstance(item[2], int):
                all_status_role_ids.add(item[2])
    except Exception:
        pass

    has_status = any(r.id in all_status_role_ids for r in member.roles) if all_status_role_ids else False

    # 4. Step & Progress Calculation
    completed_steps = 1  # Step 1 (Join/Arrival registered) is done by default
    if is_verified:
        completed_steps += 1
    if has_status:
        completed_steps += 1

    total_steps = 3
    pct = int((completed_steps / total_steps) * 100)

    # Visual progress bar
    filled = completed_steps
    bar = "█" * (filled * 3) + "░" * ((total_steps - filled) * 3)

    is_complete = (completed_steps >= 3)
    status_badge = "🟢 ACCESS GRANTED" if is_verified else "🔴 ENTRANCE RESTRICTED"

    return {
        "resident_id": resident_id_str,
        "resident_number": resident_num,
        "is_verified": is_verified,
        "has_status": has_status,
        "completed_steps": completed_steps,
        "total_steps": total_steps,
        "pct": pct,
        "bar": bar,
        "is_complete": is_complete,
        "status_badge": status_badge,
    }


def welcome(member: discord.Member) -> discord.Embed:
    """
    State-aware, interactive Welcome Entrance embed for The Richmen's Estate.
    Hierarchy:
    1. Identity & Access Status Badge
    2. Resident Identity (Welcome, Resident ID, Joined date, Status)
    3. Onboarding Checklist (Dynamic 🟢 🟡 ⚪ states)
    4. Progress Indicator (ESTATE ACCESS X/3 COMPLETE)
    5. Flavor Quote
    6. Artwork
    7. Metadata Footer
    """
    state = compute_onboarding_state(member)
    guild = member.guild

    joined_ts = int(member.joined_at.timestamp()) if member.joined_at else int(datetime.utcnow().timestamp())

    verify_ch = guild.get_channel(config.Channels.VERIFY) if guild else None
    verify_mention = verify_ch.mention if verify_ch else "**#verify**"

    status_ch = guild.get_channel(config.Channels.CLAIM_STATUS) if guild else None
    status_mention = status_ch.mention if status_ch else "**#claim-your-status**"

    lounge_ch = guild.get_channel(config.Channels.LOUNGE) if guild else None
    lounge_mention = lounge_ch.mention if lounge_ch else "**#the-lounge**"

    guide_ch = guild.get_channel(config.Channels.ESTATE_GUIDE) if guild else None
    guide_mention = guide_ch.mention if guide_ch else "**#estate-guide**"

    # Build Checklist items dynamically based on user state
    if state["is_verified"]:
        v_check = "🟢 **Verify yourself**\n   └ *Estate access unlocked & verified*"
    else:
        v_check = f"🔴 **Verify yourself** — *Action Required*\n   └ *Visit {verify_mention} to accept bylaws & unlock full access*"

    if state["has_status"]:
        s_check = "🟢 **Set your status**\n   └ *Roles & notification preferences configured*"
    else:
        s_check = f"🟡 **Set your status** — *Optional Setup*\n   └ *Visit {status_mention} to select pings & gaming badges*"

    if state["is_verified"]:
        e_check = f"🟢 **Explore the estate**\n   └ *Meet citizens in {lounge_mention} & inspect {guide_mention}*"
    else:
        e_check = f"⚪ **Explore the estate**\n   └ *Complete verification in {verify_mention} to unlock all estate halls*"

    quote = config.get_random_quote()

    if state["is_complete"]:
        title = "🏛️  THE RICHMEN'S ESTATE — ESTATE ENTRANCE"
        status_header = "🟢  ACCESS GRANTED  ·  OFFICIAL RESIDENT"
        desc_intro = f"Welcome to **The Richmen's Estate**, {member.mention}.\nYour orientation is complete and full citizenship has been granted."
        colour = Colours.SUCCESS
    elif state["is_verified"]:
        title = "🏛️  THE RICHMEN'S ESTATE — ESTATE ENTRANCE"
        status_header = "🟢  ENTRANCE SECURED  ·  VERIFIED RESIDENT"
        desc_intro = f"Welcome, {member.mention}.\nYour arrival has been registered and verified in the estate archives."
        colour = Colours.GOLD
    else:
        title = "🏛️  THE RICHMEN'S ESTATE — ESTATE ENTRANCE"
        status_header = "🔴  ENTRANCE RESTRICTED  ·  VERIFICATION REQUIRED"
        desc_intro = f"Welcome, {member.mention}.\nYour arrival has been registered. Please complete verification to enter."
        colour = Colours.WARNING

    embed = discord.Embed(
        title=title,
        description=(
            f"**{status_header}**\n\n"
            f"{desc_intro}\n\n"
            f"👑 **RESIDENT {state['resident_id']}**\n"
            f"• **Joined:** <t:{joined_ts}:R>\n"
            f"• **Status:** `{'Verified Resident' if state['is_verified'] else 'Pending Verification'}`\n\n"
            f"**━━━━━━━━━━━━━━━━━━━━━━**\n"
            f"🗝️  **ESTATE ORIENTATION**\n\n"
            f"{v_check}\n\n"
            f"{s_check}\n\n"
            f"{e_check}\n\n"
            f"**━━━━━━━━━━━━━━━━━━━━━━**\n"
            f"📊  **ESTATE ACCESS — {state['completed_steps']}/{state['total_steps']} COMPLETE**\n"
            f"`[{state['bar']}]` **{state['pct']}%**\n\n"
            f"> ⚜️  *\"{quote}\"*"
        ),
        colour=colour,
        timestamp=datetime.utcnow(),
    )

    if member.display_avatar:
        embed.set_thumbnail(url=member.display_avatar.url)

    # Artwork placed lower in the visual hierarchy
    banner_url = getattr(config, "WELCOME_GIF", None) or getattr(config, "RULES_TOP_GIF", None)
    if not banner_url:
        banner_url = config.get_random_gif()
    if banner_url:
        embed.set_image(url=banner_url)

    embed.set_footer(
        text="The Richmen's Estate · Formal Entrance",
        icon_url=guild.icon.url if guild.icon else None,
    )
    return embed


def welcome_dm(member: discord.Member) -> discord.Embed:
    """Luxury onboarding direct message embed sent to arriving residents."""
    state = compute_onboarding_state(member)
    guild_id = member.guild.id

    verify_url = f"https://discord.com/channels/{guild_id}/{config.Channels.VERIFY}"
    status_url = f"https://discord.com/channels/{guild_id}/{config.Channels.CLAIM_STATUS}"
    lounge_url = f"https://discord.com/channels/{guild_id}/{config.Channels.LOUNGE}"

    embed = discord.Embed(
        title="🏛️  THE RICHMEN'S ESTATE — ESTATE ENTRANCE",
        description=(
            f"**🟢  ENTRANCE SECURED**\n\n"
            f"Welcome, **{member.mention}**. Your arrival has been registered.\n\n"
            f"👑 **RESIDENT {state['resident_id']}**\n\n"
            f"**━━━━━━━━━━━━━━━━━━━━━━**\n"
            f"🗝️  **ONBOARDING CHECKLIST**\n\n"
            f"• [🔐 **1. Verify Yourself**]({verify_url}) — Accept rules & unlock full estate access\n"
            f"• [⚙️ **2. Claim Your Status**]({status_url}) — Configure pings, games & platform tags\n"
            f"• [🗺️ **3. Explore The Lounge**]({lounge_url}) — Meet fellow residents in general chat\n\n"
            f"**━━━━━━━━━━━━━━━━━━━━━━**\n"
            f"👑  *From Stranger to King — the empire awaits your rise.*"
        ),
        colour=Colours.GOLD,
    )
    banner_url = getattr(config, "WELCOME_DM_GIF", None) or getattr(config, "WELCOME_GIF", None)
    if banner_url:
        embed.set_image(url=banner_url)
    embed.set_footer(text="The Richmen's Estate · Est. 2024")
    return embed


def farewell_dm(member: discord.Member | discord.User, guild: discord.Guild) -> discord.Embed:
    """Luxury farewell direct message embed dispatched when a resident departs."""
    invite_url = getattr(config, "SERVER_INVITE", "") or ""
    if not invite_url and getattr(guild, "vanity_url_code", None):
        invite_url = f"https://discord.gg/{guild.vanity_url_code}"

    embed = discord.Embed(
        title="🏛️  The Gates Remain Open — The Richmen's Estate",
        description=(
            f"Farewell, **{member.name}**.\n\n"
            f"Your departure from **{guild.name}** has been registered in the estate archives. "
            "We sincerely appreciate your residency and the contributions you brought to our sanctuary.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            + (
                f"### 🚪  Rejoining The Empire\n"
                f"Should you ever wish to return and reclaim your status, our gates remain unlocked:\n"
                f"🔗 **[Re-enter The Richmen's Estate]({invite_url})**\n\n"
                if invite_url
                else "### 🚪  Rejoining The Empire\n"
                "Should you ever choose to return to the estate, you will always be welcome back.\n\n"
            )
            + "👑  *From Stranger to King — an empire always remembers its former residents.*"
        ),
        colour=Colours.GOLD,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Formal Dispatch", icon_url=guild.icon.url if guild.icon else None)
    return embed


# ── Leveling ──────────────────────────────────────────────────

def level_up(member: discord.Member, new_level: int, role_name: str | None = None) -> discord.Embed:
    """Level-up notification embed sent to the channel where the trigger message was."""
    e = _base(Colours.GOLD)
    e.title = "⚔️  Rank Ascension"
    body = (
        f"{member.mention} has risen to **Level {new_level}**.\n\n"
    )
    if role_name:
        body += f"Your new title: **{role_name}**\n"
    body += "\n*The empire acknowledges your dedication.*"
    e.description = body
    if member.display_avatar:
        e.set_thumbnail(url=member.display_avatar.url)
    return e


def rank_card(
    member: discord.Member,
    level: int,
    xp_current: int,
    xp_needed: int,
    total_xp: int,
    rank: int,
    role_name: str,
    theme: str = "default",
    accent_color: str = "default",
    border_style: str = "blocks",
    background_url: str | None = None,
) -> discord.Embed:
    """Rank status card — returned by /rank command with customization support."""
    theme_colors = {
        "gold": Colours.GOLD,
        "emerald": 0x50C878,
        "neon": 0x00F0FF,
        "cyberpunk": 0xFF0055,
        "obsidian": 0x2A2A2A,
        "royal": 0x7B2CBF,
        "crimson": 0xE63946,
    }

    # Determine embed color
    embed_colour = Colours.DARK_GOLD if level >= 35 else Colours.GOLD
    if accent_color and accent_color.startswith("#"):
        try:
            embed_colour = int(accent_color.lstrip("#"), 16)
        except ValueError:
            pass
    elif theme in theme_colors:
        embed_colour = theme_colors[theme]

    e = _base(embed_colour)
    e.title = f"📊  {member.display_name}'s Status"

    bar_styles = {
        "blocks": ("█", "░"),
        "sparks": ("⚡", "·"),
        "diamonds": ("💎", "◇"),
        "flames": ("🔥", "·"),
        "stars": ("⭐", "·"),
    }
    fill_char, empty_char = bar_styles.get(border_style, ("█", "░"))

    # Progress bar — 20 blocks
    if level >= 40:
        bar = fill_char * 20
        progress_text = "👑  **MAX LEVEL REACHED**"
    else:
        filled = int((xp_current / xp_needed * 20)) if xp_needed else 20
        bar = fill_char * filled + empty_char * (20 - filled)
        progress_text = f"{xp_current:,} / {xp_needed:,} XP"

    e.description = (
        f"**Title:** {role_name}\n"
        f"**Level:** {level} / 40\n"
        f"**Server Rank:** #{rank}\n\n"
        f"`{bar}`\n"
        f"{progress_text}\n\n"
        f"**Total XP:** {total_xp:,}"
    )
    if member.display_avatar:
        e.set_thumbnail(url=member.display_avatar.url)
    if background_url and (background_url.startswith("http://") or background_url.startswith("https://")):
        e.set_image(url=background_url)
    return e


# ── Moderation ────────────────────────────────────────────────

def mod_action(
    action: str,
    target: discord.Member | discord.User,
    moderator: discord.Member,
    reason: str,
    duration: str | None = None,
) -> discord.Embed:
    """Moderation action embed — posted to mod-log channel."""
    colour_map = {
        "warn":  Colours.WARNING,
        "mute":  Colours.WARNING,
        "kick":  Colours.DANGER,
        "ban":   Colours.DANGER,
        "unban": Colours.SUCCESS,
        "unmute": Colours.SUCCESS,
    }
    icon_map = {
        "warn":  "⚠️",
        "mute":  "🔇",
        "kick":  "👢",
        "ban":   "🔨",
        "unban": "✅",
        "unmute": "🔊",
    }
    e = _base(colour_map.get(action, Colours.INFO))
    e.title = f"{icon_map.get(action, '⚙️')}  {action.upper()}"
    target_mention = getattr(target, "mention", str(target))
    target_id = getattr(target, "id", "Unknown")
    mod_mention = getattr(moderator, "mention", str(moderator) if moderator else "Estate Staff")
    e.add_field(name="Member", value=f"{target_mention} (`{target_id}`)", inline=False)
    e.add_field(name="Moderator", value=mod_mention, inline=True)
    if duration:
        e.add_field(name="Duration", value=duration, inline=True)
    e.add_field(name="Reason", value=reason or "No reason provided.", inline=False)
    if hasattr(target, "display_avatar") and target.display_avatar:
        e.set_thumbnail(url=target.display_avatar.url)
    return e


# ── YouTube / Spotlight ───────────────────────────────────────

def youtube_post(
    channel_name: str,
    video_title: str,
    video_url: str,
    thumbnail_url: str,
    channel_icon: str = "",
) -> discord.Embed:
    """New YouTube upload embed — posted to #spotlight."""
    e = _base(Colours.DANGER)  # YouTube red
    e.title = f"🎬  New Upload — {channel_name}"
    e.description = f"**[{video_title}]({video_url})**"
    if thumbnail_url:
        e.set_image(url=thumbnail_url)
    if channel_icon:
        e.set_author(name=channel_name, icon_url=channel_icon)
    return e


# ── Server Log ────────────────────────────────────────────────

def server_log(event: str, description: str, colour: int = Colours.INFO) -> discord.Embed:
    """Generic server event log embed — posted to audit log channel."""
    e = _base(colour)
    e.title = f"📋  {event}"
    e.description = description
    return e
