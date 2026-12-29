# ============================================================
#  THE ARCHITECT BOT — cogs/fun.py
#  Fun and engagement commands
#  /coinflip, /8ball, /quote
# ============================================================

import logging
import random
import discord
from discord.ext import commands
from config import get_random_quote, ESTATE_QUOTES

log = logging.getLogger("architect.fun")

QUOTES = ESTATE_QUOTES

EIGHT_BALL_RESPONSES = [
    # Positive
    "It is certain.",
    "Without a doubt.",
    "The empire says yes.",
    "Most likely.",
    "Signs point to yes.",
    "As the Godfather wills it.",
    "Undoubtedly.",
    "Yes, and handsomely so.",
    # Neutral
    "Ask again later.",
    "The consigliere is deliberating.",
    "Cannot predict now.",
    "Concentrate and ask again.",
    # Negative
    "Don't count on it.",
    "My sources say no.",
    "The odds are not in your favor.",
    "Very doubtful.",
    "The estate declines.",
]


class FunCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    # ── /coinflip ─────────────────────────────────────────────

    @discord.slash_command(name="coinflip", description="Flip a coin.")
    async def coinflip(self, ctx: discord.ApplicationContext) -> None:
        result = random.choice(["Heads", "Tails"])
        emoji  = "🪙" if result == "Heads" else "🟡"
        embed  = discord.Embed(
            title=f"{emoji}  {result}",
            description=f"{ctx.author.mention} flipped a coin and got **{result}**.",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /8ball ────────────────────────────────────────────────

    @discord.slash_command(name="8ball", description="Ask the magic 8 ball a question.")
    async def eight_ball(
        self,
        ctx: discord.ApplicationContext,
        question: discord.Option(str, "Your question", required=True, max_length=1000),
    ) -> None:
        response = random.choice(EIGHT_BALL_RESPONSES)
        embed = discord.Embed(
            title="🎱  The Oracle Speaks",
            colour=0x1A1A2E,
        )
        embed.add_field(name="Question", value=question, inline=False)
        embed.add_field(name="Answer", value=f"*{response}*", inline=False)
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /quote ────────────────────────────────────────────────

    @discord.slash_command(name="quote", description="Get a random luxury empire quote.")
    async def quote(self, ctx: discord.ApplicationContext) -> None:
        q = get_random_quote()
        embed = discord.Embed(
            description=f"*\"{q}\"*",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)


def setup(bot: discord.Bot):
    bot.add_cog(FunCog(bot))