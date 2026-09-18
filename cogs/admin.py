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


class AnnouncementModal(discord.ui.Modal):
    """Interactive modal for composing server announcements."""
    def __init__(
        self,
        target_channel: discord.TextChannel | None = None,
        target_role: discord.Role | None = None,
        image_file: discord.Attachment | None = None,
    ):
        super().__init__(title="Post Server Announcement")
        self.target_channel = target_channel
        self.target_role = target_role
        self.image_file = image_file

        self.title_input = discord.ui.InputText(
            label="Announcement Title",
            placeholder="Enter announcement title...",
            style=discord.InputTextStyle.short,
            required=True,
            max_length=256,
        )
        self.add_item(self.title_input)

        self.message_input = discord.ui.InputText(
            label="Announcement Content",
            placeholder="Enter full announcement details & markdown...",
            style=discord.InputTextStyle.paragraph,
            required=True,
            max_length=4000,
        )
        self.add_item(self.message_input)

        self.image_url_input = discord.ui.InputText(
            label="Image / Banner URL (Optional)",
            placeholder="https://... (Optional image link if no attachment specified)",
            style=discord.InputTextStyle.short,
            required=False,
        )
        self.add_item(self.image_url_input)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        title = self.title_input.value.strip()
        message = self.message_input.value.strip()
        image_url = self.image_url_input.value.strip() if self.image_url_input.value else None

        # Resolve channel
        target = self.target_channel
        if not target and interaction.guild:
            target_ch_id = config.Channels.ANNOUNCEMENTS
            if target_ch_id:
                target = interaction.guild.get_channel(target_ch_id)
        if not target:
            target = interaction.channel

        if not target or not isinstance(target, discord.TextChannel):
            await interaction.followup.send("❌ Target announcement channel not found or inaccessible.", ephemeral=True)
            return

        embed = discord.Embed(
            title=f"📣  {title}",
            description=message,
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(
            text=f"Announced by {interaction.user.display_name} · The Richmen's",
            icon_url=interaction.user.display_avatar.url if interaction.user.display_avatar else discord.Embed.Empty,
        )

        file = None
        if self.image_file:
            try:
                file = await self.image_file.to_file()
                embed.set_image(url=f"attachment://{file.filename}")
            except Exception as e:
                log.warning(f"  ⚠️  Staff Action    : Could not convert image attachment — {e}")
        elif image_url:
            embed.set_image(url=image_url)

        content = get_announcement_ping_role(interaction.guild, self.target_role)

        try:
            kwargs = {
                "content": content,
                "embed": embed,
                "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=True),
            }
            if file:
                kwargs["file"] = file

            await target.send(**kwargs)
            await interaction.followup.send(f"✅ Announcement posted to {target.mention}.", ephemeral=True)
            log.info(f"  🛠️  Staff Action    : @{interaction.user.name} posted announcement to #{target.name}: '{title}'")
        except discord.Forbidden:
            log.error(f"  ❌  Command Failed  : /announce by @{interaction.user.name} — Bot lacks permission to post in #{target.name}")
            await interaction.followup.send("❌ Missing permissions to post in target channel.", ephemeral=True)
        except Exception as e:
            log.error(f"  ❌  Command Failed  : /announce by @{interaction.user.name} — {e}")
            await interaction.followup.send(f"❌ Failed to post announcement: {e}", ephemeral=True)


class AdminCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    # ── /announce ─────────────────────────────────────────────

    @discord.slash_command(
        name="announce",
        description="Post a formal announcement via interactive modal form. Soldier+ only.",
        default_member_permissions=discord.Permissions(mention_everyone=True),
    )
    @is_staff()
    async def announce(
        self,
        ctx: discord.ApplicationContext,
        image: discord.Option(discord.Attachment, "Image or banner attachment (optional)", required=False, default=None),
        role_to_ping: discord.Option(discord.Role, "Role to ping in announcement (optional)", required=False, default=None),
        channel: discord.Option(discord.TextChannel, "Target channel (default: #announcements)", required=False, default=None),
    ) -> None:
        modal = AnnouncementModal(target_channel=channel, target_role=role_to_ping, image_file=image)
        await ctx.send_modal(modal)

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