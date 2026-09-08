# ============================================================
#  THE ARCHITECT BOT — cogs/server_tools.py
#  /lockdown, /unban-list, /slowmode-all, /archive
#  /pin, /move, /massrole, /xpignore
#  Raid detection — auto-lockdown on mass joins
# ============================================================

import logging
from datetime import datetime, timezone, timedelta
from collections import deque
import discord
import config
from discord.ext import commands
from config import Channels
from utils.checks import is_staff, is_moderator, is_godfather
from utils.embeds import server_log, permission_denied_embed

log = logging.getLogger("architect.server_tools")

CH_INCIDENT_LOGS = Channels.INCIDENT_LOGS

# Raid detection config
RAID_JOIN_THRESHOLD = 10   # joins within window = raid
RAID_TIME_WINDOW    = 60   # seconds


class ServerToolsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._recent_joins: deque = deque()
        self._lockdown_active: bool = False
        self._xp_ignored_channels: set[int] = set()

    # ── /lockdown ─────────────────────────────────────────────

    @discord.slash_command(
        name="lockdown",
        description="Lock every channel in the server. Godfather/Underboss only.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    # Music Locker channels are included in lockdown by default
    # Members cannot send commands during a lockdown

    async def lockdown(
        self,
        ctx: discord.ApplicationContext,
        reason: discord.Option(str, "Reason for lockdown", required=False, default="Emergency lockdown"),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not any(r.name in {"The Godfather", "The Underboss", "The Consigliere"} for r in ctx.author.roles):
            embed = permission_denied_embed(
                command_name="lockdown",
                required_rank="The Consigliere or above (Senior Command)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        self._lockdown_active = True
        everyone = ctx.guild.default_role
        locked = 0

        for channel in ctx.guild.text_channels:
            try:
                await channel.set_permissions(everyone, send_messages=False, reason=f"Lockdown: {reason}")
                locked += 1
            except discord.Forbidden:
                pass

        embed = discord.Embed(
            title="🔒  SERVER LOCKDOWN ACTIVE",
            description=(
                f"**Reason:** {reason}\n\n"
                "All channels have been locked.\n"
                "Only staff can send messages.\n\n"
                "*Staff are handling the situation.*"
            ),
            colour=0xE74C3C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's · Est. 2024")

        # Post in general
        general = ctx.guild.get_channel(Channels.LOUNGE)
        if general:
            await general.send(embed=embed)

        log_embed = server_log("🔒 Server Lockdown", f"**By:** {ctx.author.mention}\n**Reason:** {reason}\n**Channels locked:** {locked}", 0xE74C3C)
        ch = ctx.guild.get_channel(CH_INCIDENT_LOGS)
        if ch:
            await ch.send(embed=log_embed)

        await ctx.respond(f"✅ Lockdown active. {locked} channels locked.", ephemeral=True)
        log.info(f"{ctx.author} initiated server lockdown: {reason}")

    @discord.slash_command(
        name="unlockdown",
        description="Lift server lockdown. Godfather/Underboss only.",
        default_member_permissions=discord.Permissions(administrator=True),
    )
    async def unlockdown(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        if not any(r.name in {"The Godfather", "The Underboss", "The Consigliere"} for r in ctx.author.roles):
            embed = permission_denied_embed(
                command_name="unlockdown",
                required_rank="The Consigliere or above (Senior Command)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss", "The Consigliere"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        self._lockdown_active = False
        everyone = ctx.guild.default_role
        unlocked = 0

        for channel in ctx.guild.text_channels:
            try:
                await channel.set_permissions(everyone, send_messages=None, reason="Lockdown lifted")
                unlocked += 1
            except discord.Forbidden:
                pass

        embed = discord.Embed(
            title="🔓  Lockdown Lifted",
            description="The server lockdown has been lifted. You may speak freely.",
            colour=0x2ECC71,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        general = ctx.guild.get_channel(Channels.LOUNGE)
        if general:
            await general.send(embed=embed)

        await ctx.respond(f"✅ Lockdown lifted. {unlocked} channels unlocked.", ephemeral=True)
        log.info(f"{ctx.author} lifted server lockdown")

    # ── /unban-list ───────────────────────────────────────────

    @discord.slash_command(
        name="unbanlist",
        description="View all banned members. Staff only.",
        default_member_permissions=discord.Permissions(ban_members=True),
    )
    @is_staff()
    async def unbanlist(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        bans = [entry async for entry in ctx.guild.bans()]

        if not bans:
            await ctx.respond("No members are currently banned.", ephemeral=True)
            return

        lines = []
        for entry in bans[:20]:
            reason = entry.reason or "No reason provided"
            lines.append(f"**{entry.user}** (`{entry.user.id}`) — {reason[:50]}")

        embed = discord.Embed(
            title=f"🔨  Ban List ({len(bans)} total)",
            description="\n".join(lines),
            colour=0xE74C3C,
        )
        if len(bans) > 20:
            embed.set_footer(text=f"Showing 20 of {len(bans)} banned members · The Richmen's")
        else:
            embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── /slowmode-all ─────────────────────────────────────────

    @discord.slash_command(
        name="slowmodeall",
        description="Apply slowmode to all channels. Staff only.",
        default_member_permissions=discord.Permissions(manage_channels=True),
    )
    @is_staff()
    async def slowmodeall(
        self,
        ctx: discord.ApplicationContext,
        seconds: discord.Option(int, "Slowmode in seconds (0 to remove)", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        seconds = max(0, min(seconds, 21600))
        updated = 0

        for channel in ctx.guild.text_channels:
            try:
                await channel.edit(slowmode_delay=seconds)
                updated += 1
            except discord.Forbidden:
                pass

        action = f"set to {seconds}s" if seconds > 0 else "removed"
        await ctx.respond(f"✅ Slowmode {action} on {updated} channels.", ephemeral=True)
        log.info(f"{ctx.author} set slowmode to {seconds}s on all channels")

    # ── /pin ──────────────────────────────────────────────────

    @discord.slash_command(
        name="pin",
        description="Pin a message by ID. Staff only.",
        default_member_permissions=discord.Permissions(manage_messages=True),
    )
    @is_staff()
    async def pin(
        self,
        ctx: discord.ApplicationContext,
        message_id: discord.Option(str, "Message ID to pin", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        try:
            msg = await ctx.channel.fetch_message(int(message_id))
            await msg.pin(reason=f"Pinned by {ctx.author}")
            await ctx.respond("✅ Message pinned.", ephemeral=True)
        except discord.NotFound:
            await ctx.respond("❌ Message not found.", ephemeral=True)
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to pin.", ephemeral=True)

    # ── /move ─────────────────────────────────────────────────

    @discord.slash_command(
        name="move",
        description="Move a member to a voice channel. Staff only.",
        default_member_permissions=discord.Permissions(move_members=True),
    )
    @is_staff()
    async def move(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to move", required=True),
        channel: discord.Option(discord.VoiceChannel, "Destination voice channel", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not member.voice:
            await ctx.respond("❌ That member is not in a voice channel.", ephemeral=True)
            return

        try:
            await member.move_to(channel, reason=f"Moved by {ctx.author}")
            await ctx.respond(f"✅ Moved **{member.display_name}** to **{channel.name}**.", ephemeral=True)
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to move that member.", ephemeral=True)

    # ── /massrole ─────────────────────────────────────────────

    @discord.slash_command(
        name="massrole",
        description="Add or remove a role from all members. Godfather only.",
        default_member_permissions=discord.Permissions(manage_roles=True),
    )
    async def massrole(
        self,
        ctx: discord.ApplicationContext,
        action: discord.Option(str, "Add or remove", required=True, choices=["add", "remove"]),
        role: discord.Option(discord.Role, "Role to assign or remove", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if not any(r.name in {"The Godfather", "The Underboss"} for r in ctx.author.roles):
            embed = permission_denied_embed(
                command_name="massrole",
                required_rank="The Underboss or above (Estate Command)",
                member=ctx.author,
                eligible_ranks=["The Godfather", "The Underboss"],
            )
            await ctx.respond(embed=embed, ephemeral=True)
            return

        count = 0
        for member in ctx.guild.members:
            if member.bot:
                continue
            try:
                if action == "add" and role not in member.roles:
                    await member.add_roles(role, reason=f"Mass role by {ctx.author}")
                    count += 1
                elif action == "remove" and role in member.roles:
                    await member.remove_roles(role, reason=f"Mass role by {ctx.author}")
                    count += 1
            except discord.Forbidden:
                pass

        await ctx.respond(
            f"✅ {action.capitalize()}ed **{role.name}** {'to' if action == 'add' else 'from'} **{count}** members.",
            ephemeral=True,
        )
        log.info(f"{ctx.author} mass {action}ed {role.name} to {count} members")

    # ── /xpignore group ───────────────────────────────────────

    xpignore_group = discord.SlashCommandGroup(
        name="xpignore",
        description="Manage channels ignored by the XP system. Staff only.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )

    @xpignore_group.command(name="toggle", description="Toggle XP earning on/off for a channel. Staff only.")
    @is_staff()
    async def xpignore(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to toggle", required=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        if channel.id in self._xp_ignored_channels:
            self._xp_ignored_channels.discard(channel.id)
            await ctx.respond(f"✅ {channel.mention} will now earn XP.", ephemeral=True)
        else:
            self._xp_ignored_channels.add(channel.id)
            await ctx.respond(f"✅ {channel.mention} is now XP-ignored.", ephemeral=True)

    @xpignore_group.command(name="list", description="View all XP-ignored channels. Staff only.")
    @is_staff()
    async def xpignorelist(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        if not self._xp_ignored_channels:
            await ctx.respond("No channels are currently XP-ignored.", ephemeral=True)
            return

        lines = [ctx.guild.get_channel(cid).mention for cid in self._xp_ignored_channels if ctx.guild.get_channel(cid)]
        embed = discord.Embed(title="🚫  XP Ignored Channels", description="\n".join(lines), colour=0xC9A84C)
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── Gallery & Meme Interceptors ──────────────────────────────────

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return

        if message.channel.id in [Channels.GALLERY, Channels.RICH_MEMES]:
            has_valid_media = False
            
            if message.attachments:
                for att in message.attachments:
                    is_media_content = att.content_type and (att.content_type.startswith("image/") or att.content_type.startswith("video/"))
                    is_media_ext = any(att.filename.lower().endswith(ext) for ext in [
                        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".bmp",
                        ".mp4", ".mov", ".mkv", ".webm", ".avi", ".flv"
                    ])
                    if is_media_content or is_media_ext:
                        has_valid_media = True
                        break

            if not has_valid_media:
                try:
                    await message.delete()
                    # Send temporary warning message in the channel that self-deletes after 7 seconds
                    lounge_ch = message.guild.get_channel(Channels.LOUNGE)
                    mention = lounge_ch.mention if lounge_ch else "#the-lounge"
                    await message.channel.send(
                        f"⚠️ {message.author.mention}, you may only post media (photo, video, or GIF) uploads in {message.channel.mention}. Chatting belongs in {mention}.",
                        delete_after=7
                    )
                except Exception as e:
                    log.error(f"Failed to clean up plain text media message in #{message.channel.name}: {e}")

    # ── Raid Detection ────────────────────────────────────────

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.guild.id != config.GUILD_ID or self._lockdown_active:
            return

        now = datetime.now(timezone.utc)
        self._recent_joins.append(now)

        # Clean joins outside window
        cutoff = now - timedelta(seconds=RAID_TIME_WINDOW)
        while self._recent_joins and self._recent_joins[0] < cutoff:
            self._recent_joins.popleft()

        if len(self._recent_joins) >= RAID_JOIN_THRESHOLD:
            await self._trigger_raid_lockdown(member.guild)

    async def _trigger_raid_lockdown(self, guild: discord.Guild) -> None:
        if self._lockdown_active:
            return

        self._lockdown_active = True
        everyone = guild.default_role
        locked = 0

        for channel in guild.text_channels:
            try:
                await channel.set_permissions(everyone, send_messages=False, reason="Auto-lockdown: Raid detected")
                locked += 1
            except discord.Forbidden:
                pass

        # Alert staff
        ch = guild.get_channel(CH_INCIDENT_LOGS)
        if ch:
            embed = discord.Embed(
                title="🚨  RAID DETECTED — AUTO LOCKDOWN",
                description=(
                    f"**{len(self._recent_joins)}** members joined within **{RAID_TIME_WINDOW} seconds**.\n\n"
                    f"Server has been automatically locked down.\n"
                    f"Use `/unlockdown` to lift when safe.\n\n"
                    f"**Channels locked:** {locked}"
                ),
                colour=0xE74C3C,
                timestamp=datetime.utcnow(),
            )
            embed.set_footer(text="The Richmen's · Est. 2024")
            await ch.send(embed=embed)

        log.warning(f"Raid detected in {guild.name} — auto-lockdown triggered")


def setup(bot: discord.Bot):
    bot.add_cog(ServerToolsCog(bot))
