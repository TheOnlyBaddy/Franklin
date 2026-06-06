# ============================================================
#  THE ARCHITECT BOT — cogs/verification.py
#  Full verification gate for The Richmen's Estate
#
#  Flow:
#  Member joins → gets The Stranger role (limited access)
#  → sees only #verify channel
#  → reads welcome + rules
#  → clicks Verify button
#  → The Stranger removed, The Gentlemen assigned
#  → full server access unlocked
#  → logged to #verify-logs with name, ID, date, role
# ============================================================

import logging
from datetime import datetime
import discord
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff

log = logging.getLogger("architect.verification")

# ── IDs ───────────────────────────────────────────────────────
CHANNEL_VERIFY      = Channels.VERIFY
CHANNEL_VERIFY_LOGS = Channels.VERIFY_LOGS
ROLE_STRANGER       = Roles.STRANGER
ROLE_GENTLEMEN      = Roles.GENTLEMEN
CHANNEL_MOD_LOG     = Channels.INCIDENT_LOGS
NEW_ACCOUNT_DAYS    = 7


class VerifyButton(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="I have read the rules — Verify Me",
        emoji="✅",
        style=discord.ButtonStyle.success,
        custom_id="verify_button_v2",
    )
    async def verify(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        member = interaction.user
        guild  = interaction.guild

        # Check if already verified
        gentlemen = guild.get_role(ROLE_GENTLEMEN)
        if gentlemen and gentlemen in member.roles:
            await interaction.followup.send(
                "✅ You are already verified and have full access to the estate.",
                ephemeral=True,
            )
            return

        stranger = guild.get_role(ROLE_STRANGER)

        # Remove The Stranger role
        if stranger and stranger in member.roles:
            try:
                await member.remove_roles(stranger, reason="Verified — removing holding role")
            except discord.Forbidden:
                log.error(f"Could not remove The Stranger from {member}")

        # Assign The Gentlemen role
        if gentlemen:
            try:
                await member.add_roles(gentlemen, reason="Verified — full access granted")
            except discord.Forbidden:
                await interaction.followup.send(
                    "❌ Could not assign your role. Please contact staff.",
                    ephemeral=True,
                )
                return

        # Check account age
        account_age = (discord.utils.utcnow() - member.created_at).days
        is_new      = account_age < NEW_ACCOUNT_DAYS

        # Log to verify-logs
        log_channel = guild.get_channel(CHANNEL_VERIFY_LOGS)
        if log_channel:
            log_embed = discord.Embed(
                title="✅  Member Verified",
                colour=0x2ECC71 if not is_new else 0xF39C12,
                timestamp=datetime.utcnow(),
            )
            log_embed.add_field(name="Member", value=f"{member.mention}", inline=True)
            log_embed.add_field(name="Username", value=f"`{member.name}`", inline=True)
            log_embed.add_field(name="ID", value=f"`{member.id}`", inline=True)
            log_embed.add_field(name="Role Assigned", value="The Gentlemen", inline=True)
            log_embed.add_field(name="Account Age", value=f"{account_age} days", inline=True)
            log_embed.add_field(
                name="Joined Server",
                value=f"<t:{int(member.joined_at.timestamp())}:R>",
                inline=True,
            )
            if is_new:
                log_embed.add_field(
                    name="⚠️  New Account Flag",
                    value=f"Account is only **{account_age} days old** — monitor closely.",
                    inline=False,
                )
            log_embed.set_thumbnail(
                url=member.display_avatar.url if member.display_avatar else discord.Embed.Empty
            )
            log_embed.set_footer(text="The Richmen's · Est. 2024")
            await log_channel.send(embed=log_embed)

        # Alert mod-log for new accounts
        if is_new:
            mod_channel = guild.get_channel(CHANNEL_MOD_LOG)
            if mod_channel:
                alert = discord.Embed(
                    title="⚠️  New Account Verified",
                    description=(
                        f"**Member:** {member.mention} (`{member.id}`)\n"
                        f"**Account Age:** {account_age} days\n"
                        f"**Note:** Account is under {NEW_ACCOUNT_DAYS} days old."
                    ),
                    colour=0xF39C12,
                )
                alert.set_footer(text="The Richmen's · Est. 2024")
                await mod_channel.send(embed=alert)

        claim_ch = guild.get_channel(Channels.CLAIM_STATUS)
        claim_mention = claim_ch.mention if claim_ch else "💎・claim-your-status"

        await interaction.followup.send(
            f"✅ You have been verified. Welcome to The Richmen's Estate — the doors are open.\n\n"
            f"⚠️ **Don't forget to claim your status in {claim_mention} as they are important too!**",
            ephemeral=True,
        )
        log.info(f"{member} verified (account age: {account_age} days)")


class VerificationCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        self.bot.add_view(VerifyButton())
        log.info("Verification view registered.")

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        """Assign roles to new members on join. Bots get Butler role immediately."""
        guild = member.guild

        if member.bot:
            butler_role = None
            # Prioritize matching "butler" role first (skipping managed integration roles)
            for r in guild.roles:
                if r.managed:
                    continue
                if "butler" in r.name.lower():
                    butler_role = r
                    break
            
            # If no butler role found, look for general "bot"/"bots" roles
            if not butler_role:
                for r in guild.roles:
                    if r.managed:
                        continue
                    name_low = r.name.lower()
                    words = name_low.split()
                    if "bot" in words or "bots" in words:
                        butler_role = r
                        break
            if butler_role:
                try:
                    await member.add_roles(butler_role, reason="Automated: Bot joined, assigning Bot/Butler role")
                    log.info(f"Assigned {butler_role.name} role to bot: {member}")
                except discord.Forbidden:
                    log.error(f"Could not assign {butler_role.name} role to bot {member} — check permissions and role hierarchy")
            else:
                log.info(f"No Bot or Butler role found in guild {guild.name} to assign to bot {member} — skipping bot role auto-assignment.")
            return

        stranger = guild.get_role(ROLE_STRANGER)

        if not stranger:
            log.warning(f"The Stranger role not found in {guild.name}")
            return

        try:
            await member.add_roles(stranger, reason="New member — pending verification")
            log.info(f"Assigned The Stranger to {member}")
        except discord.Forbidden:
            log.error(f"Could not assign The Stranger to {member} — check role hierarchy")

    @discord.slash_command(
        name="setup-verify",
        description="Post the verification panel to #verify. Staff only.",
    )
    @is_staff()
    async def setup_verify(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        channel = ctx.guild.get_channel(CHANNEL_VERIFY)
        if not channel:
            await ctx.respond("❌ Verify channel not found.", ephemeral=True)
            return

        import config

        # Section 0: Top GIF Banner
        if config.VERIFY_TOP_GIF:
            top_embed = discord.Embed(colour=0xC9A84C)
            top_embed.set_image(url=config.VERIFY_TOP_GIF)
            await channel.send(embed=top_embed)

        # Welcome embed
        welcome_embed = discord.Embed(
            title="✨  WELCOME TO THE RICHMEN'S ESTATE  ✨",
            description=(
                "*You stand at the gates of one of Discord's most refined, premier, and luxury communities.*\n\n"
                "**The Richmen's Estate** is an exclusive, high-end sanctuary tailored specifically for gamers, broadcasters, content creators, and hardware setup enthusiasts who appreciate class and quality.\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "⚜️  **WHAT AWAITS YOU INSIDE:**\n\n"
                "🎮  `GAMING HUB` — Elite GTA, Valorant, and Minecraft lobbies\n"
                "🎙️  `CREATOR INITIATIVE` — Spotlight, broadcasting, & live support\n"
                "🖥️  `THE BARONY` — Premium hardware displays & tech showcases\n"
                "🏆  `EXCLUSIVE EVENTS` — High-stakes tournaments & epic giveaways\n"
                "📈  `XP ASCENSION` — Dynamic ranking system (Castaway ➔ King)\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n\n"
                "👇 *Please review the sacred laws below to unlock your entrance.*"
            ),
            colour=0xC9A84C,
        )
        welcome_embed.set_footer(text="The Richmen's · Est. 2024")

        # Rules embed
        rules_embed = discord.Embed(
            title="⚜️  THE CONSTITUTION  ⚜️",
            description=(
                "*Welcome to The Richmen's Estate. Our community operates under a strict code of conduct to preserve class, respect, and luxury. By verifying, you pledge to uphold these laws.*\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━"
            ),
            colour=0xC9A84C,
        )
        rules = [
            ("💎  Ⅰ.  RESPECT ALL MEMBERS", "Treat every gentleman and lady with dignity. Harassment, discrimination, toxic behavior, and targeted abuse of any kind will not be tolerated."),
            ("🔇  Ⅱ.  NO SPAM & FLOODING", "Maintain refined conversation. Do not flood chat with repetitive messages, excessive emojis, images, or mass mentions."),
            ("🔞  Ⅲ.  NO NSFW / EXPLICIT CONTENT", "The Estate maintains a clean, sophisticated environment. Sharing explicit, graphic, or adult content of any form is strictly forbidden."),
            ("📢  Ⅳ.  NO SELF-PROMOTION", "No advertising of other servers, social media, products, or channels without formal approval from the Board of Directors."),
            ("📜  Ⅴ.  FOLLOW DISCORD ToS", "All residents must adhere strictly to the Discord Terms of Service and Community Guidelines at all times."),
        ]
        for name, value in rules:
            rules_embed.add_field(name=name, value=value, inline=False)

        rules_embed.add_field(
            name="━━━━━━━━━━━━━━━━━━━━━━",
            value="📜 *Full rules are available in 📜・the-constitution after verification.*",
            inline=False,
        )
        rules_embed.set_footer(text="The Richmen's · Est. 2024")

        # Verify button embed
        claim_ch = ctx.guild.get_channel(Channels.CLAIM_STATUS)
        claim_mention = claim_ch.mention if claim_ch else "💎・claim-your-status"

        verify_embed = discord.Embed(
            title="🔐  SECURE PASSAGEWAY",
            description=(
                "*Click the button below to authenticate your residency and unlock all estate channels.*\n\n"
                "⚠️ *By clicking Verify, you formally pledge to uphold The Constitution and its guidelines.*\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "📌 **IMPORTANT RESIDENT MEMO:**\n"
                "Once verified, make sure to claim your profile interests, platforms, regions, and ranks in " + claim_mention + " to fully customize your experience!"
            ),
            colour=0xC9A84C,
        )
        verify_embed.set_footer(text="The Richmen's · Est. 2024")

        await channel.send(embed=welcome_embed)
        await channel.send(embed=rules_embed)
        await channel.send(embed=verify_embed, view=VerifyButton())

        await ctx.respond("✅ Verification panel posted to the verify channel.", ephemeral=True)
        log.info(f"Verification panel set up by {ctx.author}")

    @discord.slash_command(
        name="verify-stats",
        description="View verification statistics. Staff only.",
    )
    @is_staff()
    async def verify_stats(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        guild          = ctx.guild
        stranger       = guild.get_role(ROLE_STRANGER)
        gentlemen      = guild.get_role(ROLE_GENTLEMEN)
        pending_count  = len(stranger.members) if stranger else 0
        verified_count = len(gentlemen.members) if gentlemen else 0
        total          = guild.member_count

        embed = discord.Embed(
            title="📋  Verification Statistics",
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.add_field(name="Total Members", value=str(total), inline=True)
        embed.add_field(name="Verified", value=str(verified_count), inline=True)
        embed.add_field(name="Pending", value=str(pending_count), inline=True)
        embed.add_field(
            name="Verification Rate",
            value=f"{int(verified_count / total * 100)}%" if total else "N/A",
            inline=True,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(VerificationCog(bot))