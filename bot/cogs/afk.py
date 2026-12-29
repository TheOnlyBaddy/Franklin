# ============================================================
#  THE ARCHITECT BOT — cogs/afk.py
#  AFK system — members set AFK status,
#  bot notifies when they are mentioned
# ============================================================

import logging
from datetime import datetime
import discord
import config
from discord.ext import commands

log = logging.getLogger("architect.afk")


class AFKCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # {(guild_id, user_id): {"reason": str, "since": datetime}}
        self._afk: dict[tuple, dict] = {}

    @discord.slash_command(name="afk", description="Set your AFK status.")
    async def afk(
        self,
        ctx: discord.ApplicationContext,
        reason: discord.Option(str, "AFK reason (optional)", required=False, default="AFK", max_length=400),
    ) -> None:
        await ctx.defer(ephemeral=True)
        key = (ctx.guild.id, ctx.author.id)
        self._afk[key] = {"reason": reason, "since": datetime.utcnow()}

        # Add [AFK] to nickname
        try:
            current_nick = ctx.author.display_name
            if not current_nick.startswith("[AFK]"):
                await ctx.author.edit(nick=f"[AFK] {current_nick}"[:32])
        except discord.Forbidden:
            pass

        await ctx.respond(
            f"✅ You are now AFK: *{reason}*\nI'll notify people who mention you.",
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return

        # Remove AFK if the AFK member sends a message
        author_key = (message.guild.id, message.author.id)
        if author_key in self._afk:
            del self._afk[author_key]
            try:
                nick = message.author.display_name
                if nick.startswith("[AFK] "):
                    await message.author.edit(nick=nick[6:] or None)
            except discord.Forbidden:
                pass
            try:
                msg = await message.channel.send(
                    embed=discord.Embed(
                        description=f"✅ Welcome back {message.author.mention}! Your AFK status has been removed.",
                        colour=0x2ECC71,
                    )
                )
                import asyncio
                await asyncio.sleep(5)
                await msg.delete()
            except discord.HTTPException:
                pass
            return

        # Notify if an AFK member is mentioned
        for mentioned in message.mentions:
            key = (message.guild.id, mentioned.id)
            if key in self._afk:
                afk_data = self._afk[key]
                since    = afk_data["since"]
                elapsed  = datetime.utcnow() - since
                minutes  = int(elapsed.total_seconds() / 60)

                try:
                    await message.channel.send(
                        embed=discord.Embed(
                            description=(
                                f"💤 **{mentioned.display_name}** is AFK: *{afk_data['reason']}*\n"
                                f"Away for **{minutes} minute(s)**."
                            ),
                            colour=0x555555,
                        ),
                        delete_after=8,
                    )
                except discord.HTTPException:
                    pass


def setup(bot: discord.Bot):
    bot.add_cog(AFKCog(bot))