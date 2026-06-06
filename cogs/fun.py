# ============================================================
#  THE ARCHITECT BOT — cogs/fun.py
#  Fun and engagement commands
#  /coinflip, /8ball, /quote
# ============================================================

import logging
import random
import discord
from discord.ext import commands

log = logging.getLogger("architect.fun")

QUOTES = [
    "An empire is not built in a day, but every day builds the empire.",
    "Wealth is not about having a lot of money. It's about having a lot of options.",
    "The richest person is not the one who has the most, but the one who needs the least.",
    "Success is not final, failure is not fatal — it is the courage to continue that counts.",
    "Those at the top of the mountain didn't fall there.",
    "Luxury is not a necessity to me, but beautiful and good things are.",
    "The secret of getting ahead is getting started.",
    "In the middle of every difficulty lies opportunity.",
    "A man who stops advertising to save money is like a man who stops a clock to save time.",
    "The only way to do great work is to love what you do.",
    "It always seems impossible until it's done.",
    "Do not go where the path may lead — go instead where there is no path and leave a trail.",
    "The empire you build reflects the man you are.",
    "Dress for the empire you want, not the estate you have.",
    "Silence is the language of kings.",
    "Power is not given. It is taken.",
    "A lion doesn't concern himself with the opinions of sheep.",
    "The richest people in the world look for and build networks. Everyone else looks for work.",
    "Comfort is the enemy of achievement.",
    "Work until your idols become your rivals.",
]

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
        question: discord.Option(str, "Your question", required=True),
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
        q = random.choice(QUOTES)
        embed = discord.Embed(
            description=f"*\"{q}\"*",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)


def setup(bot: discord.Bot):
    bot.add_cog(FunCog(bot))