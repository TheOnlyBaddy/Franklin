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
from config import Channels, Roles
from discord.ext import commands, tasks
from sqlalchemy import select, func
from database.db import get_session
from database.models import MemberXP
from utils.embeds import level_up as levelup_embed, rank_card as rank_card_embed
from utils.checks import is_staff, is_moderator

log = logging.getLogger("architect.leveling")

# ── Config ────────────────────────────────────────────────────
CHANNEL_RANK_BOARD = Channels.RANK_BOARD
XP_COOLDOWN        = 60
XP_MIN             = 15
XP_MAX             = 25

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


def xp_for_level(level: int) -> int:
    if level == 0:
        return 0
    return int(100 * (level ** 1.5))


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


class LevelingCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._cooldowns: dict[int, datetime] = {}
        # Anti-spam: {user_id: [timestamps]}
        self._message_times: dict[int, list] = defaultdict(list)
        # Track warned users to avoid double-warns
        self._spam_warned: set[int] = set()
        self.weekly_leaderboard.start()

    def cog_unload(self):
        self.weekly_leaderboard.cancel()

    # ── Weekly Leaderboard Task ───────────────────────────────

    @tasks.loop(hours=24)
    async def weekly_leaderboard(self):
        """Posts the leaderboard every Sunday at 12:00 UTC."""
        now = datetime.now(timezone.utc)
        if now.weekday() != 6 or now.hour != 12:
            return

        for guild in self.bot.guilds:
            channel = guild.get_channel(CHANNEL_RANK_BOARD)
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
            await channel.send(embed=embed)
            log.info(f"Weekly leaderboard posted to {guild.name}")

    @weekly_leaderboard.before_loop
    async def before_weekly(self):
        await self.bot.wait_until_ready()

    @discord.slash_command(name="test-weekly-leaderboard", description="Force the weekly leaderboard to post immediately. Staff only.")
    @is_staff()
    async def test_weekly_leaderboard(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        posted = 0
        for guild in self.bot.guilds:
            channel = guild.get_channel(CHANNEL_RANK_BOARD)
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
            await channel.send(embed=embed)
            posted += 1
            
        await ctx.respond(f"✅ Forced weekly leaderboard posted on {posted} guilds.", ephemeral=True)

    # ── XP on Message ─────────────────────────────────────────

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild:
            return
        if message.type != discord.MessageType.default:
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
        
        # 2x XP Booster Perk
        is_booster = isinstance(message.author, discord.Member) and message.author.premium_since is not None
        multiplier = 2 if is_booster else 1
        xp_gained = int(random.randint(XP_MIN, XP_MAX) * multiplier)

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
            await self._handle_level_up(message.author, message.guild, new_level)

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

        log.info(f"Auto-warned {member} for spam (strike {strike})")

    # ── Level-Up Handler ──────────────────────────────────────

    async def _handle_level_up(self, member: discord.Member, guild: discord.Guild, new_level: int) -> None:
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
            log.error(f"Missing permissions to update roles for {member}")
            return
        except discord.HTTPException as e:
            log.error(f"Role update failed for {member}: {e}")
            return

        # Post to #rank-board at role-change thresholds only
        if new_level in LEVEL_ROLES:
            channel = guild.get_channel(CHANNEL_RANK_BOARD)
            if channel:
                embed = levelup_embed(member, new_level, role_name)
                try:
                    await channel.send(embed=embed)
                except discord.HTTPException as e:
                    log.error(f"Failed to send level-up message: {e}")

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
        await ctx.defer(ephemeral=False)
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
        )
        await ctx.respond(embed=embed)

    # ── /leaderboard ──────────────────────────────────────────

    @discord.slash_command(name="leaderboard", description="Top 10 members by XP in The Richmen's.")
    async def leaderboard(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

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

    # ── /xp group (Staff Only) ────────────────────────────────
    xp_admin = discord.SlashCommandGroup(name="xp", description="Manage member XP and leveling. Staff only.")

    @xp_admin.command(name="give", description="Award XP to a member. Staff only.")
    @is_staff()
    async def givexp(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to award XP to", required=True),
        amount: discord.Option(int, "Amount of XP to give", required=True),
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
            await self._handle_level_up(member, ctx.guild, new_level)

        await ctx.respond(
            f"✅ Awarded **{amount:,} XP** to **{member.display_name}**.\n"
            f"They are now Level **{new_level}** with **{record.total_xp:,}** total XP.",
            ephemeral=True,
        )
        log.info(f"{ctx.author} gave {amount} XP to {member}")

    # ── /setlevel ─────────────────────────────────────────────

    @xp_admin.command(name="setlevel", description="Set a member's level directly. Staff only.")
    @is_staff()
    async def setlevel(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to set level for", required=True),
        level: discord.Option(int, "Level to set (0-40)", required=True),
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

        await self._handle_level_up(member, ctx.guild, level)
        await ctx.respond(
            f"✅ **{member.display_name}** has been set to **Level {level}**.",
            ephemeral=True,
        )
        log.info(f"{ctx.author} set {member}'s level to {level}")

    # ── /resetxp ──────────────────────────────────────────────

    @xp_admin.command(name="reset", description="Wipe a member's XP and reset to Level 0. Staff only.")
    @is_staff()
    async def resetxp(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to reset", required=True),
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

        # Reset rank roles — assign Castaway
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
        log.info(f"{ctx.author} reset {member}'s XP")


def setup(bot: discord.Bot):
    bot.add_cog(LevelingCog(bot))