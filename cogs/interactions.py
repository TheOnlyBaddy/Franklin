# ============================================================
#  THE ARCHITECT BOT — cogs/interactions.py
#  /highfive, /rps, /roast, /compliment, /topic
# ============================================================

import logging
import random
import discord
from discord.ext import commands

log = logging.getLogger("architect.interactions")

ROASTS = [
    "Your Wi-Fi password is probably your birth year, isn't it?",
    "You're the human equivalent of a participation trophy.",
    "I've seen better decisions made by a coin flip.",
    "You bring everyone so much joy — when you leave the room.",
    "Your secrets are safe with me. I never listen anyway.",
    "You're not stupid, you just have bad luck thinking.",
    "If common sense were currency, you'd owe debt.",
    "I'd agree with you but then we'd both be wrong.",
    "You have something on your chin. No, the third one.",
    "Your fashion sense is timeless — it's permanently stuck in the wrong era.",
]

COMPLIMENTS = [
    "Your presence elevates the entire estate.",
    "You have the energy of someone who wins without trying.",
    "The empire would not be the same without your contributions.",
    "Your taste is impeccable — a true Richmen's original.",
    "You carry yourself with the quiet confidence of old money.",
    "The Godfather himself would tip his hat to you.",
    "You make excellence look effortless.",
    "Your energy is the kind money can't buy.",
    "You are exactly the calibre of person this estate was built for.",
    "Rare is the individual who commands respect just by showing up. You are one of them.",
]

TOPICS = [
    "What would your dream server setup look like?",
    "If you could live in any fictional world, where would you go?",
    "What game deserves a proper remaster?",
    "What's the most underrated game you've ever played?",
    "If The Richmen's had a physical location, what would it look like?",
    "What's your most controversial gaming opinion?",
    "GTA 6 — will it live up to the hype?",
    "What's one thing every gamer should experience at least once?",
    "If you could only play one game for the rest of your life, what would it be?",
    "What's your earliest gaming memory?",
    "PC vs Console — settle it once and for all.",
    "What's the best video game soundtrack ever made?",
    "If you could add one feature to Discord, what would it be?",
    "What do you think the future of gaming looks like in 10 years?",
    "What's one game you think is genuinely overrated?",
]

RPS_OUTCOMES = {
    ("rock", "scissors"): "win",
    ("scissors", "paper"): "win",
    ("paper", "rock"): "win",
    ("rock", "paper"): "lose",
    ("scissors", "rock"): "lose",
    ("paper", "scissors"): "lose",
}

RPS_EMOJIS = {"rock": "🪨", "paper": "📄", "scissors": "✂️"}


class InteractionsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    # ── /highfive ─────────────────────────────────────────────

    @discord.slash_command(name="highfive", description="Give someone a high five.")
    async def highfive(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Who to high five", required=True),
    ) -> None:
        if member.id == ctx.author.id:
            await ctx.respond("You can't high five yourself. That's just clapping.", ephemeral=True)
            return
        embed = discord.Embed(
            description=f"🙌 **{ctx.author.display_name}** gave **{member.display_name}** a high five!",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /rps ──────────────────────────────────────────────────

    @discord.slash_command(name="rps", description="Play rock paper scissors against the bot.")
    async def rps(
        self,
        ctx: discord.ApplicationContext,
        choice: discord.Option(str, "Your choice", required=True, choices=["rock", "paper", "scissors"]),
    ) -> None:
        bot_choice = random.choice(["rock", "paper", "scissors"])
        player     = choice.lower()

        if player == bot_choice:
            result = "draw"
            colour = 0x555555
            title  = "🤝  It's a Draw!"
        else:
            outcome = RPS_OUTCOMES.get((player, bot_choice), "lose")
            if outcome == "win":
                result = "win"
                colour = 0x2ECC71
                title  = "🏆  You Win!"
            else:
                result = "lose"
                colour = 0xE74C3C
                title  = "💀  You Lose!"

        embed = discord.Embed(title=title, colour=colour)
        embed.add_field(name="Your Choice", value=f"{RPS_EMOJIS[player]} {player.capitalize()}", inline=True)
        embed.add_field(name="Bot's Choice", value=f"{RPS_EMOJIS[bot_choice]} {bot_choice.capitalize()}", inline=True)
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /roast ────────────────────────────────────────────────

    @discord.slash_command(name="roast", description="Send a playful roast to a member.")
    async def roast(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Who to roast", required=True),
    ) -> None:
        if member.id == ctx.author.id:
            roast = random.choice(ROASTS)
            embed = discord.Embed(
                description=f"🔥 {ctx.author.mention} tried to roast someone else but ended up roasting themselves:\n\n*\"{roast}\"*",
                colour=0xE74C3C,
            )
        else:
            roast = random.choice(ROASTS)
            embed = discord.Embed(
                description=f"🔥 {ctx.author.mention} roasts {member.mention}:\n\n*\"{roast}\"*",
                colour=0xE74C3C,
            )
        embed.set_footer(text="All in good fun · The Richmen's")
        await ctx.respond(embed=embed)

    # ── /compliment ───────────────────────────────────────────

    @discord.slash_command(name="compliment", description="Send a luxury compliment to a member.")
    async def compliment(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Who to compliment", required=True),
    ) -> None:
        compliment = random.choice(COMPLIMENTS)
        embed = discord.Embed(
            description=f"✨ {ctx.author.mention} to {member.mention}:\n\n*\"{compliment}\"*",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /topic ────────────────────────────────────────────────

    @discord.slash_command(name="topic", description="Get a random conversation starter.")
    async def topic(self, ctx: discord.ApplicationContext) -> None:
        t = random.choice(TOPICS)
        embed = discord.Embed(
            title="💬  Conversation Starter",
            description=f"*{t}*",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)


def setup(bot: discord.Bot):
    bot.add_cog(InteractionsCog(bot))