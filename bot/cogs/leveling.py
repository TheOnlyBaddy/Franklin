# ============================================================
#  THE ARCHITECT BOT — cogs/leveling.py
#  XP, leveling, rank roles, leaderboard
#  New: /givexp, /setlevel, /resetxp, weekly leaderboard,
#       level-up DM, anti-spam detection
# ============================================================

import logging
import random
from collections import defaultdict
from datetime import datetime, timezone, timedelta

import discord
import config
from config import Channels, Roles
from discord.ext import commands, tasks
from sqlalchemy import select, func
from database.db import get_session
from database.models import MemberXP, UserRankCardConfig
from utils.embeds import level_up as levelup_embed, rank_card as rank_card_embed
from utils.checks import is_staff, is_moderator
from cogs.xp_events import set_xp_multiplier, get_xp_multiplier_info, XPEventsCog

log = logging.getLogger("architect.leveling")

# ── Config ────────────────────────────────────────────────────
XP_COOLDOWN        = 60
XP_MIN             = 5
XP_MAX             = 12


def get_rank_board_channel(guild: discord.Guild | None) -> discord.TextChannel | None:
    """Dynamically resolves #rank-board text channel in the guild."""
    if not guild:
        return None
    ch_id = getattr(config.Channels, "RANK_BOARD", 0)
    if ch_id:
        ch = guild.get_channel(ch_id)
        if ch:
            return ch
    for ch in guild.text_channels:
        clean = ch.name.lower().replace("・", "-").replace(" ", "-")
        if "rank-board" in clean or "rankboard" in clean or "leaderboard" in clean:
            config.Channels.RANK_BOARD = ch.id
            return ch
    return None

# Anti-spam: warn if X messages in Y seconds
SPAM_MESSAGE_LIMIT = 5
SPAM_WINDOW_SECONDS = 3

# ── Level → Role Mapping ──────────────────────────────────────
LEVEL_ROLES: dict[int, tuple[int, str]] = {
    0:  (Roles.CASTAWAY, "Castaway"),
    1:  (Roles.DECKHAND, "Deckhand"),
    5:  (Roles.CABIN_BOY, "Cabin Boy"),
    10: (Roles.ROOKIE, "Rookie"),
    15: (Roles.SUPERNOVA, "Supernova"),
    20: (Roles.VICE_ADMIRAL, "Vice Admiral"),
    25: (Roles.FLEET_ADMIRAL, "Fleet Admiral"),
    30: (Roles.WARLORD, "Warlord"),
    35: (Roles.YONKO, "Yonko"),
    40: (Roles.KING, "The King of The Richmen's"),
}

ALL_RANK_ROLE_IDS: list[int] = [v[0] for v in LEVEL_ROLES.values()]
SORTED_THRESHOLDS = sorted(LEVEL_ROLES.keys(), reverse=True)


def sync_level_roles():
    """Synchronize module-level level roles mapping with live Roles IDs."""
    LEVEL_ROLES.update({
        0:  (Roles.CASTAWAY, "Castaway"),
        1:  (Roles.DECKHAND, "Deckhand"),
        5:  (Roles.CABIN_BOY, "Cabin Boy"),
        10: (Roles.ROOKIE, "Rookie"),
        15: (Roles.SUPERNOVA, "Supernova"),
        20: (Roles.VICE_ADMIRAL, "Vice Admiral"),
        25: (Roles.FLEET_ADMIRAL, "Fleet Admiral"),
        30: (Roles.WARLORD, "Warlord"),
        35: (Roles.YONKO, "Yonko"),
        40: (Roles.KING, "The King of The Richmen's"),
    })
    ALL_RANK_ROLE_IDS.clear()
    ALL_RANK_ROLE_IDS.extend([v[0] for v in LEVEL_ROLES.values() if v[0]])
    global SORTED_THRESHOLDS
    SORTED_THRESHOLDS = sorted(LEVEL_ROLES.keys(), reverse=True)


def xp_for_level(level: int) -> int:
    if level == 0:
        return 0
    return int(250 * (level ** 1.85))


def level_from_xp(total_xp: int) -> int:
    level = 0
    accumulated = 0
    while level < 40:
        needed = xp_for_level(level + 1)
        if accumulated + needed > total_xp:
            break
        accumulated += needed
        level += 1
    return level


def xp_progress(total_xp: int) -> tuple[int, int, int]:
    level = 0
    remaining = total_xp
    while level < 40:
        needed = xp_for_level(level + 1)
        if remaining < needed:
            break
        remaining -= needed
        level += 1
    next_needed = xp_for_level(level + 1) if level < 40 else 0
    return level, remaining, next_needed


def total_xp_for_level(target_level: int) -> int:
    """Total XP needed to reach a specific level from 0."""
    total = 0
    for l in range(1, target_level + 1):
        total += xp_for_level(l)
    return total


def role_for_level(level: int) -> tuple[int, str]:
    for threshold in SORTED_THRESHOLDS:
        if level >= threshold:
            return LEVEL_ROLES[threshold]
    return LEVEL_ROLES[0]


