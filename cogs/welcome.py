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

log = logging.getLogger("architect.welcome")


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


def setup(bot: discord.Bot):
    bot.add_cog(WelcomeCog(bot))
