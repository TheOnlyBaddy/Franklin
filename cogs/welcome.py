# ============================================================
#  THE ARCHITECT BOT — cogs/welcome.py
# ============================================================
import logging
import discord
import config
from discord.ext import commands
from config import Channels
from utils.embeds import welcome as welcome_embed, welcome_dm as welcome_dm_embed, farewell_dm as farewell_dm_embed

log = logging.getLogger("architect")


async def send_farewell_dm(
    member: discord.Member | discord.User,
    guild: discord.Guild,
    bot: discord.Bot | discord.Client | None = None,
) -> bool:
    """
    Dispatches a luxury farewell DM when a resident voluntarily departs the estate.
    If the user has departed from the primary guild, checks all other servers the bot shares
    with the user (e.g. secondary/appeals server) to deliver the message.
    Returns True if successfully delivered, False if restricted by Discord.
    """
    embed = farewell_dm_embed(member, guild)

    user_id = member.id
    target: discord.Member | discord.User = member
    mutual_server_name: str | None = None

    if bot and hasattr(bot, "guilds"):
        for other_guild in bot.guilds:
            if other_guild.id != guild.id:
                m = other_guild.get_member(user_id)
                if not m:
                    try:
                        m = await other_guild.fetch_member(user_id)
                    except Exception:
                        m = None
                if m:
                    target = m
                    mutual_server_name = other_guild.name
                    break

        if isinstance(target, discord.Member) and target.guild.id == guild.id:
            global_user = bot.get_user(user_id)
            if not global_user:
                try:
                    global_user = await bot.fetch_user(user_id)
                except Exception:
                    pass
            if global_user:
                target = global_user

    try:
        await target.send(embed=embed)
        if mutual_server_name:
            log.info(f"📨 Delivered farewell DM to {member} ({member.id}) via mutual server '{mutual_server_name}'")
        else:
            log.info(f"📨 Delivered voluntary departure farewell DM to {member} ({member.id})")
        return True
    except Exception as e:
        log.debug(f"Farewell DM exception for {member} ({member.id}): {e}")
        return False