# ── Card Theme & Style Constants & Views ──────────────────────
THEME_LEVEL_REQUIREMENTS = {
    "gold": 0,
    "emerald": 5,
    "neon": 15,
    "cyberpunk": 25,
    "obsidian": 30,
    "royal": 35,
    "crimson": 40,
}

THEME_NAMES = {
    "gold": "Gold Standard (Level 0)",
    "emerald": "Emerald (Level 5)",
    "neon": "Midnight Neon (Level 15)",
    "cyberpunk": "Cyberpunk (Level 25)",
    "obsidian": "Obsidian Dark (Level 30)",
    "royal": "Royal Velvet (Level 35)",
    "crimson": "Crimson Flame (Level 40)",
}

STYLE_NAMES = {
    "blocks": "Standard Blocks (█)",
    "sparks": "Sparks (⚡)",
    "diamonds": "Diamonds (💎)",
    "flames": "Flames (🔥)",
    "stars": "Stars (⭐)",
}


class RankCardThemeSelect(discord.ui.Select):
    def __init__(self, user_level: int, current_theme: str):
        options = []
        for theme_key, required_lvl in THEME_LEVEL_REQUIREMENTS.items():
            unlocked = user_level >= required_lvl
            label = THEME_NAMES[theme_key]
            options.append(
                discord.SelectOption(
                    label=label,
                    value=theme_key,
                    description="Unlocked" if unlocked else f"Requires Level {required_lvl}",
                    default=(theme_key == current_theme),
                    emoji="✅" if unlocked else "🔒"
                )
            )
        super().__init__(
            placeholder="Select a card theme...",
            min_values=1,
            max_values=1,
            options=options,
        )
        self.user_level = user_level

    async def callback(self, interaction: discord.Interaction):
        selected_theme = self.values[0]
        req_lvl = THEME_LEVEL_REQUIREMENTS.get(selected_theme, 0)
        if self.user_level < req_lvl:
            await interaction.response.send_message(
                f"❌ You need to reach **Level {req_lvl}** to unlock the {THEME_NAMES[selected_theme]} theme!",
                ephemeral=True
            )
            return

        async with await get_session() as session:
            result = await session.execute(
                select(UserRankCardConfig).where(
                    UserRankCardConfig.guild_id == interaction.guild_id,
                    UserRankCardConfig.user_id == interaction.user.id,
                )
            )
            card_cfg = result.scalar_one_or_none()
            if not card_cfg:
                card_cfg = UserRankCardConfig(
                    guild_id=interaction.guild_id,
                    user_id=interaction.user.id,
                    theme=selected_theme,
                )
                session.add(card_cfg)
            else:
                card_cfg.theme = selected_theme
            await session.commit()

        await interaction.response.send_message(
            f"🎨 Theme updated to **{THEME_NAMES[selected_theme]}**!",
            ephemeral=True
        )


