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
        member_ids = {r.id for r in member.roles}
        found_staff = False
        for role_id, name in order:
            if role_id in member_ids:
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

def welcome(member: discord.Member) -> discord.Embed:
    """
    Welcome embed sent to #welcome when a new member joins.
    Luxury-themed, on-brand, guides member to next steps.
    """
    # Calculate human residents (strictly excluding bot accounts)
    bot_count = sum(1 for m in member.guild.members if getattr(m, "bot", False))
    if member.guild.member_count:
        resident_number = max(1, member.guild.member_count - bot_count)
    else:
        resident_number = max(1, sum(1 for m in member.guild.members if not getattr(m, "bot", False)))

    quote = config.get_random_quote()

    verify_ch = member.guild.get_channel(config.Channels.VERIFY)
    claim_status_ch = member.guild.get_channel(config.Channels.CLAIM_STATUS)

    verify_mention = verify_ch.mention if verify_ch else "#verify"
    claim_mention = claim_status_ch.mention if claim_status_ch else "#claim-your-status"

    e = _base(Colours.GOLD)
    e.title = "⚜️  ESTATE ENTRANCE SECURED  ⚜️"
    e.description = (
        f"**{member.mention}**, your arrival has been registered. Welcome to your sanctuary.\n\n"
        f"👑  **RESIDENT ID:** ` #{resident_number} `\n\n"
        f"Before making new friends, there are a few things you need to do:\n\n"
        f"• Click {verify_mention} to read the server rules and unlock the estate\n"
        f"• Head to {claim_mention} to edit your notifications & roles\n"
        f"• Scroll down for game floors & **#the-lounge** and make yourself comfortable; check out the server!\n\n"
        f"**DONE!!**\n"
        f"**Officially in The Richmen's Estate!** 👑\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"> ⚜️  *\"{quote}\"*"
    )
    if member.display_avatar:
        e.set_thumbnail(url=member.display_avatar.url)
    e.set_image(url=config.get_random_gif())
    return e


def welcome_dm(member: discord.Member) -> discord.Embed:
    """Luxury onboarding direct message embed sent to arriving residents."""
    guild_id = member.guild.id
    embed = discord.Embed(
        title="✨  Welcome to The Richmen's Estate  🏛️",
        description=(
            f"**{member.mention}**, your arrival has been registered. Welcome to your sanctuary. 🚪\n\n"
            "Before making new friends, there are a few things you need to do:\n\n"
            f"• Click [#verify](https://discord.com/channels/{guild_id}/{config.Channels.VERIFY}) to read the server rules and unlock the estate\n"
            f"• Head to [#claim-your-status](https://discord.com/channels/{guild_id}/{config.Channels.CLAIM_STATUS}) to edit your notifications & roles\n"
            f"• Scroll down for game floors & introduce yourself in [#the-lounge](https://discord.com/channels/{guild_id}/{config.Channels.LOUNGE}) and make yourself comfortable!\n\n"
            "**DONE!!**\n"
            "**Officially in The Richmen's Estate!** 👑\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👑  *From Stranger to King — the empire awaits your rise.*"
        ),
        colour=Colours.GOLD,
    )
    embed.set_image(url=config.WELCOME_DM_GIF)
    embed.set_footer(text="The Richmen's · Est. 2024")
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
) -> discord.Embed:
    """Rank status card — returned by /rank command."""
    e = _base(Colours.DARK_GOLD if level >= 35 else Colours.GOLD)
    e.title = f"📊  {member.display_name}'s Status"

    # Progress bar — 20 blocks
    if level >= 40:
        bar = "█" * 20
        progress_text = "👑  **MAX LEVEL REACHED**"
    else:
        filled = int((xp_current / xp_needed * 20)) if xp_needed else 20
        bar = "█" * filled + "░" * (20 - filled)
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
