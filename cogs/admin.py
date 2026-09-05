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

import logging
import platform
from datetime import datetime, timezone

import discord
import config
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff, is_moderator, is_godfather
from utils.embeds import success, error, info, server_log
from utils.estate_posters import (
    post_constitution_embeds,
    post_grand_entrance_embeds,
    post_announcements_bulletin,
    post_estate_news_bulletin,
    post_estate_guide_embeds,
)
from database.db import get_session
from database.models import MemberXP, Warning
from sqlalchemy import select, func

log = logging.getLogger("architect.admin")

# ── Channels ──────────────────────────────────────────────────
CH_INCIDENT_LOGS = Channels.INCIDENT_LOGS

# ── Startup Time ──────────────────────────────────────────────
BOT_START_TIME = datetime.now(timezone.utc)


async def post_incident(guild: discord.Guild, embed: discord.Embed) -> None:
    channel = guild.get_channel(CH_INCIDENT_LOGS)
    if channel:
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass


class AdminCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    # ── /announce ─────────────────────────────────────────────

    @discord.slash_command(name="announce", description="Post a formal announcement. Soldier+ only.")
    @is_staff()
    async def announce(
        self,
        ctx: discord.ApplicationContext,
        title: discord.Option(str, "Announcement title", required=True),
        message: discord.Option(str, "Announcement body", required=True),
        ping_everyone: discord.Option(bool, "Ping Gentlemen and Strangers?", required=False, default=False),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target_ch_id = config.Channels.ANNOUNCEMENTS
        if not target_ch_id:
            await ctx.respond("❌ Announcements channel is not configured in config.", ephemeral=True)
            return

        target = ctx.guild.get_channel(target_ch_id)
        if not target:
            try:
                target = await ctx.guild.fetch_channel(target_ch_id)
            except Exception:
                pass

        if not target:
            await ctx.respond(f"❌ Announcements channel ({target_ch_id}) not found or inaccessible.", ephemeral=True)
            return

        embed = discord.Embed(
            title=f"📣  {title}",
            description=message,
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(
            text=f"Announced by {ctx.author.display_name} · The Richmen's",
            icon_url=ctx.author.display_avatar.url if ctx.author.display_avatar else discord.Embed.Empty,
        )

        content = None
        if ping_everyone:
            gentlemen_mention = f"<@&{config.Roles.GENTLEMEN}>" if config.Roles.GENTLEMEN else "@Gentlemen"
            stranger_mention = f"<@&{config.Roles.STRANGER}>" if config.Roles.STRANGER else "@Stranger"
            content = f"{gentlemen_mention} {stranger_mention}"

        try:
            await target.send(content=content, embed=embed)
            await ctx.respond(f"✅ Announcement posted to {target.mention}.", ephemeral=True)
            log.info(f"{ctx.author} posted announcement to #{target.name}: {title}")
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to post in that channel.", ephemeral=True)

    # ── /lock ─────────────────────────────────────────────────

    @discord.slash_command(name="lock", description="Lock a channel so members cannot send messages. Soldier+ only.")
    @is_staff()
    async def lock(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to lock (default: current)", required=False),
        reason: discord.Option(str, "Reason", required=False, default="No reason provided"),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = channel or ctx.channel
        everyone = ctx.guild.default_role

        try:
            await target.set_permissions(everyone, send_messages=False, reason=reason)
        except discord.Forbidden:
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
        log.info(f"{ctx.author} locked #{target.name} — {reason}")

    # ── /unlock ───────────────────────────────────────────────

    @discord.slash_command(name="unlock", description="Unlock a previously locked channel. Soldier+ only.")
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

    # ── /slowmode ─────────────────────────────────────────────

    @discord.slash_command(name="slowmode", description="Set slowmode on a channel. Soldier+ only.")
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
            await ctx.respond("❌ Missing permissions.", ephemeral=True)
            return

        if seconds == 0:
            await ctx.respond(f"✅ Slowmode disabled in {target.mention}.", ephemeral=True)
        else:
            await ctx.respond(f"✅ Slowmode set to **{seconds}s** in {target.mention}.", ephemeral=True)
        log.info(f"{ctx.author} set slowmode to {seconds}s in #{target.name}")

    # ── /setnick ──────────────────────────────────────────────

    @discord.slash_command(name="setnick", description="Change a member's nickname. Soldier+ only.")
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
            await ctx.respond("❌ Cannot change nickname for this member — they may outrank the bot.", ephemeral=True)
            return

        if nickname:
            await ctx.respond(f"✅ **{member.display_name}**'s nickname set to **{nickname}**.", ephemeral=True)
        else:
            await ctx.respond(f"✅ **{member.name}**'s nickname reset.", ephemeral=True)

    # ── /memberinfo ───────────────────────────────────────────

    @discord.slash_command(name="memberinfo", description="View detailed info about a member.")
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

    @discord.slash_command(name="roleinfo", description="View info about a role.")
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

    # ── /sync ─────────────────────────────────────────────────

    @discord.slash_command(name="sync", description="Force sync slash commands. Godfather only.")
    @is_godfather()
    async def sync(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        try:
            await self.bot.sync_commands()
            await ctx.respond("✅ Slash commands synced successfully.", ephemeral=True)
            log.info(f"{ctx.author} forced a command sync.")
        except Exception as e:
            await ctx.respond(f"❌ Sync failed: {e}", ephemeral=True)

    # ── /shutdown ─────────────────────────────────────────────

    @discord.slash_command(name="shutdown", description="Cleanly shut down the bot. Godfather only.")
    @is_godfather()
    async def shutdown(self, ctx: discord.ApplicationContext) -> None:
        await ctx.respond("⚙️ The Architect is going offline. Goodbye.", ephemeral=True)
        log.info(f"Shutdown initiated by {ctx.author}.")
        await self.bot.close()

    # ── /reboot ───────────────────────────────────────────────

    @discord.slash_command(name="reboot", description="Reboot server by clearing all message contents. Godfather only.")
    @is_godfather()
    async def reboot(self, ctx: discord.ApplicationContext) -> None:
        """
        Securely reboot the server by purging all channel messages.
        Includes full dual-button confirm dialog.
        """
        class ConfirmRebootView(discord.ui.View):
            def __init__(self, cog):
                super().__init__(timeout=60)
                self.cog = cog
                
            @discord.ui.button(label="Yes, Reboot Server", style=discord.ButtonStyle.danger, emoji="⚠️")
            async def confirm(self, button: discord.ui.Button, interaction: discord.Interaction):
                if interaction.user.id != ctx.author.id:
                    await interaction.response.send_message("❌ This confirmation is not for you.", ephemeral=True)
                    return
                    
                await interaction.response.defer(ephemeral=True)
                await interaction.followup.send("⏳ **Reboot initiated.** Clearing all text channels... Please wait.", ephemeral=True)
                
                # Import the helper from the separate file
                from utils.reboot_cleaner import perform_server_reboot
                results = await perform_server_reboot(interaction.guild)
                
                summary = []
                for ch_name, count in results.items():
                    if count >= 0:
                        summary.append(f"• **#{ch_name}**: Cleared {count} messages")
                    elif count == -1:
                        summary.append(f"• **#{ch_name}**: ❌ Permission Denied")
                    else:
                        summary.append(f"• **#{ch_name}**: ⚠️ Error occurred")
                        
                summary_text = "\n".join(summary[:30]) + ("\n...and more channels" if len(summary) > 30 else "")
                
                # Log incident
                log_embed = server_log(
                    "Server Reboot Cleared",
                    f"**By:** {ctx.author.mention}\n**Channels Cleared:** {len(results)}\n\n{summary_text}",
                    0xE74C3C,
                )
                await post_incident(ctx.guild, log_embed)
                
                await interaction.followup.send("✅ **Server Reboot Complete!** All chat logs and messages cleared successfully.", ephemeral=True)
                self.stop()
                
            @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
            async def cancel(self, button: discord.ui.Button, interaction: discord.Interaction):
                if interaction.user.id != ctx.author.id:
                    await interaction.response.send_message("❌ This confirmation is not for you.", ephemeral=True)
                    return
                await interaction.response.send_message("❌ **Reboot cancelled.** No messages were deleted.", ephemeral=True)
                self.stop()
                
        embed = discord.Embed(
            title="⚠️  CRITICAL WARNING: SERVER REBOOT",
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
        await ctx.respond(embed=embed, view=ConfirmRebootView(self), ephemeral=True)

    # ── /serverrules ──────────────────────────────────────────

    @discord.slash_command(name="serverrules", description="Post the formatted server rules embed. Staff only.")
    @is_staff()
    async def serverrules(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        target = channel or ctx.channel
        await post_constitution_embeds(target)
        await ctx.respond(f"✅ Rules posted to {target.mention}.", ephemeral=True)

    # ── /setup-boost-perks ────────────────────────────────────

    @discord.slash_command(
        name="setup-boost-perks",
        description="Post the luxury Server Booster Perks panel to #vault-perks. Staff only.",
    )
    @is_staff()
    async def setup_boost_perks(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to post in (defaults to #vault-perks)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        
        target = channel
        
        # If no channel is specified, dynamically search text channels for name "vault-perks"
        if not target:
            for ch in ctx.guild.text_channels:
                clean_ch_name = "".join(c for c in ch.name if c.isalnum() or c in ("-", "_")).lower()
                if "vault-perks" in clean_ch_name or "vaultperks" in clean_ch_name:
                    target = ch
                    break
            
        # Ultimately fallback to current channel if not found
        if not target:
            target = ctx.channel

        # Resolve Vault Chat, Inner Sanctum, and Server Boosts channels dynamically
        vault_chat = None
        for ch in ctx.guild.text_channels:
            clean_ch_name = "".join(c for c in ch.name if c.isalnum() or c in ("-", "_")).lower()
            if "vault-chat" in clean_ch_name or "vaultchat" in clean_ch_name:
                vault_chat = ch
                break
                
        vault_voice = None
        for ch in ctx.guild.voice_channels:
            clean_ch_name = ch.name.lower()
            if "inner sanctum" in clean_ch_name or "innersanctum" in clean_ch_name or "inner-sanctum" in clean_ch_name:
                vault_voice = ch
                break
                
        server_boosts = None
        for ch in ctx.guild.text_channels:
            clean_ch_name = "".join(c for c in ch.name if c.isalnum() or c in ("-", "_")).lower()
            if "server-boost" in clean_ch_name or "serverboost" in clean_ch_name:
                server_boosts = ch
                break
                
        vault_chat_mention = vault_chat.mention if vault_chat else "`#💎・vault-chat`"
        vault_voice_mention = vault_voice.mention if vault_voice else "`💎 The Inner Sanctum`"
        server_boosts_mention = server_boosts.mention if server_boosts else "`#🚀・server-boosts`"

        import config

        # Section 1: Top Nitro/Booster GIF Banner
        if config.BOOST_PERKS_GIF:
            top_embed = discord.Embed(colour=0xC9A84C)
            top_embed.set_image(url=config.BOOST_PERKS_GIF)
            try:
                await target.send(embed=top_embed)
            except discord.Forbidden:
                await ctx.respond("❌ Missing permissions to send messages in the target channel.", ephemeral=True)
                return

        # Section 2: Header Embed
        header_embed = discord.Embed(
            title="💎  𝐓𝐇𝐄 𝐕𝐀𝐔𝐋𝐓 𝐈𝐍𝐕𝐄𝐒𝐓𝐎𝐑𝐒  💎",
            description=(
                "*Welcome to The Vault of The Richmen's Estate. When you boost the server, you become a valued server investor, unlocking prestigious status, bespoke profile enhancements, and exclusive access.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "⚜️  **WHAT IS A SERVER INVESTOR?**\n"
                "By boosting the server, you direct Discord's premium resources to support the growth, features, and visual standing of our community. In appreciation, you are granted elite standing across all halls."
            ),
            colour=0xC9A84C,
        )
        header_embed.set_footer(text="The Richmen's · Est. 2024")
        await target.send(embed=header_embed)

        # Section 3: Detailed Perks Embed
        perks_embed = discord.Embed(
            title="👑  𝐄𝐋𝐈𝐓𝐄 𝐒𝐄𝐑𝐕𝐄𝐑 𝐁𝐎𝐎𝐒𝐓 𝐏𝐄𝐑𝐊𝐒",
            description=(
                "*Every boost directly unlocks the following premium privileges inside the Estate:*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n\n"
                "🏆  **Ⅰ. THE BOOSTER EMBLEM (ROLE & HOIST)**\n"
                "Unlock the exclusive **Patron** role, hoisting your profile above the general citizenry in the member directory, clad in our royal gold branding role.\n\n"
                f"🔑  **Ⅱ. PRIVATE PASSAGE TO THE VAULT CHAT**\n"
                f"Gain exclusive access to the Vault Chat ({vault_chat_mention}), an elite private text suite reserved strictly for our boosters, VIPs, and the Board of Directors.\n\n"
                f"🔊  **Ⅲ. THE INNER SANCTUM VOICE SUITE**\n"
                f"Unlock exclusive entry to the {vault_voice_mention} voice channel, equipped with crystal-clear 384 Kbps high-fidelity audio, ultra HD screen-sharing (up to 1080p 60FPS), and private room bypass.\n\n"
                "🎭  **Ⅳ. EXCLUSIVE PROFILE PERSONALIZATION**\n"
                "• **Custom Nickname:** Change your nickname at will to show off your style.\n"
                "• **External Stickers & Emojis:** Express yourself using custom emojis and animated stickers from any Discord server.\n\n"
                "🖼️  **Ⅴ. BESPOKE EMBEDDED MEDIA RIGHTS**\n"
                "Unlock direct permissions to attach files, embed rich links, and share high-resolution media in channels normally restricted to text-only communication.\n\n"
                "🎟️  **Ⅵ. VAULT RAFFLES & CURATED GIVEAWAYS**\n"
                "Automatic entry into exclusive VIP-only giveaways, including Discord Nitro, high-tier gift cards, and prestigious custom server badges.\n\n"
                "📈  **Ⅶ. 2x EXPONENTIAL ASCENSION (XP MULTIPLIER)**\n"
                "Earn double experience points (**2x XP multiplier**) for all active chats in our primary halls, speeding up your level progression to unlock high-tier rank badges!\n\n"
                f"🚀  **Ⅷ. GRAND HALL OF CELEBRATION & THANKS**\n"
                f"Receive formal public recognition, praise, and custom gold-embed congratulatory announcements inside {server_boosts_mention} as soon as you boost, celebrating your investment!"
            ),
            colour=0xC9A84C,
        )
        perks_embed.set_footer(text="The Richmen's · Est. 2024")
        await target.send(embed=perks_embed)

        # Section 4: Footer CTA Callout Embed
        footer_embed = discord.Embed(
            title="💖  𝐒𝐔𝐏𝐏𝐎𝐑𝐓 𝐓𝐇𝐄 𝐄𝐒𝐓𝐀𝐓𝐄",
            description=(
                "*Ready to ascend to elite citizenship?*\n\n"
                "Simply click **'Server Boost'** on your Discord server menu dropdown to activate your benefits instantly.\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "📜 *Thank you for supporting The Richmen's Estate. Your contributions keep our community premier.*"
            ),
            colour=0xC9A84C,
        )
        footer_embed.set_footer(text="The Richmen's · Est. 2024")
        
        # Bottom decorative GIF
        if config.RULES_BOTTOM_GIF:
            footer_embed.set_image(url=config.RULES_BOTTOM_GIF)

        await target.send(embed=footer_embed)

        await ctx.respond(f"✅ Booster Perks panel successfully posted to {target.mention}.", ephemeral=True)
        log.info(f"Booster Perks panel set up by {ctx.author} in #{target.name}")

    # ── /setup-info (Estate Guide) ────────────────────────────

    @discord.slash_command(
        name="setup-info",
        description="Post the formatted server information directory card to #estate-guide. Staff only."
    )
    @is_staff()
    async def setup_info(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        target = channel or ctx.channel
        try:
            await post_estate_guide_embeds(target, ctx.guild)
            await ctx.respond(f"✅ Information panel successfully posted to {target.mention}.", ephemeral=True)
            log.info(f"Information panel set up by {ctx.author} in #{target.name}")
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to send messages in the target channel.", ephemeral=True)

    # ── /setup-entrance ───────────────────────────────────────

    @discord.slash_command(
        name="setup-entrance",
        description="Post the luxury Grand Entrance welcome card to #grand-entrance. Staff only."
    )
    @is_staff()
    async def setup_entrance(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        target = channel or ctx.channel
        try:
            await post_grand_entrance_embeds(target, ctx.guild)
            await ctx.respond(f"✅ Grand Entrance welcome card posted to {target.mention}.", ephemeral=True)
            log.info(f"Grand Entrance set up by {ctx.author} in #{target.name}")
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to send messages in the target channel.", ephemeral=True)

    # ── /setup-announcements ──────────────────────────────────

    @discord.slash_command(
        name="setup-announcements",
        description="Post the Estate Announcement bulletin card to #announcement. Staff only."
    )
    @is_staff()
    async def setup_announcements(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        target = channel or ctx.channel
        try:
            await post_announcements_bulletin(target, ctx.guild)
            await ctx.respond(f"✅ Announcement bulletin card posted to {target.mention}.", ephemeral=True)
            log.info(f"Announcement bulletin set up by {ctx.author} in #{target.name}")
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to send messages in the target channel.", ephemeral=True)

    # ── /setup-news ───────────────────────────────────────────

    @discord.slash_command(
        name="setup-news",
        description="Post the Estate Gazette & News Chronicle card to #estate-news. Staff only."
    )
    @is_staff()
    async def setup_news(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        target = channel or ctx.channel
        try:
            await post_estate_news_bulletin(target, ctx.guild)
            await ctx.respond(f"✅ Estate News bulletin card posted to {target.mention}.", ephemeral=True)
            log.info(f"Estate News set up by {ctx.author} in #{target.name}")
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to send messages in the target channel.", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(AdminCog(bot))