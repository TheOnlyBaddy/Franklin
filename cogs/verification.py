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
import config
from config import Channels, Roles
from discord.ext import commands
from utils.checks import is_staff

log = logging.getLogger("architect")

# ── IDs ───────────────────────────────────────────────────────
# ── IDs & Helpers ─────────────────────────────────────────────
CHANNEL_VERIFY      = Channels.VERIFY
CHANNEL_VERIFY_LOGS = Channels.VERIFY_LOGS
CHANNEL_MOD_LOG     = Channels.INCIDENT_LOGS
NEW_ACCOUNT_DAYS    = 7

def get_gentlemen_role(guild: discord.Guild) -> discord.Role | None:
    if not guild:
        return None
    r_id = Roles.GENTLEMEN
    if r_id:
        r = guild.get_role(r_id)
        if r:
            return r
    return discord.utils.get(guild.roles, name="🎟️ Gentlemen") or discord.utils.get(guild.roles, name="Gentlemen")

def get_stranger_role(guild: discord.Guild) -> discord.Role | None:
    if not guild:
        return None
    r_id = Roles.STRANGER
    if r_id:
        r = guild.get_role(r_id)
        if r:
            return r
    return discord.utils.get(guild.roles, name="🎭 Stranger") or discord.utils.get(guild.roles, name="Stranger")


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
        gentlemen = get_gentlemen_role(guild)
        if gentlemen and gentlemen in member.roles:
            await interaction.followup.send(
                "✅ You are already verified and have full access to the estate.",
                ephemeral=True,
            )
            return

        stranger = get_stranger_role(guild)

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
        log_channel = config.get_log_channel(guild, "VERIFY_LOGS", "verify-logs", "verification-logs")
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
            mod_channel = config.get_incident_log_channel(guild)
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

        # Save VerifiedMember to DB
        try:
            from database.db import get_session
            from database.models import VerifiedMember

            async with await get_session() as session:
                v_rec = VerifiedMember(
                    guild_id=guild.id,
                    user_id=member.id,
                )
                session.add(v_rec)
                await session.commit()
        except Exception as e:
            log.warning(f"  ⚠️  Verify DB     : Could not save verified member to DB — {e}")

        await interaction.followup.send(
            f"✅ You have been verified. Welcome to The Richmen's Estate — the doors are open.\n\n"
            f"⚠️ **Don't forget to claim your status in {claim_mention} as they are important too!**",
            ephemeral=True,
        )
        log.info(f"🛡️ [VERIFIED] @{member.name} ({member.id}) verified — Assigned 'The Gentlemen' (Account age: {account_age}d)")


class VerificationCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        self.bot.add_view(VerifyButton())
        log.info("  🔐  Security Gateway  : Verification button view registered")

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        """Assign roles to new members on join. Bots get Butler role immediately."""
        if member.guild.id != config.GUILD_ID:
            return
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
                    log.info(f"🤖 [BOT JOIN] @{member.name} ({member.id}) — Assigned {butler_role.name} role")
                except discord.Forbidden:
                    log.error(f"Could not assign {butler_role.name} role to bot {member} — check permissions and role hierarchy")
            else:
                log.info(f"No Bot or Butler role found in guild {guild.name} to assign to bot {member} — skipping bot role auto-assignment.")
            return

        stranger = get_stranger_role(guild)

        if not stranger:
            log.warning(f"⚠️ The Stranger role not found in {guild.name}")
            return

        try:
            await member.add_roles(stranger, reason="New member — pending verification")
            log.info(f"👤 [MEMBER JOIN] @{member.name} ({member.id}) — Assigned holding role 'The Stranger' (Pending Verification)")
        except discord.Forbidden:
            log.error(f"Could not assign The Stranger to {member} — check role hierarchy")

    @discord.slash_command(
        name="verify-stats",
        description="View verification statistics. Staff only.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )
    @is_staff()
    async def verify_stats(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        guild          = ctx.guild
        stranger       = get_stranger_role(guild)
        gentlemen      = get_gentlemen_role(guild)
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