class WelcomeEntranceView(discord.ui.View):
    """
    Interactive persistent view attached to Estate Entrance welcome bulletins.
    Provides direct actions:
    1. [ 🔐 Verify ] — Triggers real verification & unlocks access
    2. [ ⚙️ My Status ] — Displays active preferences & roles
    3. [ 🗺️ Explore Estate ] — Direct navigation directory to key channels
    """
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Verify",
        style=discord.ButtonStyle.success,
        emoji="🔐",
        custom_id="welcome_verify_btn",
    )
    async def verify_button(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        guild = interaction.guild
        member = interaction.user
        if not guild or not isinstance(member, discord.Member):
            await interaction.followup.send("❌ This action must be performed inside the server.", ephemeral=True)
            return

        from cogs.verification import get_gentlemen_role, get_stranger_role, NEW_ACCOUNT_DAYS

        gentlemen = get_gentlemen_role(guild)
        stranger = get_stranger_role(guild)

        if gentlemen and gentlemen in member.roles:
            await interaction.followup.send(
                "✅ **You are already verified!** Full estate access has been granted.",
                ephemeral=True,
            )
            return

        # Perform Verification
        if stranger and stranger in member.roles:
            try:
                await member.remove_roles(stranger, reason="Verified via Welcome Entrance button")
            except Exception as e:
                log.debug(f"Notice removing stranger role: {e}")

        if gentlemen:
            try:
                await member.add_roles(gentlemen, reason="Verified via Welcome Entrance button")
            except Exception as e:
                log.error(f"Failed to assign gentlemen role via welcome button: {e}")
                await interaction.followup.send("❌ Missing permissions to assign your verification role. Please contact staff.", ephemeral=True)
                return

        # Audit log to #verify-logs
        try:
            log_channel = config.get_log_channel(guild, "VERIFY_LOGS", "verify-logs", "verification-logs")
            if log_channel:
                account_age = (discord.utils.utcnow() - member.created_at).days
                is_new = account_age < NEW_ACCOUNT_DAYS

                log_embed = discord.Embed(
                    title="✅  Member Verified (Via Entrance Gate)",
                    colour=0x2ECC71 if not is_new else 0xF39C12,
                    timestamp=datetime.utcnow(),
                )
                log_embed.add_field(name="Member", value=f"{member.mention}", inline=True)
                log_embed.add_field(name="Username", value=f"`{member.name}`", inline=True)
                log_embed.add_field(name="ID", value=f"`{member.id}`", inline=True)
                log_embed.add_field(name="Role Assigned", value="The Gentlemen", inline=True)
                log_embed.add_field(name="Account Age", value=f"{account_age} days", inline=True)
                log_embed.set_thumbnail(url=member.display_avatar.url if member.display_avatar else discord.Embed.Empty)
                log_embed.set_footer(text="The Richmen's · Est. 2024")
                await log_channel.send(embed=log_embed)
        except Exception as e:
            log.debug(f"Notice sending verify log from welcome button: {e}")

        # Live Update Message Embed if interaction message exists
        try:
            if interaction.message:
                updated_embed = welcome_embed(member)
                await interaction.message.edit(embed=updated_embed, view=self)
        except Exception as e:
            log.debug(f"Notice editing welcome message after verification: {e}")

        lounge_id = getattr(config.Channels, "LOUNGE", None)
        lounge_mention = f"<#{lounge_id}>" if lounge_id else "**#the-lounge**"
        await interaction.followup.send(
            f"🟢 **VERIFICATION COMPLETE!**\n"
            f"You have accepted the estate bylaws and unlocked full citizenship rights!\n"
            f"• Head to {lounge_mention} to introduce yourself and meet fellow residents.",
            ephemeral=True,
        )

    @discord.ui.button(
        label="My Status",
        style=discord.ButtonStyle.primary,
        emoji="⚙️",
        custom_id="welcome_status_btn",
    )
    async def status_button(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        guild = interaction.guild
        member = interaction.user
        if not guild or not isinstance(member, discord.Member):
            await interaction.followup.send("❌ This action must be performed inside the server.", ephemeral=True)
            return

        roles_ch = guild.get_channel(config.Channels.CLAIM_STATUS)
        roles_link = roles_ch.mention if roles_ch else "`#claim-your-status`"

        # Collect member's assigned status roles
        assigned_status_roles = []
        try:
            from cogs.roles import PING_ROLES, PLATFORM_ROLES, REGION_ROLES, INTEREST_ROLES, AGE_ROLES, GENDER_ROLES
            all_tuples = PING_ROLES + PLATFORM_ROLES + REGION_ROLES + INTEREST_ROLES + AGE_ROLES
            role_map = {}
            for item in all_tuples:
                if isinstance(item, tuple) and len(item) >= 3:
                    role_map[item[0]] = (item[1], item[2])
            for item in GENDER_ROLES:
                if isinstance(item, tuple) and len(item) >= 3:
                    role_map[item[2]] = (item[1], item[0])

            for r in member.roles:
                if r.id in role_map:
                    emoji, name = role_map[r.id]
                    assigned_status_roles.append(f"{emoji} **{name}**")
        except Exception as e:
            log.debug(f"Error fetching status roles for {member}: {e}")

        status_str = "\n".join(assigned_status_roles) if assigned_status_roles else "*No status or notification badges claimed yet.*"

        embed = discord.Embed(
            title=f"⚙️  STATUS & BADGE SUMMARY — {member.display_name}",
            description=(
                f"Here is your current notification and citizen badge setup:\n\n"
                f"{status_str}\n\n"
                f"**━━━━━━━━━━━━━━━━━━━━━━**\n"
                f"💡 *To claim or edit your ping roles, gaming platforms, age, region, and interest tags, visit {roles_link}!*"
            ),
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Citizen Status Engine")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @discord.ui.button(
        label="Explore Estate",
        style=discord.ButtonStyle.secondary,
        emoji="🗺️",
        custom_id="welcome_explore_btn",
    )
    async def explore_button(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        guild = interaction.guild
        if not guild:
            await interaction.followup.send("❌ Server reference unavailable.", ephemeral=True)
            return

        def get_ch_link(ch_id: int | None, fallback: str) -> str:
            if ch_id:
                c = guild.get_channel(ch_id)
                if c:
                    return f"[#{c.name}](https://discord.com/channels/{guild.id}/{c.id})"
            return f"`#{fallback}`"

        lounge_link = get_ch_link(config.Channels.LOUNGE, "the-lounge")
        setups_link = get_ch_link(config.Channels.GAMING_SETUPS, "gaming-setups")
        rules_link = get_ch_link(config.Channels.CONSTITUTION, "the-constitution")
        roles_link = get_ch_link(config.Channels.CLAIM_STATUS, "claim-your-status")
        guide_link = get_ch_link(config.Channels.ESTATE_GUIDE, "estate-guide")

        embed = discord.Embed(
            title="🗺️  THE RICHMEN'S ESTATE — DIRECTORY & COMPASS",
            description=(
                "Click any link below to jump directly to primary estate wings:\n\n"
                f"• 🏛️ **Main Reception:** {guide_link} — Master server map & directory\n"
                f"• 📜 **The Constitution:** {rules_link} — Decorum bylaws & legal code\n"
                f"• 💬 **The Lounge:** {lounge_link} — General chat & main social floor\n"
                f"• 🖥️ **Setup Showcase:** {setups_link} — Gaming rigs, office & studio setups\n"
                f"• ⚙️ **Status Desk:** {roles_link} — Claim gaming titles, platforms & pings\n\n"
                "**━━━━━━━━━━━━━━━━━━━━━━**\n"
                "👑 *Welcome home. Pick a destination above to start your journey.*"
            ),
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Estate Directory")
        await interaction.followup.send(embed=embed, ephemeral=True)


class WelcomeCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Register persistent WelcomeEntranceView on startup."""
        try:
            self.bot.add_view(WelcomeEntranceView())
            log.info("📌 [WELCOME] Registered persistent WelcomeEntranceView")
        except Exception as e:
            log.debug(f"Notice registering WelcomeEntranceView: {e}")

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot or member.guild.id != config.GUILD_ID:
            return
        guild = member.guild

        # Post welcome embed to grand-entrance with interactive view
        channel = guild.get_channel(Channels.GRAND_ENTRANCE)
        if channel:
            try:
                view = WelcomeEntranceView()
                await channel.send(embed=welcome_embed(member), view=view)
                log.info(f"👋 [WELCOME] Dispatched entrance bulletin to #grand-entrance for @{member.name} ({member.id})")
            except discord.HTTPException as e:
                log.error(f"Failed to send welcome: {e}")

        # DM the new member
        await self._send_welcome_dm(member)

    async def _send_welcome_dm(self, member: discord.Member) -> None:
        embed = welcome_dm_embed(member)
        try:
            await member.send(embed=embed)
        except discord.Forbidden:
            pass


def setup(bot: discord.Bot):
    bot.add_cog(WelcomeCog(bot))
