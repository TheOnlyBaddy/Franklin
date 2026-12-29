# ============================================================
#  THE ARCHITECT BOT — cogs/trivia.py
#  /trivia — random questions with reactions, tracks scores
# ============================================================

import logging
import asyncio
import random
import aiohttp
import discord
from utils import error_codes as codes, errors
from discord.ext import commands
from html import unescape

log = logging.getLogger("architect.trivia")

REACTION_MAP = {"🇦": 0, "🇧": 1, "🇨": 2, "🇩": 3}
LETTER_MAP   = {0: "🇦", 1: "🇧", 2: "🇨", 3: "🇩"}


class TriviaCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._scores: dict[int, int] = {}  # user_id: score
        self._active_channels: set[int] = set()

    trivia_group = discord.SlashCommandGroup(name="trivia", description="Estate trivia games and score tracking")

    @trivia_group.command(name="play", description="Start a trivia question.")
    async def trivia(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

        if ctx.channel.id in self._active_channels:
            await ctx.respond("❌ A trivia question is already active in this channel.", ephemeral=True)
            return

        self._active_channels.add(ctx.channel.id)
        try:
            await self._play(ctx)
        finally:
            self._active_channels.discard(ctx.channel.id)

    async def _play(self, ctx: discord.ApplicationContext) -> None:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get("https://opentdb.com/api.php?amount=1&type=multiple") as resp:
                    data = await resp.json()
            q = data["results"][0]  # empty when the service is busy
        except Exception as e:
            await ctx.respond(errors.report("Trivia          : No question", e, codes.NO_ANSWER).text, ephemeral=True)
            return

        question    = unescape(q["question"])
        correct     = unescape(q["correct_answer"])
        incorrect   = [unescape(a) for a in q["incorrect_answers"]]
        all_answers = incorrect + [correct]
        random.shuffle(all_answers)
        correct_idx = all_answers.index(correct)

        options_text = "\n".join(
            f"{LETTER_MAP[i]}  {ans}" for i, ans in enumerate(all_answers)
        )

        embed = discord.Embed(
            title="🧠  Trivia Time!",
            description=f"**{question}**\n\n{options_text}\n\n*You have 20 seconds to answer!*",
            colour=0xC9A84C,
        )
        embed.add_field(name="Category", value=q["category"], inline=True)
        embed.add_field(name="Difficulty", value=q["difficulty"].capitalize(), inline=True)
        embed.set_footer(text="The Richmen's · Est. 2024")

        msg = await ctx.respond(embed=embed)
        real_msg = await ctx.interaction.original_response()

        for emoji in list(REACTION_MAP.keys())[:len(all_answers)]:
            await real_msg.add_reaction(emoji)

        await asyncio.sleep(20)

        # Fetch updated reactions
        real_msg = await ctx.channel.fetch_message(real_msg.id)
        correct_emoji = LETTER_MAP[correct_idx]
        winners = []

        for reaction in real_msg.reactions:
            if str(reaction.emoji) == correct_emoji:
                async for user in reaction.users():
                    if not user.bot:
                        winners.append(user)
                        self._scores[user.id] = self._scores.get(user.id, 0) + 1

        result_embed = discord.Embed(
            title="✅  Time's Up!",
            colour=0x2ECC71,
        )
        result_embed.add_field(name="Question", value=question, inline=False)
        result_embed.add_field(name="Correct Answer", value=f"{correct_emoji} **{correct}**", inline=False)

        if winners:
            result_embed.add_field(
                name=f"🎉 Correct ({len(winners)})",
                value=" ".join(w.mention for w in winners[:10]),
                inline=False,
            )
        else:
            result_embed.add_field(name="No correct answers", value="Better luck next time!", inline=False)

        result_embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.channel.send(embed=result_embed)

    @trivia_group.command(name="score", description="Check your trivia score.")
    async def triviascore(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to check (default: yourself)", required=False),
    ) -> None:
        target = member or ctx.author
        score  = self._scores.get(target.id, 0)
        embed  = discord.Embed(
            description=f"🧠 **{target.display_name}** has answered **{score}** trivia question(s) correctly.",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)


def setup(bot: discord.Bot):
    bot.add_cog(TriviaCog(bot))