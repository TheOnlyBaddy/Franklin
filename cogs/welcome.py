# ============================================================
#  THE ARCHITECT BOT — cogs/welcome.py
# ============================================================
import logging
import discord
import config
from discord.ext import commands
from utils.embeds import welcome as welcome_embed
from utils.checks import is_staff
from config import Channels, Roles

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

    user_id = member.id
    target: discord.Member | discord.User = member
    mutual_server_name: str | None = None

    if bot and hasattr(bot, "guilds"):
        for other_guild in bot.guilds:
            if other_guild.id != guild.id:
                m = other_guild.get_member(user_id)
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
            log.info(f"📨 Delivered voluntary departure farewell DM to {member} ({member.id}) via mutual server '{mutual_server_name}'")
        else:
            log.info(f"📨 Delivered voluntary departure farewell DM to {member} ({member.id})")
        return True
    except discord.Forbidden:
        if bot and hasattr(bot, "guilds"):
            for other_guild in bot.guilds:
                if other_guild.id != guild.id:
                    try:
                        other_m = await other_guild.fetch_member(user_id)
                        if other_m:
                            await other_m.send(embed=embed)
                            log.info(f"📨 Delivered farewell DM to {member} ({member.id}) via fallback mutual server '{other_guild.name}'")
                            return True
                    except Exception:
                        continue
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

    @discord.slash_command(name="welcome_test", description="Simulate a welcome card with random GIF in #grand-entrance. Staff only.")
    @is_staff()
    async def welcome_test(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        channel = ctx.guild.get_channel(Channels.GRAND_ENTRANCE)
        if not channel:
            return await ctx.respond("❌ #grand-entrance channel not found.", ephemeral=True)
        embed = welcome_embed(ctx.author)
        await channel.send(embed=embed)
        await ctx.respond(f"✅ Dispatched test welcome card with random GIF to {channel.mention}!", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(WelcomeCog(bot))