class RankCardStyleSelect(discord.ui.Select):
    def __init__(self, current_style: str):
        options = [
            discord.SelectOption(label="Standard Blocks (█)", value="blocks", default=(current_style == "blocks"), emoji="█"),
            discord.SelectOption(label="Sparks (⚡)", value="sparks", default=(current_style == "sparks"), emoji="⚡"),
            discord.SelectOption(label="Diamonds (💎)", value="diamonds", default=(current_style == "diamonds"), emoji="💎"),
            discord.SelectOption(label="Flames (🔥)", value="flames", default=(current_style == "flames"), emoji="🔥"),
            discord.SelectOption(label="Stars (⭐)", value="stars", default=(current_style == "stars"), emoji="⭐"),
        ]
        super().__init__(
            placeholder="Select progress bar style...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        selected_style = self.values[0]
        async with await get_session() as session:
            result = await session.execute(
                select(UserRankCardConfig).where(
                    UserRankCardConfig.guild_id == interaction.guild_id,
                    UserRankCardConfig.user_id == interaction.user.id,
                )
            )
            card_cfg = result.scalar_one_or_none()
            if not card_cfg:
                card_cfg = UserRankCardConfig(
                    guild_id=interaction.guild_id,
                    user_id=interaction.user.id,
                    border_style=selected_style,
                )
                session.add(card_cfg)
            else:
                card_cfg.border_style = selected_style
            await session.commit()

        await interaction.response.send_message(
            f"✨ Progress bar style updated to **{STYLE_NAMES.get(selected_style, selected_style)}**!",
            ephemeral=True
        )


class RankCardCustomizerView(discord.ui.View):
    def __init__(self, user_level: int, current_theme: str, current_style: str):
        super().__init__(timeout=180)
        self.add_item(RankCardThemeSelect(user_level, current_theme))
        self.add_item(RankCardStyleSelect(current_style))


class LevelingCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._cooldowns: dict[int, datetime] = {}
        # Anti-spam: {user_id: [timestamps]}
        self._message_times: dict[int, list] = defaultdict(list)
        # Track warned users to avoid double-warns
        self._spam_warned: set[int] = set()
        # Ignored channels set
        self._xp_ignored_channels: set[int] = set()
        self.weekly_leaderboard.start()

    def cog_unload(self):
        self.weekly_leaderboard.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        sync_level_roles()

    # ── Weekly Leaderboard Task ───────────────────────────────

    @tasks.loop(hours=24)
    async def weekly_leaderboard(self):
        """Posts the leaderboard every Sunday at 12:00 UTC."""
        now = datetime.now(timezone.utc)
        if now.weekday() != 6 or now.hour != 12:
            return

        for guild in self.bot.guilds:
            if guild.id != config.GUILD_ID:
                continue
            channel = get_rank_board_channel(guild)
            if not channel:
                continue

            async with await get_session() as session:
                result = await session.execute(
                    select(MemberXP)
                    .where(MemberXP.guild_id == guild.id)
                    .order_by(MemberXP.total_xp.desc())
                    .limit(10)
                )
                top = result.scalars().all()

            if not top:
                continue

            embed = discord.Embed(
                title="🏆  Weekly Leaderboard — The Richmen's",
                description="The top members of the estate this week.",
                colour=0xC9A84C,
                timestamp=datetime.utcnow(),
            )
            medals = ["🥇", "🥈", "🥉"]
            lines = []
            for i, record in enumerate(top):
                member = guild.get_member(record.user_id)
                name = member.display_name if member else f"Unknown ({record.user_id})"
                level, _, _ = xp_progress(record.total_xp)
                _, role_name = role_for_level(level)
                prefix = medals[i] if i < 3 else f"`#{i + 1}`"
                lines.append(f"{prefix} **{name}** — Level {level} · {record.total_xp:,} XP\n　　*{role_name}*")

            embed.description = "\n\n".join(lines)
            embed.set_footer(text="The Richmen's · Est. 2024")
            try:
                await channel.send(embed=embed)
            except discord.HTTPException as e:
                log.error(f"  ❌  Leveling XP     : Failed to post weekly leaderboard — {e}")
            log.info(f"  👑  Leveling XP     : Weekly leaderboard posted to {guild.name}")

    @weekly_leaderboard.before_loop
    async def before_weekly(self):
        await self.bot.wait_until_ready()

    # ── XP on Message ─────────────────────────────────────────

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return
        if message.type != discord.MessageType.default:
            return
        if message.channel.id in self._xp_ignored_channels:
            return

        user_id = message.author.id
        now = datetime.utcnow()

        # ── Anti-Spam Detection ───────────────────────────────
        times = self._message_times[user_id]
        times.append(now)
        # Keep only messages within the spam window
        cutoff = now - timedelta(seconds=SPAM_WINDOW_SECONDS)
        self._message_times[user_id] = [t for t in times if t > cutoff]

        if len(self._message_times[user_id]) >= SPAM_MESSAGE_LIMIT:
            if user_id not in self._spam_warned:
                # Skip spam warnings for staff members
                STAFF_ROLE_NAMES = {"The Godfather", "The Underboss", "The Consigliere", "The Lawyer", "The Enforcer", "The Soldier", "The Associate", "The Prospect"}
                if isinstance(message.author, discord.Member):
                    if any(r.name in STAFF_ROLE_NAMES for r in message.author.roles):
                        return
                self._spam_warned.add(user_id)
                await self._auto_spam_warn(message)
                return
        else:
            # Reset spam warning if they calm down
            self._spam_warned.discard(user_id)

        # ── XP Cooldown ───────────────────────────────────────
        last = self._cooldowns.get(user_id)
        if last and (now - last).total_seconds() < XP_COOLDOWN:
            return

        self._cooldowns[user_id] = now
        
        # Multiplier calculations: Booster perk, Global event, Channel multiplier
        is_booster = isinstance(message.author, discord.Member) and message.author.premium_since is not None
        booster_mult = 2.0 if is_booster else 1.0
        global_mult, _ = get_xp_multiplier_info()
        ch_mult = XPEventsCog._channel_multipliers.get(message.channel.id, 1.0)

        total_mult = booster_mult * global_mult * ch_mult
        xp_gained = int(random.randint(XP_MIN, XP_MAX) * total_mult)

        async with await get_session() as session:
            result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == message.guild.id,
                    MemberXP.user_id == user_id,
                )
            )
            record = result.scalar_one_or_none()

            if record is None:
                record = MemberXP(
                    guild_id=message.guild.id,
                    user_id=user_id,
                    total_xp=0,
                    current_level=0,
                    messages_sent=0,
                    last_xp_at=now,
                    joined_at=now,
                )
                session.add(record)

            old_level = record.current_level
            record.total_xp += xp_gained
            record.messages_sent += 1
            record.last_xp_at = now
            new_level = level_from_xp(record.total_xp)
            record.current_level = new_level
            await session.commit()

        if new_level > old_level:
            await self._handle_level_up(message.author, message.guild, new_level, old_level=old_level)
        else:
            await self._sync_member_level_role(message.author, message.guild, new_level)

    async def _auto_spam_warn(self, message: discord.Message) -> None:
        """Issues an automatic warning for spam detection."""
        from database.models import Warning
        member = message.author
        guild  = message.guild

        async with await get_session() as session:
            warning = Warning(
                guild_id=guild.id,
                user_id=member.id,
                moderator_id=self.bot.user.id,
                reason="Auto-warn: Spam detection — too many messages too quickly.",
                created_at=datetime.utcnow(),
            )
            session.add(warning)
            await session.commit()

            result = await session.execute(
                select(func.count()).where(
                    Warning.guild_id == guild.id,
                    Warning.user_id == member.id,
                )
            )
            strike = result.scalar()

        # DM the member
        try:
            await member.send(
                embed=discord.Embed(
                    title="⚠️  Auto-Warning — Spam Detected",
                    description=(
                        f"You were automatically warned for sending messages too quickly.\n\n"
                        f"**Strike:** {strike} of 5\n\n"
                        "Please slow down. Further violations will result in escalating consequences."
                    ),
                    colour=0xF39C12,
                )
            )
        except discord.Forbidden:
            pass

        # Log to incident-logs
        from cogs.moderation import CH_INCIDENT_LOGS
        log_channel = guild.get_channel(CH_INCIDENT_LOGS)
        if log_channel:
            embed = discord.Embed(
                title="⚠️  AUTO-WARN — Spam",
                colour=0xF39C12,
                timestamp=datetime.utcnow(),
            )
            embed.add_field(name="Member", value=f"{member.mention} (`{member.id}`)", inline=False)
            embed.add_field(name="Strike", value=f"{strike} of 5", inline=True)
            embed.add_field(name="Reason", value="Auto-warn: Spam detection", inline=False)
            embed.set_footer(text="The Richmen's · Est. 2024")
            await log_channel.send(embed=embed)

        log.info(f"🔨 [MODERATION] Franklin warned @{member.name} for spam (strike {strike})")

    # ── Level-Up Handler ──────────────────────────────────────
 
    async def _handle_level_up(
        self,
        member: discord.Member,
        guild: discord.Guild,
        new_level: int,
        old_level: int = 0,
    ) -> None:
        log.info(f"  🎉  Level up       : @{member.name} reached level {new_level}")
        role_id, role_name = role_for_level(new_level)

        roles_to_remove = [
            guild.get_role(rid)
            for rid in ALL_RANK_ROLE_IDS
            if rid != role_id
        ]
        roles_to_remove = [r for r in roles_to_remove if r and r in member.roles]
        new_role = guild.get_role(role_id)

        try:
            if roles_to_remove:
                await member.remove_roles(*roles_to_remove, reason="Rank progression")
            if new_role and new_role not in member.roles:
                await member.add_roles(new_role, reason=f"Reached Level {new_level}")
        except discord.Forbidden:
            log.error(f"  ❌  Leveling XP     : Missing permissions to update roles for @{member.name}")
            return
        except discord.HTTPException as e:
            log.error(f"  ❌  Leveling XP     : Role update failed for @{member.name} — {e}")
            return

        # Resolve target channel: #rank-board
        channel = get_rank_board_channel(guild)
        is_new_role = (new_level in LEVEL_ROLES)

        # Generate Luxury Level-Up Card Image
        card_file = None
        try:
            from utils.cards import generate_level_up_card
            card_bytes = await generate_level_up_card(
                member=member,
                old_level=old_level,
                new_level=new_level,
                role_name=role_name,
            )
            card_file = discord.File(card_bytes, filename=f"levelup_{member.id}_{new_level}.png")
        except Exception as e:
            log.error(f"  ❌  Leveling XP     : Failed to generate level-up card for @{member.name} — {e}", exc_info=e)

        if channel:
            if is_new_role and role_name:
                headline = (
                    f"👑 **{member.mention} has ascended to Level {new_level}!**\n"
                    f"⚔️ **NEW RANK TITLE UNLOCKED:** **`{role_name.upper()}`**\n"
                    f"*The empire acknowledges your rise.*"
                )
            else:
                headline = (
                    f"🎉 **{member.mention} has reached Level {new_level}! GG!**\n"
                    f"🎖️ **Current Title:** *{role_name}* · Keep dominating the estate!"
                )

            try:
                if card_file:
                    await channel.send(content=headline, file=card_file)
                else:
                    embed = levelup_embed(member, new_level, role_name)
                    await channel.send(content=headline, embed=embed)
                log.info(f"  🏆  Leveling XP     : Dispatched Level-Up Card for @{member.display_name} (Level {old_level} -> {new_level}) to #{channel.name}")
            except discord.HTTPException as e:
                log.error(f"  ❌  Leveling XP     : Failed to send level-up card to #{channel.name} — {e}")

        # Send official ascension DM on rank milestone
        if is_new_role and role_name:
            try:
                await self._send_levelup_dm(member, new_level, role_name)
            except Exception as e:
                log.debug(f"Notice sending levelup DM to {member}: {e}")

    async def _sync_member_level_role(self, member: discord.Member, guild: discord.Guild, level: int) -> None:
        """Ensures member has the exact rank role corresponding to their level, regardless of leaderboard position."""
        target_role_id, target_role_name = role_for_level(level)
        target_role = guild.get_role(target_role_id)

        roles_to_remove = [
            guild.get_role(rid)
            for rid in ALL_RANK_ROLE_IDS
            if rid != target_role_id
        ]
        roles_to_remove = [r for r in roles_to_remove if r and r in member.roles]

        try:
            if roles_to_remove:
                await member.remove_roles(*roles_to_remove, reason="Level role synchronization")
            if target_role and target_role not in member.roles:
                await member.add_roles(target_role, reason=f"Level role assignment for Level {level}")
                log.info(f"  🎖️  Leveling XP     : Assigned level role '{target_role_name}' to @{member.display_name} (Level {level})")
        except discord.Forbidden:
            log.error(f"  ❌  Leveling XP     : Missing permissions to manage level roles for @{member.name}")
        except discord.HTTPException as e:
            log.error(f"  ❌  Leveling XP     : Failed to sync level roles for @{member.name} — {e}")

    async def _send_levelup_dm(self, member: discord.Member, level: int, role_name: str) -> None:
        """Send a level-up DM to the member when they earn a new rank title."""
        embed = discord.Embed(
            title="⚔️  Rank Ascension — The Richmen's Estate",
            description=(
                f"Congratulations **{member.display_name}**.\n\n"
                f"You have risen to **Level {level}**.\n"
                f"Your new title: **{role_name}**\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "*The empire acknowledges your dedication.*"
            ),
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        if member.display_avatar:
            embed.set_thumbnail(url=member.display_avatar.url)
        try:
            await member.send(embed=embed)
        except discord.Forbidden:
            pass

    # ── /rank ─────────────────────────────────────────────────

    @discord.slash_command(name="rank", description="View your current rank and XP progress.")
    async def rank(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to check (leave empty for yourself)", required=False),
    ) -> None:
        await ctx.defer()
        target = member or ctx.author

        async with await get_session() as session:
            result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == target.id,
                )
            )
            record = result.scalar_one_or_none()

        if record is None:
            await ctx.respond(embed=discord.Embed(description=f"{target.mention} hasn't earned any XP yet.", colour=0xC9A84C))
            return

        async with await get_session() as session:
            rank_result = await session.execute(
                select(func.count()).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.total_xp > record.total_xp,
                )
            )
            server_rank = rank_result.scalar() + 1

            card_result = await session.execute(
                select(UserRankCardConfig).where(
                    UserRankCardConfig.guild_id == ctx.guild.id,
                    UserRankCardConfig.user_id == target.id,
                )
            )
            card_cfg = card_result.scalar_one_or_none()

        level, xp_current, xp_needed = xp_progress(record.total_xp)
        _, role_name = role_for_level(level)
        embed = rank_card_embed(
            member=target,
            level=level,
            xp_current=xp_current,
            xp_needed=xp_needed if xp_needed else xp_current,
            total_xp=record.total_xp,
            rank=server_rank,
            role_name=role_name,
            theme=card_cfg.theme if card_cfg else "default",
            accent_color=card_cfg.accent_color if card_cfg else "default",
            border_style=card_cfg.border_style if card_cfg else "blocks",
            background_url=card_cfg.background_url if card_cfg else None,
        )
        await ctx.respond(embed=embed)

    # ── /rankcard ─────────────────────────────────────────────

    rankcard = discord.SlashCommandGroup("rankcard", "Customize your /rank status card.")

    @rankcard.command(name="customize", description="Customize your rank card theme and progress style.")
    async def rankcard_customize(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            xp_result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == ctx.author.id,
                )
            )
            xp_rec = xp_result.scalar_one_or_none()
            user_lvl = xp_rec.current_level if xp_rec else 0

            card_result = await session.execute(
                select(UserRankCardConfig).where(
                    UserRankCardConfig.guild_id == ctx.guild.id,
                    UserRankCardConfig.user_id == ctx.author.id,
                )
            )
            card_cfg = card_result.scalar_one_or_none()
            cur_theme = card_cfg.theme if card_cfg else "gold"
            cur_style = card_cfg.border_style if card_cfg else "blocks"

        embed = discord.Embed(
            title="🎨  Rank Card Customizer",
            description=(
                f"Customize how your `/rank` card looks!\n\n"
                f"**Your Current Level:** Level {user_lvl}\n"
                f"**Active Theme:** `{THEME_NAMES.get(cur_theme, cur_theme)}`\n"
                f"**Active Style:** `{STYLE_NAMES.get(cur_style, cur_style)}`\n\n"
                f"Use the drop-down menus below to pick your unlocked themes and progress bar styles."
            ),
            colour=0xC9A84C
        )
        view = RankCardCustomizerView(user_lvl, cur_theme, cur_style)
        await ctx.respond(embed=embed, view=view, ephemeral=True)

    @rankcard.command(name="background", description="Set a custom background image URL for your rank card (Level 20+).")
    async def rankcard_background(
        self,
        ctx: discord.ApplicationContext,
        url: discord.Option(str, "Image URL (http:// or https://), or 'none' to remove", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            xp_result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == ctx.author.id,
                )
            )
            xp_rec = xp_result.scalar_one_or_none()
            user_lvl = xp_rec.current_level if xp_rec else 0

            if user_lvl < 20:
                await ctx.respond(
                    embed=discord.Embed(
                        description="❌ You must be **Level 20** or higher to set a custom background image!",
                        colour=0xE63946
                    ),
                    ephemeral=True
                )
                return

            card_result = await session.execute(
                select(UserRankCardConfig).where(
                    UserRankCardConfig.guild_id == ctx.guild.id,
                    UserRankCardConfig.user_id == ctx.author.id,
                )
            )
            card_cfg = card_result.scalar_one_or_none()

            if url.lower() == "none":
                if card_cfg:
                    card_cfg.background_url = None
                    await session.commit()
                await ctx.respond(embed=discord.Embed(description="🖼️ Custom background image removed.", colour=0x50C878), ephemeral=True)
                return

            if not (url.startswith("http://") or url.startswith("https://")):
                await ctx.respond(
                    embed=discord.Embed(description="❌ Invalid URL! Must start with `http://` or `https://`.", colour=0xE63946),
                    ephemeral=True
                )
                return

            if not card_cfg:
                card_cfg = UserRankCardConfig(
                    guild_id=ctx.guild.id,
                    user_id=ctx.author.id,
                    background_url=url,
                )
                session.add(card_cfg)
            else:
                card_cfg.background_url = url
            await session.commit()

        embed = discord.Embed(description="🖼️ Custom background image updated successfully!", colour=0x50C878)
        embed.set_image(url=url)
        await ctx.respond(embed=embed, ephemeral=True)

    @rankcard.command(name="color", description="Set a custom accent color for your rank card (Hex code, e.g. #FF5733).")
    async def rankcard_color(
        self,
        ctx: discord.ApplicationContext,
        hex_color: discord.Option(str, "Hex color code (e.g. #FF5733), or 'default' to reset", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            xp_result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == ctx.author.id,
                )
            )
            xp_rec = xp_result.scalar_one_or_none()
            user_lvl = xp_rec.current_level if xp_rec else 0

            if user_lvl < 10:
                await ctx.respond(
                    embed=discord.Embed(description="❌ You must be **Level 10** or higher to set custom accent colors!", colour=0xE63946),
                    ephemeral=True
                )
                return

            card_result = await session.execute(
                select(UserRankCardConfig).where(
                    UserRankCardConfig.guild_id == ctx.guild.id,
                    UserRankCardConfig.user_id == ctx.author.id,
                )
            )
            card_cfg = card_result.scalar_one_or_none()

            if hex_color.lower() == "default":
                if card_cfg:
                    card_cfg.accent_color = "default"
                    await session.commit()
                await ctx.respond(embed=discord.Embed(description="🎨 Accent color reset to theme default.", colour=0x50C878), ephemeral=True)
                return

            val = hex_color.lstrip("#")
            if len(val) != 6:
                await ctx.respond(embed=discord.Embed(description="❌ Invalid hex color! Format must be like `#FF5733`.", colour=0xE63946), ephemeral=True)
                return
            try:
                col_int = int(val, 16)
            except ValueError:
                await ctx.respond(embed=discord.Embed(description="❌ Invalid hex color!", colour=0xE63946), ephemeral=True)
                return

            if not card_cfg:
                card_cfg = UserRankCardConfig(
                    guild_id=ctx.guild.id,
                    user_id=ctx.author.id,
                    accent_color=f"#{val.upper()}",
                )
                session.add(card_cfg)
            else:
                card_cfg.accent_color = f"#{val.upper()}"
            await session.commit()

        await ctx.respond(embed=discord.Embed(description=f"🎨 Accent color updated to `#{val.upper()}`!", colour=col_int), ephemeral=True)

    @rankcard.command(name="reset", description="Reset your rank card customization to default settings.")
    async def rankcard_reset(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            result = await session.execute(
                select(UserRankCardConfig).where(
                    UserRankCardConfig.guild_id == ctx.guild.id,
                    UserRankCardConfig.user_id == ctx.author.id,
                )
            )
            card_cfg = result.scalar_one_or_none()
            if card_cfg:
                await session.delete(card_cfg)
                await session.commit()
        await ctx.respond(embed=discord.Embed(description="🔄 Rank card customization reset to defaults.", colour=0x50C878), ephemeral=True)

    # ── /leaderboard ──────────────────────────────────────────

    @discord.slash_command(name="leaderboard", description="Top 10 members by XP in The Richmen's.")
    async def leaderboard(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer()
        async with await get_session() as session:
            result = await session.execute(
                select(MemberXP)
                .where(MemberXP.guild_id == ctx.guild.id)
                .order_by(MemberXP.total_xp.desc())
                .limit(10)
            )
            top = result.scalars().all()

        if not top:
            await ctx.respond(embed=discord.Embed(description="No XP data yet. Start chatting to earn your rank.", colour=0xC9A84C))
            return

        embed = discord.Embed(title="🏆  The Richmen's Leaderboard", colour=0xC9A84C, timestamp=datetime.utcnow())
        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for i, record in enumerate(top):
            member = ctx.guild.get_member(record.user_id)
            name = member.display_name if member else f"Unknown ({record.user_id})"
            level, _, _ = xp_progress(record.total_xp)
            _, role_name = role_for_level(level)
            prefix = medals[i] if i < 3 else f"`#{i + 1}`"
            lines.append(f"{prefix} **{name}** — Level {level} · {record.total_xp:,} XP\n　　*{role_name}*")

        embed.description = "\n\n".join(lines)
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /xp Slash Command Group ───────────────────────────────

    xp_group = discord.SlashCommandGroup(
        name="xp",
        description="Manage member XP, leveling, multipliers, and ignored channels. Staff only.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )

    @xp_group.command(name="give", description="Award XP to a member. Staff only.")
    @is_staff()
    async def xp_give(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Target member to receive XP", required=True),
        amount: discord.Option(int, "Amount of XP to award", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        if amount <= 0:
            await ctx.respond("❌ XP amount must be positive.", ephemeral=True)
            return

        async with await get_session() as session:
            result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == member.id,
                )
            )
            record = result.scalar_one_or_none()

            if record is None:
                record = MemberXP(
                    guild_id=ctx.guild.id,
                    user_id=member.id,
                    total_xp=0,
                    current_level=0,
                    messages_sent=0,
                    last_xp_at=datetime.utcnow(),
                    joined_at=datetime.utcnow(),
                )
                session.add(record)

            old_level = record.current_level
            record.total_xp += amount
            new_level = level_from_xp(record.total_xp)
            record.current_level = new_level
            await session.commit()

        if new_level > old_level:
            await self._handle_level_up(member, ctx.guild, new_level, old_level=old_level)

        await ctx.respond(
            f"✅ Awarded **{amount:,} XP** to **{member.display_name}**.\n"
            f"They are now Level **{new_level}** with **{record.total_xp:,}** total XP.",
            ephemeral=True,
        )
        log.info(f"  ⚡  Leveling XP     : @{ctx.author.name} gave {amount} XP to @{member.name}")

    @xp_group.command(name="setlevel", description="Set a member's level (0-40). Staff only.")
    @is_staff()
    async def xp_setlevel(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Target member", required=True),
        level: discord.Option(int, "Target level (0-40)", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        if not 0 <= level <= 40:
            await ctx.respond("❌ Level must be between 0 and 40.", ephemeral=True)
            return

        new_total_xp = total_xp_for_level(level)

        async with await get_session() as session:
            result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == member.id,
                )
            )
            record = result.scalar_one_or_none()

            if record is None:
                record = MemberXP(
                    guild_id=ctx.guild.id,
                    user_id=member.id,
                    total_xp=new_total_xp,
                    current_level=level,
                    messages_sent=0,
                    last_xp_at=datetime.utcnow(),
                    joined_at=datetime.utcnow(),
                )
                session.add(record)
            else:
                record.total_xp = new_total_xp
                record.current_level = level

            await session.commit()

        await self._handle_level_up(member, ctx.guild, level, old_level=max(0, level - 1))
        await ctx.respond(
            f"✅ **{member.display_name}** has been set to **Level {level}**.",
            ephemeral=True,
        )
        log.info(f"  ⚡  Leveling XP     : @{ctx.author.name} set @{member.name}'s level to Level {level}")

    @xp_group.command(name="reset", description="Reset a member's XP to Level 0. Staff only.")
    @is_staff()
    async def xp_reset(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Target member to reset", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            result = await session.execute(
                select(MemberXP).where(
                    MemberXP.guild_id == ctx.guild.id,
                    MemberXP.user_id == member.id,
                )
            )
            record = result.scalar_one_or_none()

            if record is None:
                await ctx.respond(f"❌ **{member.display_name}** has no XP data.", ephemeral=True)
                return

            record.total_xp = 0
            record.current_level = 0
            record.messages_sent = 0
            await session.commit()

        roles_to_remove = [ctx.guild.get_role(rid) for rid in ALL_RANK_ROLE_IDS]
        roles_to_remove = [r for r in roles_to_remove if r and r in member.roles]
        castaway = ctx.guild.get_role(LEVEL_ROLES[0][0])

        try:
            if roles_to_remove:
                await member.remove_roles(*roles_to_remove, reason="XP reset by staff")
            if castaway:
                await member.add_roles(castaway, reason="XP reset — back to Level 0")
        except discord.Forbidden:
            pass

        await ctx.respond(
            f"✅ **{member.display_name}**'s XP has been reset to 0. They are now Level 0 — Castaway.",
            ephemeral=True,
        )
        log.info(f"  ⚡  Leveling XP     : @{ctx.author.name} reset @{member.name}'s XP")

    @xp_group.command(name="globalmultiplier", description="Set a server-wide global XP event multiplier. Staff only.")
    @is_staff()
    async def xp_globalmultiplier(
        self,
        ctx: discord.ApplicationContext,
        multiplier: discord.Option(float, "XP multiplier value (e.g. 2.0 for double, 1.0 to reset)", required=True),
        duration_minutes: discord.Option(int, "Event duration in minutes", required=False, default=60) = 60,
    ) -> None:
        await ctx.defer(ephemeral=True)
        if multiplier <= 1.0:
            set_xp_multiplier(1.0, datetime.now(timezone.utc))
            await ctx.respond("✅ Global XP multiplier has been reset to **1.0x**.", ephemeral=True)
            return

        dur = duration_minutes if duration_minutes is not None else 60
        end_time = datetime.now(timezone.utc) + timedelta(minutes=dur)
        set_xp_multiplier(multiplier, end_time)

        await ctx.respond(
            f"⚡ **{multiplier}x Global XP Event Active!**\n"
            f"Duration: **{dur} minutes** (ends <t:{int(end_time.timestamp())}:R>)",
            ephemeral=True,
        )
        log.info(f"  ⚡  Leveling XP     : @{ctx.author.name} set global XP multiplier to {multiplier}x for {dur}m")

    @xp_group.command(name="channelmultiplier", description="Set an XP multiplier for a specific channel. Staff only.")
    @is_staff()
    async def xp_channelmultiplier(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(
            discord.abc.GuildChannel,
            "Target channel to set multiplier for",
            channel_types=[
                discord.ChannelType.text,
                discord.ChannelType.voice,
            ],
            required=True,
        ),
        multiplier: discord.Option(float, "XP multiplier value (e.g. 2.0 for double, 1.0 to reset)", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        if multiplier <= 1.0 or multiplier <= 0:
            XPEventsCog._channel_multipliers.pop(channel.id, None)
            await ctx.respond(f"✅ XP multiplier removed from {channel.mention} (reset to 1.0x).", ephemeral=True)
        else:
            XPEventsCog._channel_multipliers[channel.id] = multiplier
            await ctx.respond(f"⚡ {channel.mention} now has a **{multiplier}x** XP multiplier!", ephemeral=True)
        log.info(f"  ⚡  Leveling XP     : @{ctx.author.name} set channel XP multiplier for #{channel.name} to {multiplier}x")

    @xp_group.command(name="ignore", description="Toggle XP earning on/off for a channel. Staff only.")
    @is_staff()
    async def xp_ignore(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(
            discord.abc.GuildChannel,
            "Target channel to toggle ignore",
            channel_types=[
                discord.ChannelType.text,
                discord.ChannelType.voice,
            ],
            required=True,
        ),
    ) -> None:
        await ctx.defer(ephemeral=True)
        if channel.id in self._xp_ignored_channels:
            self._xp_ignored_channels.remove(channel.id)
            await ctx.respond(f"✅ XP earning **enabled** in {channel.mention}.", ephemeral=True)
        else:
            self._xp_ignored_channels.add(channel.id)
            await ctx.respond(f"🚫 XP earning **disabled** in {channel.mention}.", ephemeral=True)

    @xp_group.command(name="ignorelist", description="View all channels currently ignored for XP. Staff only.")
    @is_staff()
    async def xp_ignorelist(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        if not self._xp_ignored_channels:
            await ctx.respond("No channels are currently ignored for XP.", ephemeral=True)
            return

        lines = []
        for ch_id in self._xp_ignored_channels:
            ch = ctx.guild.get_channel(ch_id)
            name = ch.mention if ch else f"<#{ch_id}>"
            lines.append(f"• {name}")

        embed = discord.Embed(
            title="🚫 Ignored XP Channels",
            description="\n".join(lines),
            colour=0xC9A84C,
        )
        await ctx.respond(embed=embed, ephemeral=True)

    @xp_group.command(name="status", description="View active global and channel XP multipliers. Staff only.")
    @is_staff()
    async def xp_status(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        lines = []
        mult, end = get_xp_multiplier_info()
        if mult == 1.0 or end is None:
            lines.append("⚡ **Global XP Multiplier**: 1.0x (Standard)")
        else:
            lines.append(f"⚡ **Global XP Multiplier**: **{mult}x** (ends <t:{int(end.timestamp())}:R>)")

        if XPEventsCog._channel_multipliers:
            lines.append("\n**Channel Multipliers:**")
            for ch_id, ch_m in XPEventsCog._channel_multipliers.items():
                ch_obj = ctx.guild.get_channel(ch_id)
                ch_name = ch_obj.mention if ch_obj else f"<#{ch_id}>"
                lines.append(f"• {ch_name}: **{ch_m}x**")

        embed = discord.Embed(
            title="⚡  Estate XP Multiplier Status",
            description="\n".join(lines),
            colour=0xC9A84C,
        )
        await ctx.respond(embed=embed, ephemeral=True)

    @xp_group.command(name="syncall", description="Synchronize level roles for all members. Staff only.")
    @is_staff()
    async def xp_syncall(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            result = await session.execute(
                select(MemberXP).where(MemberXP.guild_id == ctx.guild.id)
            )
            all_records = result.scalars().all()

        if not all_records:
            await ctx.respond("❌ No XP data records found in database.", ephemeral=True)
            return

        synced_count = 0
        for record in all_records:
            m = ctx.guild.get_member(record.user_id)
            if not m:
                continue

            lvl = level_from_xp(record.total_xp)
            await self._sync_member_level_role(m, ctx.guild, lvl)
            synced_count += 1

        await ctx.respond(
            f"✅ Successfully synchronized level roles for **{synced_count}** members across the server!",
            ephemeral=True,
        )
        log.info(f"  ⚡  Leveling XP     : @{ctx.author.name} ran /xp syncall — synchronized {synced_count} members")


def setup(bot: discord.Bot):
    bot.add_cog(LevelingCog(bot))