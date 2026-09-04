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
from radio.manager import (
    get_radio_bot_by_channel,
    RadioControlView,
    get_franklin_records_player,
)

log = logging.getLogger("architect.cogs.music")


class MusicCog(commands.Cog):
    """Main bot controller for GTA V 24/7 Radio Stations and Franklin Records anywhere music bot."""

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    def _get_target_station(self, ctx: discord.ApplicationContext):
        """Find the radio bot corresponding to this Voice Channel's built-in chat."""
        # Must be in one of the 3 designated radio voice channels' text chats
        target_bot = get_radio_bot_by_channel(ctx.channel.id)
        return target_bot

    def _get_franklin_player(self):
        """Get the active Franklin Records audio engine."""
        return get_franklin_records_player(self.bot)

    async def _verify_vc_chat(self, ctx: discord.ApplicationContext) -> bool:
        """Enforce strictly that /music commands are run inside a non-radio VC's built-in text chat."""
        # 1. Must be run in a Voice Channel
        if not isinstance(ctx.channel, discord.VoiceChannel) and getattr(ctx.channel, "type", None) != discord.ChannelType.voice:
            await ctx.respond(
                "❌ **Command Restricted!**\n"
                "The `/music` commands can **only** be executed inside a Voice Channel's built-in text chat!\n"
                "*(Hover over or open your Voice Channel and click the speech bubble icon)*",
                ephemeral=True
            )
            return False

        # 2. Author must be connected to this exact Voice Channel
        if not ctx.author.voice or not ctx.author.voice.channel or ctx.author.voice.channel.id != ctx.channel.id:
            await ctx.respond(
                f"❌ You must be actively connected to **{ctx.channel.name}** to use Franklin Records!",
                ephemeral=True
            )
            return False

        # 3. Cannot be one of the 3 allocated GTA V 24/7 radio stations
        reserved_vcs = {
            config.RadioStations.RADIO_LOS_SANTOS["channel_id"]: config.RadioStations.RADIO_LOS_SANTOS["name"],
            config.RadioStations.WEST_COAST_CLASSICS["channel_id"]: config.RadioStations.WEST_COAST_CLASSICS["name"],
            config.RadioStations.NON_STOP_POP_FM["channel_id"]: config.RadioStations.NON_STOP_POP_FM["name"],
        }
        if ctx.channel.id in reserved_vcs:
            station_name = reserved_vcs[ctx.channel.id]
            await ctx.respond(
                f"❌ **Reserved Radio Station Channel!**\n"
                f"This voice channel is allocated 24/7 to **{station_name}**.\n"
                f"• Use `/play <query>` here to queue songs on **{station_name}**.\n"
                f"• To use **Franklin Records**, join any other voice channel on the estate!",
                ephemeral=True
            )
            return False

        return True

    # ── GTA V 24/7 Radio Station Commands ─────────────────────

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
                "The `/play` command is for designated 24/7 Radio Voice Channels:\n"
                f"• <#{config.RadioStations.RADIO_LOS_SANTOS['channel_id']}> (Radio Los Santos)\n"
                f"• <#{config.RadioStations.WEST_COAST_CLASSICS['channel_id']}> (West Coast Classics)\n"
                f"• <#{config.RadioStations.NON_STOP_POP_FM['channel_id']}> (Non-Stop-Pop FM)\n\n"
                "💡 **To play music in ANY voice channel**, use `/music play` with **Franklin Records**!",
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
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music skip` for Franklin Records.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}** to skip.", ephemeral=True)
            return

        await target_bot.handle_skip(ctx)

    @discord.slash_command(name="pause", description="Pause playback on this station")
    async def pause(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music pause` for Franklin Records.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_pause(ctx)

    @discord.slash_command(name="resume", description="Resume playback on this station")
    async def resume(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music resume` for Franklin Records.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_resume(ctx)

    @discord.slash_command(name="stop", description="Stop playback and clear this station's queue")
    async def stop(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music stop` for Franklin Records.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_stop(ctx)

    @discord.slash_command(name="queue", description="View the current song queue for this station")
    async def queue(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music queue` for Franklin Records.", ephemeral=True)
            return

        embed = target_bot.get_queue_embed()
        await ctx.respond(embed=embed)

    @discord.slash_command(name="nowplaying", description="View the track currently playing on this station")
    async def nowplaying(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music nowplaying` for Franklin Records.", ephemeral=True)
            return

        if not target_bot.current_song:
            await ctx.respond(f"📻 Nothing is currently playing on **{target_bot.station_name}**. Use `/play` to tune in!", ephemeral=True)
            return

        embed = target_bot.get_player_embed(target_bot.current_song)
        view = RadioControlView(target_bot)
        await ctx.respond(embed=embed, view=view)

    # ── Franklin Records (/music) Commands ─────────────────────

    music_group = discord.SlashCommandGroup(
        name="music",
        description="Franklin Records — High-Fidelity Music in any Voice Channel"
    )

    @music_group.command(name="play", description="Play or queue a song with Franklin Records in your current Voice Channel")
    async def music_play(
        self,
        ctx: discord.ApplicationContext,
        query: discord.Option(str, "Song title or URL (YouTube/SoundCloud)", required=True)
    ):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_play(ctx, query)

    @music_group.command(name="pause", description="Pause Franklin Records playback")
    async def music_pause(self, ctx: discord.ApplicationContext):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_pause(ctx)

    @music_group.command(name="resume", description="Resume Franklin Records playback")
    async def music_resume(self, ctx: discord.ApplicationContext):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_resume(ctx)

    @music_group.command(name="skip", description="Skip the current track on Franklin Records")
    async def music_skip(self, ctx: discord.ApplicationContext):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_skip(ctx)

    @music_group.command(name="stop", description="Stop playback and clear the Franklin Records queue")
    async def music_stop(self, ctx: discord.ApplicationContext):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_stop(ctx)

    @music_group.command(name="queue", description="View the Franklin Records song queue")
    async def music_queue(self, ctx: discord.ApplicationContext):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        embed = player.get_queue_embed()
        await ctx.respond(embed=embed)

    @music_group.command(name="nowplaying", description="View the track currently playing on Franklin Records")
    async def music_nowplaying(self, ctx: discord.ApplicationContext):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        if not player.current_song:
            await ctx.respond("🎙️ Nothing is currently playing on **Franklin Records**. Use `/music play` to start playing!", ephemeral=True)
            return

        from radio.franklin_records import FranklinRecordsControlView
        embed = player.get_player_embed(player.current_song)
        view = FranklinRecordsControlView(player)
        await ctx.respond(embed=embed, view=view)

    @music_group.command(name="loop", description="Toggle loop mode for the current track on Franklin Records")
    async def music_loop(self, ctx: discord.ApplicationContext):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_loop(ctx)

    @music_group.command(name="leave", description="Disconnect Franklin Records from your Voice Channel")
    async def music_leave(self, ctx: discord.ApplicationContext):
        if not await self._verify_vc_chat(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_leave(ctx)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        """Auto-leave VC when empty for Franklin Records."""
        player = self._get_franklin_player()
        if player:
            await player.on_voice_state_update(member, before, after)


def setup(bot: discord.Bot):
    bot.add_cog(MusicCog(bot))

