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
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff, is_moderator, is_godfather
from utils.embeds import success, error, info, server_log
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
        
        import config

        # Section 1: Top GIF Banner
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=config.RULES_TOP_GIF)
        await target.send(embed=top_embed)

        # Section 2: Constitution Rules list
        embed = discord.Embed(
            title="⚜️  THE CONSTITUTION  ⚜️",
            description=(
                "*Welcome to The Richmen's Estate. Our community operates under a strict code of conduct to preserve class, respect, and luxury. By entering the estate, you pledge to uphold these laws.*\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━"
            ),
            colour=0xC9A84C,
        )
        rules = [
            ("💎  Ⅰ.  RESPECT ALL MEMBERS", "Treat every gentleman and lady with dignity. Harassment, discrimination, toxic behavior, and targeted abuse of any kind will not be tolerated."),
            ("🔇  Ⅱ.  NO SPAM & FLOODING", "Maintain refined conversation. Do not flood chat with repetitive messages, excessive emojis, images, or mass mentions."),
            ("🔞  Ⅲ.  NO NSFW / EXPLICIT CONTENT", "The Estate maintains a clean, sophisticated environment. Sharing explicit, graphic, or adult content of any form is strictly forbidden."),
            ("📢  Ⅳ.  NO SELF-PROMOTION", "No advertising of other servers, social media, products, or channels without formal approval from the Board of Directors."),
            ("🏷️  Ⅴ.  USE CHANNELS CORRECTLY", "Keep the Estate organized. Ensure your messages, media, and discussions are posted in their designated channels."),
            ("🎭  Ⅵ.  NO IMPERSONATION", "Do not assume the identity of staff members, other residents, or public figures. Authenticity is required here."),
            ("🌐  Ⅶ.  ENGLISH ONLY (MAIN CHANNELS)", "Keep discussions in English within our primary halls to ensure all residents can participate and interact seamlessly."),
            ("📜  Ⅷ.  FOLLOW DISCORD ToS", "All residents must adhere strictly to the Discord Terms of Service and Community Guidelines at all times."),
            ("⚖️  Ⅸ.  RESPECT STAFF DECISIONS", "Staff decisions are final and absolute. Any appeals or disagreements must be raised respectfully through our official ticketing system."),
            ("🛡️  Ⅹ.  NO ILLEGAL CONTENT", "Sharing or discussing pirated material, illegal activities, or malware violates the Estate code and will lead to an instant ban."),
        ]
        for name, value in rules:
            embed.add_field(name=name, value=value, inline=False)
        embed.add_field(
            name="━━━━━━━━━━━━━━━━━━━━━━",
            value="📜 *Ignorance of the laws is no excuse. Your presence in the server constitutes full agreement to these terms.*",
            inline=False,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await target.send(embed=embed)

        # Section 2.5: Middle Divider GIF Banner
        if config.RULES_MIDDLE_GIF:
            middle_embed = discord.Embed(colour=0xC9A84C)
            middle_embed.set_image(url=config.RULES_MIDDLE_GIF)
            await target.send(embed=middle_embed)

        # Section 2.6: About Roles embed
        about_roles_embed = discord.Embed(
            title="⚜️  THE ESTATE HIERARCHY & ROLES  ⚜️",
            description=(
                "*The Richmen's Estate operates under a highly organized structure of credentials, titles, and roles. Your rank represents your standing and activity in our community.*\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**"
            ),
            colour=0xC9A84C,
        )
        about_roles_embed.add_field(
            name="👑  THE STAFF BOARD",
            value=(
                "• **The Godfather & Underboss:** Server Owner and Board of Directors.\n"
                "• **Consigliere & Lawyer:** Server Administrators.\n"
                "• **Enforcer & Soldier:** The moderation force keeping order in the Estate."
            ),
            inline=False,
        )
        about_roles_embed.add_field(
            name="🏆  THE PROGRESSION LEVELS",
            value=(
                "Gain XP by actively chatting in our primary halls to climb from a newcomer to a legendary resident:\n"
                "• **Castaway (Lvl 0) ➔ Deckhand (Lvl 1) ➔ Cabin Boy (Lvl 5)**\n"
                "• **Rookie (Lvl 10) ➔ Supernova (Lvl 15) ➔ Vice Admiral (Lvl 20)**\n"
                "• **Fleet Admiral (Lvl 25) ➔ Warlord (Lvl 30) ➔ Yonko (Lvl 35)**\n"
                "• **The King of The Richmen's (Lvl 40)** — *The absolute pinnacle of activity.*"
            ),
            inline=False,
        )
        about_roles_embed.add_field(
            name="💎  SELF-ASSIGNABLE PROFILE BADGES",
            value=(
                "Customize your resident credentials directly in `#claim-your-status` to unlock custom lounges and customize your mentions:\n"
                "• **Gaming Titles & Ranks:** Claim GTA, Valorant, or Minecraft roles and pick your exact button rank!\n"
                "• **Platforms & Regions:** Tag your active devices and your geographical residency group.\n"
                "• **Age & Gender Identity:** Personalize your maturity brackets and identity tags."
            ),
            inline=False,
        )
        about_roles_embed.add_field(
            name="━━━━━━━━━━━━━━━━━━━━━━",
            value="📜 *Make sure to claim your profile badges to personalize your credentials in our lounges!*",
            inline=False,
        )
        about_roles_embed.set_footer(text="The Richmen's · Est. 2024")
        await target.send(embed=about_roles_embed)

        # Section 3: Bottom GIF Banner
        bottom_embed = discord.Embed(colour=0xC9A84C)
        bottom_embed.set_image(url=config.RULES_BOTTOM_GIF)
        await target.send(embed=bottom_embed)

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

    # ── /setup-info ───────────────────────────────────────────

    @discord.slash_command(
        name="setup-info",
        description="Post the formatted server information directory card. Staff only."
    )
    @is_staff()
    async def setup_info(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        target = channel or ctx.channel
        guild = ctx.guild
        
        import config

        # Resolve direct HTTP channel links dynamically to avoid #deleted-channel or #no-access placeholders
        guild_id = guild.id
        
        defaults = {
            "verify": config.Channels.VERIFY,
            "roles": config.Channels.CLAIM_STATUS,
            "butler": config.Channels.BUTLER_COMMANDS,
            "support": config.Channels.SUPPORT,
            "rules": config.Channels.CONSTITUTION,
            "welcome": config.Channels.GRAND_ENTRANCE,
            "lounge": config.Channels.LOUNGE,
            "rich-memes": config.Channels.RICH_MEMES,
            "gallery": config.Channels.GALLERY,
            "off-the-record": config.Channels.OFF_THE_RECORD,
            "manket": config.YouTube.DISCORD_MANKET,
            "knownasdk": config.YouTube.DISCORD_KNOWNASDK,
            "theonlybaddy": config.YouTube.DISCORD_THEONLYBADDY,
            "on-air-chat": config.Channels.ON_AIR_CHAT,
            "production-chat": config.Channels.PRODUCTION_CHAT,
            "giveaway-info": config.Channels.GIVEAWAY_INFO,
            "active-giveaways": config.Channels.ACTIVE_GIVEAWAYS,
            "past-winners": config.Channels.PAST_WINNERS,
            "casino": config.Channels.CASINO,
            "owo": config.Channels.OWO,
            "ship": config.Channels.SHIP,
            "dank-memer": config.Channels.DANK_MEMER,
            "pokemon": config.Channels.POKEMON,
            "truth-or-dare": config.Channels.TRUTH_OR_DARE,
            "event-calendar": config.Channels.EVENT_CALENDAR,
            "tournaments": config.Channels.TOURNAMENTS,
            "game-nights": config.Channels.GAME_NIGHTS,
            "live-events": config.Channels.LIVE_EVENTS,
            "setup-wars": config.Channels.SETUP_WARS,
            "competition-results": config.Channels.COMPETITION_RESULTS,
            "polls-and-votes": config.Channels.POLLS_AND_VOTES,
            "faq": config.Channels.FAQ,
            "suggestions": config.Channels.SUGGESTIONS,
            "report-a-member": config.Channels.REPORT_A_MEMBER,
            "gaming-setups": config.Channels.GAMING_SETUPS,
            "office-setups": config.Channels.OFFICE_SETUPS,
            "creative-setups": config.Channels.CREATIVE_SETUPS,
            "potato-setups": config.Channels.POTATO_SETUPS,
            "battlestations": config.Channels.BATTLESTATION_SETUPS,
            "setup-chat": config.Channels.SETUP_CHAT,
            "setup-advice": config.Channels.SETUP_ADVICE,
            "setup-shopping": config.Channels.SETUP_SHOPPING,
            "free-loot": config.Channels.FREE_LOOT_PUBLIC,
            "deal-alerts": config.Channels.DEAL_ALERTS_PUBLIC,
            "new-releases": config.Channels.NEW_RELEASES_PUBLIC,
            "gaming-headlines": config.Channels.GAMING_HEADLINES_PUBLIC,
            "vault-chat": config.Channels.VAULT_CHAT,
            "vault-perks": config.Channels.VAULT_PERKS,
            "server-boosts": config.Channels.SERVER_BOOSTS,
            "rank-board": config.Channels.RANK_BOARD,
            "birthdays": config.Channels.BIRTHDAY,
            "spotlight-info": config.Channels.SPOTLIGHT,
            "estate-news": config.Channels.ESTATE_NEWS
        }

        # Resolve guide channel ID
        guide_ch = None
        for ch in guild.text_channels:
            clean_ch_name = "".join(c for c in ch.name if c.isalnum() or c in ("-", "_")).lower()
            if "estate-guide" in clean_ch_name or "estateguide" in clean_ch_name:
                guide_ch = ch
                break
        guide_id = guide_ch.id if guide_ch else defaults["welcome"]
        defaults["guide"] = guide_id

        def get_link(key):
            default_id = defaults.get(key)
            if not default_id:
                return f"`#{key}`"
            ch = guild.get_channel(default_id)
            if ch:
                return f"[#{ch.name}](https://discord.com/channels/{guild_id}/{ch.id})"
            # Fallback text-based search
            for channel in guild.text_channels:
                clean_name = channel.name.lower().replace("-", "").replace("_", "")
                clean_key = key.lower().replace("-", "").replace("_", "")
                if clean_key in clean_name:
                    return f"[#{channel.name}](https://discord.com/channels/{guild_id}/{channel.id})"
            return f"[#{key}](https://discord.com/channels/{guild_id}/{default_id})"

        # Compile links
        verify_link = get_link("verify")
        welcome_link = get_link("welcome")
        rules_link = get_link("rules")
        guide_link = get_link("guide")
        roles_link = get_link("roles")
        butler_link = get_link("butler")
        support_link = get_link("support")
        
        # Create embeds list
        embeds = []

        # 1. Header Card
        header_embed = discord.Embed(
            title="🏰  WELCOME TO THE RICHMEN'S ESTATE",
            description=(
                "*Welcome to The Richmen's, the premier luxury-grade estate custom-built for "
                "high-tier gamers, streamers, hardware builders, and elite content creators. Our community is "
                "tailored to highlight visual excellence, clean server architecture, and high-status networking.*\n\n"
                "⚜️  **THE ESTATE CODES**\n"
                "This estate operates on a foundation of luxury, organization, and mutual respect. "
                "We do not support clutter, unorganized chatter, or generic gaming environments. Every channel, "
                "role, and system here is engineered to provide a premier experience.\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "*Read through the sections below to understand the layout, standings, and rank mechanics of the Estate.*"
            ),
            colour=0xC9A84C,
        )
        if config.RULES_TOP_GIF:
            header_embed.set_image(url=config.RULES_TOP_GIF)
        embeds.append(header_embed)

        # 2. Channel Directory Card
        dir_embed = discord.Embed(
            title="🗺️  ESTATE DIRECTORY & PUBLIC GATEWAYS",
            description=(
                "*The public gateways are the primary entry corridors of the server. Every newcomer accesses these to transition into full citizenship:*\n\n"
                f"• {welcome_link}\n"
                "➔ **Grand Entrance.** Public log celebrating new arrivals and active announcements of online statuses.\n\n"
                f"• {rules_link}\n"
                "➔ **The Constitution.** The absolute legal code, rules of respect, and hygiene policies of the server.\n\n"
                f"• {guide_link}\n"
                "➔ **Estate Guide.** The central navigation directory and handbook you are reading right now.\n\n"
                f"• {verify_link}\n"
                "➔ **Verification Gate.** Unlocks entry into the main estate corridors by verifying you are not a bot."
            ),
            colour=0xC9A84C,
        )
        embeds.append(dir_embed)

        # 3. Citizen Standing & Roles Card
        roles_embed = discord.Embed(
            title="👥  CITIZEN STANDINGS & ROLE HIERARCHY",
            description=(
                "*Your role determines your standing and privileges within the Estate halls:*\n\n"
                "👤  **Stranger (Unverified)**\n"
                "*The default temporary role assigned to all newcomers crossing the gateway.*\n"
                "• Access is restricted solely to the public gateways.\n"
                "• Cannot send messages or view general text and voice halls.\n\n"
                "🤝  **Gentlemen (Verified)**\n"
                "*The standard verified citizen role.*\n"
                f"• Granted automatically upon successful verification in {verify_link}.\n"
                "• Full reading/writing rights in the general lounges, setups, and interactive bot channels.\n"
                "• Access to level-based roles and general voice lobbies.\n\n"
                "🚀  **Patron (Server Booster)**\n"
                "*Granted automatically to server investors who boost the Estate.*\n"
                "• Unlocks the elite **Patron** role, hoisted above general citizenry.\n"
                f"• Access to the private {get_link('vault-chat')} and Inner Sanctum Voice (384 Kbps high-fidelity).\n"
                "• Special permissions: Custom nicknames, external stickers/emojis, and rich media/link embedding.\n"
                "• Earn experience points at double the rate (**2x XP multiplier**)."
            ),
            colour=0xC9A84C,
        )
        embeds.append(roles_embed)

        # 4. Staff Governance Card (Detailed mod roles)
        staff_embed = discord.Embed(
            title="🛡️  STAFF GOVERNANCE & MODERATION ROLES",
            description=(
                "*The Administration is charged with maintaining decorum, server security, and compliance with the bylaws:*\n\n"
                "👑  **The Leadership Board**\n"
                "• **The Godfather** ➔ Server owner and executive commander. Oversees all community systems and administrative branches.\n"
                "• **The Underboss** ➔ Executive administrator. Manages daily moderation workflows, bot configurations, and staff operations.\n"
                "• **The Consigliere** ➔ Senior counselor. Responsible for legal advisory, staff coordination, and dispute arbitrations.\n\n"
                "💼  **The Administration Corp**\n"
                "• **The Lawyer** ➔ Senior moderator auditor. Handles severe user appeals, audits incident reports, and directs enforcement compliance.\n"
                "• **The Enforcer** ➔ Lead operations moderator. Conducts active security bans, kicks, server lockdowns, and ticket oversight.\n"
                "• **The Soldier** ➔ Frontline chat moderator. Maintains chat hygiene, moderates general lounges, and assists with citizen inquiries.\n"
                "• **The Associate** ➔ Apprentice moderator. Trial staff training under Soldiers, monitoring entry gateways and chat reports.\n"
                "• **The Prospect** ➔ Staff candidate. Active citizens recognized for maturity and community assistance, being evaluated for promotion."
            ),
            colour=0xC9A84C,
        )
        embeds.append(staff_embed)

        # 5. Profile Customization Tags Card
        tags_embed = discord.Embed(
            title="👾  CLAIMABLE PROFILE STATUS & TAGS",
            description=(
                f"*Personalize your citizen credentials and unlock specialized interest halls by selecting badges in {roles_link}:*\n\n"
                "🎮  **Game Badges**\n"
                "• Options: `Gamer`, `GTA`, `Valorant`, `Minecraft`\n"
                "• Unlocks the dedicated Game Floors and real-time alert feeds for your chosen titles.\n\n"
                "💻  **Platform Tags**\n"
                "• Options: `PC`, `PlayStation`, `Xbox`, `Nintendo`, `Mac`, `Linux`, `Mobile`, `Handheld`\n"
                "• Showcases your hardware layout on your profile.\n\n"
                "🎬  **Creator & Builder Badges**\n"
                "• `Broadcaster` ➔ For active streamers and content creators.\n"
                "• `Setup Baron` ➔ For PC builders and desk layout design enthusiasts.\n\n"
                "🌍  **Personal Identifiers**\n"
                "• **Geography:** `Eastern`, `Western`, `European`, `Southern`, `African`, `Middle Eastern`, `Pacific` regions.\n"
                "• **Maturity:** `18+` (Adult) or `18-` (Minor) brackets.\n"
                "• **Gender:** Gender identity tags."
            ),
            colour=0xC9A84C,
        )
        embeds.append(tags_embed)

        # 6. Citizenship Rank & Progression Card
        rank_embed = discord.Embed(
            title="⚔️  CITIZENSHIP RANK SYSTEM",
            description=(
                "*Active participation in the Estate's general text and voice halls yields experience points (XP), allowing you to ascend the ranks:*\n\n"
                "📈  **THE HIERARCHY OF ASCENSION**\n"
                "• **Castaway** (Lvl 0) ➔ **Deckhand** (Lvl 1) ➔ **Cabin Boy** (Lvl 5)\n"
                "• **Rookie** (Lvl 10) ➔ **Supernova** (Lvl 15) ➔ **Vice Admiral** (Lvl 20)\n"
                "• **Fleet Admiral** (Lvl 25) ➔ **Warlord** (Lvl 30) ➔ **Yonko** (Lvl 35)\n"
                "• 👑 **The King of The Richmen's** (Lvl 40)\n\n"
                "🎙️  **Voice Chat Rewards**\n"
                "Participating in voice channels grants passive XP periodically. Keep your microphone active to speed up your progression!\n\n"
                "📉  **Inactivity Decay Bylaw**\n"
                "Citizenship demands presence. Citizens who remain completely silent or inactive for more than **30 days** will receive a **2% weekly XP decay** on their total experience."
            ),
            colour=0xC9A84C,
        )
        embeds.append(rank_embed)

        # 7. Citizen Social Lobbies Card
        lobbies_embed = discord.Embed(
            title="🥂  CITIZEN SOCIAL LOBBIES & CHAT ROOMS",
            description=(
                "*The primary community areas where verified Gentlemen gather to talk, laugh, and share media:*\n\n"
                f"• {get_link('lounge')}\n"
                "➔ **The Main Lounge.** The general chat hall for socializing and discussing server affairs.\n\n"
                f"• {get_link('rich-memes')}\n"
                "➔ **Rich Memes.** Dedicate space for posting and sharing internet memes, comedy, and jokes.\n\n"
                f"• {get_link('gallery')}\n"
                "➔ **The Gallery.** Embed your custom photos, graphic art, and visual showcases.\n\n"
                f"• {get_link('off-the-record')}\n"
                "➔ **Off The Record.** A casual, off-topic space for random chatter outside general topics.\n\n"
                f"• {butler_link}\n"
                "➔ **Butler Commands.** Run commands for the interactive bots, mini-games, and statistics check.\n\n"
                f"• {get_link('rank-board')}\n"
                "➔ **Rank Leaderboard.** Compete in the server leaderboard to verify active chat listings.\n\n"
                f"• {get_link('birthdays')}\n"
                "➔ **Birthdays Lobby.** Active log displaying citizen anniversary dates and custom birthday wishes."
            ),
            colour=0xC9A84C,
        )
        embeds.append(lobbies_embed)

        # 8. Creator Hub & Spotlight Card
        creator_embed = discord.Embed(
            title="🔴  CREATOR HUB & SPOTLIGHT CHANNELS",
            description=(
                "*For broadcasting setups, creators, and community stars:*\n\n"
                f"• {get_link('spotlight-info')}\n"
                "➔ **Spotlight Info.** Explains how to enroll in the server live spotlight directory.\n\n"
                f"• {get_link('manket')} / {get_link('knownasdk')} / {get_link('theonlybaddy')}\n"
                "➔ **Live Alerts.** Automatic real-time notification cards posted directly when Manket, KnownasDK, or TheOnlyBaddy go live.\n\n"
                f"• {get_link('on-air-chat')}\n"
                "➔ **On-Air Chat.** Dedicated public discussion room to communicate with creators during active broadcasts.\n\n"
                f"• {get_link('production-chat')}\n"
                "➔ **Production Chat.** Connect with other creators to discuss video editing, streaming setups, and software configuration."
            ),
            colour=0xC9A84C,
        )
        embeds.append(creator_embed)

        # 9. Giveaways & Bot Gaming Card
        games_embed = discord.Embed(
            title="🎰  GIVEAWAYS & INTERACTIVE BOT ZONES",
            description=(
                "*Participate in our server rewards or play interactive text minigames:*\n\n"
                f"• {get_link('giveaway-info')} / {get_link('active-giveaways')} / {get_link('past-winners')}\n"
                "➔ **Giveaways Section.** Find requirements, participate in active Nitro/hardware draws, and review the history of winners.\n\n"
                f"• {get_link('casino')}\n"
                "➔ **Casino Gaming.** Bet points, play slot machines, and check your virtual bank standings.\n\n"
                f"• {get_link('owo')}\n"
                "➔ **OwO Bot Lobby.** Casual text games, pet collections, and leaderboard statistics.\n\n"
                f"• {get_link('ship')}\n"
                "➔ **Matchmaking Ship.** Run fun affinity reports and matches between server residents.\n\n"
                f"• {get_link('dank-memer')}\n"
                "➔ **Dank Memer.** Play visual currency minigames, perform heists, and buy virtual items.\n\n"
                f"• {get_link('pokemon')}\n"
                "➔ **Pokémon Catching.** Catch wild monsters, level up your team, and battle other trainers.\n\n"
                f"• {get_link('truth-or-dare')}\n"
                "➔ **Truth or Dare.** Interactive party questions to play dynamically with other residents."
            ),
            colour=0xC9A84C,
        )
        embeds.append(games_embed)

        # 10. Premier Hardware & Setup Showcases Card
        setup_embed = discord.Embed(
            title="🖥️  PREMIER HARDWARE & SETUP SHOWCASES",
            description=(
                "*For setup enthusiasts, builders, and PC hardware collectors, we host dedicated spaces to share and review workspaces:*\n\n"
                "📸  **Showcase Channels**\n"
                f"• {get_link('gaming-setups')} ➔ For neon-lit, battle-ready gaming setups.\n"
                f"• {get_link('office-setups')} ➔ For clean, minimalist, and productivity workspaces.\n"
                f"• {get_link('creative-setups')} ➔ For creator studios, streaming rigs, and audio suites.\n"
                f"• {get_link('battlestations')} ➔ For absolute god-tier custom desk builds.\n"
                f"• {get_link('potato-setups')} ➔ For budget builds, legacy rigs, and meme setups.\n\n"
                "💬  **Discussion & Sourcing**\n"
                f"• {get_link('setup-chat')} ➔ Chat about desk aesthetics, hardware components, and monitor arms.\n"
                f"• {get_link('setup-advice')} ➔ Get troubleshooting help, cable management advice, and component reviews.\n"
                f"• {get_link('setup-shopping')} ➔ Real-time deals, hardware recommendations, and product reviews."
            ),
            colour=0xC9A84C,
        )
        embeds.append(setup_embed)

        # 11. Dedicated Game Floors & Alerts Card
        game_embed = discord.Embed(
            title="🎮  DEDICATED GAME FLOORS & ALERTS",
            description=(
                "*We track game releases, deals, and announcements across the industry in real-time, delivering them directly to our citizens:*\n\n"
                "🎮  **Specialized Game Floors**\n"
                f"• {get_link('game-floor-general')} / {get_link('find-a-squad')} ➔ General gaming floors for looking-for-group (LFG) and team matchmaking lobbies.\n"
                f"• **GTA Floor:** {get_link('gta-news')}, {get_link('gta-weekly-update')}, and {get_link('gta-chat')}.\n"
                f"• **Valorant Floor:** {get_link('valorant-news')} and {get_link('valorant-chat')}.\n"
                f"• **Minecraft Floor:** {get_link('minecraft-news')} and {get_link('minecraft-chat')}.\n\n"
                "📢  **Public Feeds & Announcements**\n"
                f"• {get_link('free-loot')} ➔ Real-time alerts for active steam/epic store freebies, in-game rewards, and loot drops.\n"
                f"• {get_link('deal-alerts')} ➔ Automated monitoring of game bundle deals, hardware sales, and massive discounts.\n"
                f"• {get_link('new-releases')} ➔ Track upcoming releases, developer diaries, and official game trailers.\n"
                f"• {get_link('gaming-headlines')} ➔ Live RSS news headlines tracking major publisher updates and gaming industry news."
            ),
            colour=0xC9A84C,
        )
        embeds.append(game_embed)

        # 12. Events Arena & Support Services Card
        services_embed = discord.Embed(
            title="🏟️  EVENT ARENA & SUPPORT SERVICES",
            description=(
                "*Participate in server-wide events, vote, or contact the staff team for help:*\n\n"
                "📅  **Community Events Arena**\n"
                f"• {get_link('event-calendar')} / {get_link('tournaments')} ➔ Keep track of server-wide tournaments and schedules.\n"
                f"• {get_link('game-nights')} / {get_link('live-events')} ➔ Gather for multiplayer games, stages, and voice events.\n"
                f"• {get_link('setup-wars')} / {get_link('competition-results')} ➔ Vote in our setup wars and view competition results.\n"
                f"• {get_link('polls-and-votes')} ➔ cast your vote on server suggestions, additions, and updates.\n\n"
                "🎫  **Resident Support & Feedback**\n"
                f"• {support_link} ➔ Open a private ticket thread to reach staff for help, moderation requests, or reports.\n"
                f"• {get_link('faq')} ➔ View detailed server guides and answers to frequently asked questions.\n"
                f"• {get_link('suggestions')} ➔ Propose new features, channels, or ideas to improve the Estate.\n"
                f"• {get_link('report-a-member')} ➔ Report citizens breaking bylaws or engaging in toxic conduct."
            ),
            colour=0xC9A84C,
        )
        embeds.append(services_embed)

        # 13. Important Links Card
        footer_embed = discord.Embed(
            title="🔗  IMPORTANT LINKS",
            description=(
                f"• **Permanent Server Invite:** {config.SERVER_INVITE}\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "📜 *We recommend pinning this message for quick reference at any time. Welcome to the Estate!*"
            ),
            colour=0xC9A84C,
        )
        footer_embed.set_footer(text="The Richmen's · Est. 2024")
        if config.RULES_BOTTOM_GIF:
            footer_embed.set_image(url=config.RULES_BOTTOM_GIF)
        embeds.append(footer_embed)

        try:
            for embed in embeds:
                await target.send(embed=embed)
            # Send raw invite link at the bottom so Discord renders the invite embed card widget
            await target.send(config.SERVER_INVITE)
            await ctx.respond(f"✅ Information panel successfully posted to {target.mention}.", ephemeral=True)
            log.info(f"Information panel set up by {ctx.author} in #{target.name}")
        except discord.Forbidden:
            await ctx.respond("❌ Missing permissions to send messages in the target channel.", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(AdminCog(bot))