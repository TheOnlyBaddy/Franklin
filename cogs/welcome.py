# ============================================================
#  THE ARCHITECT BOT — cogs/welcome.py
# ============================================================
import logging
import discord
import config
from discord.ext import commands
from utils.embeds import welcome as welcome_embed
from config import Channels, Roles
from utils.checks import is_staff

log = logging.getLogger("architect")


async def send_farewell_dm(member: discord.Member | discord.User, guild: discord.Guild) -> bool:
    """
    Dispatches a luxury farewell DM when a resident voluntarily departs the estate.
    Returns True if successfully delivered, False if restricted by Discord.
    """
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
        colour=0xC9A84C,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Formal Dispatch", icon_url=guild.icon.url if guild.icon else None)

    try:
        await member.send(embed=embed)
        log.info(f"📨 Delivered voluntary departure farewell DM to {member} ({member.id})")
        return True
    except discord.Forbidden:
        log.debug(f"Could not deliver farewell DM to {member} ({member.id}) — no mutual guild or DMs restricted by Discord.")
        return False
    except Exception as e:
        log.debug(f"Farewell DM exception for {member} ({member.id}): {e}")
        return False


class WelcomeCog(commands.Cog):

    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot:
            return
        guild = member.guild

        # Post welcome embed to grand-entrance
        channel = guild.get_channel(Channels.GRAND_ENTRANCE)
        if channel:
            try:
                await channel.send(embed=welcome_embed(member))
            except discord.HTTPException as e:
                log.error(f"Failed to send welcome: {e}")

        # DM the new member
        await self._send_welcome_dm(member)

    async def _send_welcome_dm(self, member: discord.Member) -> None:
        guild_id = member.guild.id
        embed = discord.Embed(
            title="✨  Welcome to The Richmen's Estate  🏛️",
            description=(
                f"Hello {member.mention}! 🚪 The gates of the estate are officially open for you.\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n\n"
                "### 🔐  Step 1 — Verify\n"
                f"Head over to [#verify](https://discord.com/channels/{guild_id}/{Channels.VERIFY}), read our rules, and click the **Verify** button to unlock the server.\n\n"
                "### 💎  Step 2 — Select Your Status\n"
                f"Visit [#claim-your-status](https://discord.com/channels/{guild_id}/{Channels.CLAIM_STATUS}) to select your gaming, pings, region, and age roles.\n\n"
                "### 🥂  Step 3 — Enter The Lounge\n"
                f"Introduce yourself in [#the-lounge](https://discord.com/channels/{guild_id}/{Channels.LOUNGE}) to meet others and start earning rank XP!\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n\n"
                "👑  *From Stranger to King — the empire awaits your rise.*"
            ),
            colour=0xC9A84C,
        )
        # Whitelisted animated Giphy welcome GIF (Gold estate gates opening)
        embed.set_image(url=config.WELCOME_DM_GIF)
        embed.set_footer(text="The Richmen's · Est. 2024")
        try:
            await member.send(embed=embed)
        except discord.Forbidden:
            pass

    @discord.slash_command(name="test-welcome", description="Simulate a welcome event for a member. Staff only.")
    @is_staff()
    async def test_welcome(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to welcome (default: yourself)", required=False),
    ) -> None:
        target = member or ctx.author
        await ctx.defer(ephemeral=True)
        await self.on_member_join(target)
        await ctx.respond(f"✅ Welcome simulation triggered for {target.mention}.", ephemeral=True)

    @discord.slash_command(name="test-farewell", description="Simulate a departure farewell DM. Staff only.")
    @is_staff()
    async def test_farewell(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to send farewell DM to (default: yourself)", required=False),
    ) -> None:
        target = member or ctx.author
        await ctx.defer(ephemeral=True)
        delivered = await send_farewell_dm(target, ctx.guild)
        if delivered:
            await ctx.respond(f"✅ Farewell DM successfully delivered to {target.mention}.", ephemeral=True)
        else:
            await ctx.respond(
                f"⚠️ Could not deliver farewell DM to {target.mention} (Direct messages blocked or restricted by Discord).",
                ephemeral=True,
            )


def setup(bot: discord.Bot):
    bot.add_cog(WelcomeCog(bot))
