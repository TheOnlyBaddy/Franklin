# ============================================================
#  THE ARCHITECT BOT — cogs/music.py
#  Main Bot Music Controller & Dispatcher
#  Directs /play, /pause, /resume, /skip, /stop, /queue, /nowplaying
#  strictly to the designated GTA V Radio Station bot
# ============================================================

import logging
import discord
from discord.ext import commands

import config
from radio.manager import get_radio_bot_by_channel, RadioControlView

log = logging.getLogger("architect.cogs.music")


class MusicCog(commands.Cog):
    """Main bot controller for GTA V 24/7 Radio Station Music Bots."""

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    def _get_target_station(self, ctx: discord.ApplicationContext):
        """Find the radio bot corresponding to this Voice Channel's built-in chat."""
        # Must be in one of the 3 designated radio voice channels' text chats
        target_bot = get_radio_bot_by_channel(ctx.channel.id)
        return target_bot

    @discord.slash_command(name="play", description="Search and play a song on this Voice Channel's GTA V Radio Station")
    async def play(
        self,
        ctx: discord.ApplicationContext,
        query: discord.Option(str, "Song title or URL (YouTube/SoundCloud)", required=True)
    ):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond(
                "❌ **Wrong Radio Station Channel!**\n"
                "Music commands must be run inside a designated Radio Voice Channel's built-in text chat:\n"
                f"• <#{config.RadioStations.RADIO_LOS_SANTOS['channel_id']}> (Radio Los Santos)\n"
                f"• <#{config.RadioStations.WEST_COAST_CLASSICS['channel_id']}> (West Coast Classics)\n"
                f"• <#{config.RadioStations.NON_STOP_POP_FM['channel_id']}> (Non-Stop-Pop FM)",
                ephemeral=True
            )
            return

        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(
                f"❌ You must be connected inside **{target_bot.station_name}** (<#{target_bot.channel_id}>) to play music!",
                ephemeral=True
            )
            return

        await target_bot.handle_play(ctx, query)

    @discord.slash_command(name="skip", description="Skip the current song playing on this station")
    async def skip(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}** to skip.", ephemeral=True)
            return

        await target_bot.handle_skip(ctx)

    @discord.slash_command(name="pause", description="Pause playback on this station")
    async def pause(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_pause(ctx)

    @discord.slash_command(name="resume", description="Resume playback on this station")
    async def resume(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_resume(ctx)

    @discord.slash_command(name="stop", description="Stop playback and clear this station's queue")
    async def stop(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_stop(ctx)

    @discord.slash_command(name="queue", description="View the current song queue for this station")
    async def queue(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat.", ephemeral=True)
            return

        embed = target_bot.get_queue_embed()
        await ctx.respond(embed=embed)

    @discord.slash_command(name="nowplaying", description="View the track currently playing on this station")
    async def nowplaying(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat.", ephemeral=True)
            return

        if not target_bot.current_song:
            await ctx.respond(f"📻 Nothing is currently playing on **{target_bot.station_name}**. Use `/play` to tune in!", ephemeral=True)
            return

        embed = target_bot.get_player_embed(target_bot.current_song)
        view = RadioControlView(target_bot)
        await ctx.respond(embed=embed, view=view)


def setup(bot: discord.Bot):
    bot.add_cog(MusicCog(bot))
