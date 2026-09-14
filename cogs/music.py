# ============================================================
#  THE ARCHITECT BOT — cogs/music.py
#  Franklin Records (Studio Playback / Anywhere Audio)
# ============================================================

import asyncio
import logging
from collections import deque
import discord
from discord.ext import commands

import config
from radio.audio import extract_song, create_audio_source, refresh_song_stream, Song

log = logging.getLogger("architect")


class FranklinRecordsControlView(discord.ui.View):
    """Interactive control buttons for Franklin Records player card."""

    def __init__(self, player: "FranklinRecordsPlayer"):
        super().__init__(timeout=None)
        self.player = player

    @discord.ui.button(label="Pause / Resume", style=discord.ButtonStyle.primary, emoji="⏯️", custom_id="franklin_pause_resume")
    async def pause_resume_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.player.voice_client:
            await interaction.response.send_message("❌ Franklin Records is not in a Voice Channel.", ephemeral=True)
            return
        if self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await interaction.response.send_message("⏸️ Playback paused.", ephemeral=True)
        elif self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.send_message("▶️ Playback resumed.", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Nothing is currently playing.", ephemeral=True)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.secondary, emoji="⏭️", custom_id="franklin_skip")
    async def skip_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if self.player.voice_client and (self.player.voice_client.is_playing() or self.player.voice_client.is_paused()):
            self.player.voice_client.stop()
            await interaction.response.send_message("⏭️ Track skipped.", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Nothing is currently playing.", ephemeral=True)

    @discord.ui.button(label="Loop Track", style=discord.ButtonStyle.secondary, emoji="🔁", custom_id="franklin_loop")
    async def loop_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        self.player.loop_mode = not self.player.loop_mode
        state = "ENABLED 🔁" if self.player.loop_mode else "DISABLED ➡️"
        await interaction.response.send_message(f"Loop is now **{state}**.", ephemeral=True)

    @discord.ui.button(label="Queue", style=discord.ButtonStyle.secondary, emoji="📜", custom_id="franklin_queue")
    async def queue_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        embed = self.player.get_queue_embed()
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Stop", style=discord.ButtonStyle.danger, emoji="⏹️", custom_id="franklin_stop")
    async def stop_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        await self.player.stop_and_clear()
        await interaction.response.send_message("⏹️ Playback stopped and queue cleared.", ephemeral=True)


class FranklinRecordsPlayer:
    """Manages audio playback, queue, and VC state for Franklin Records."""

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.name = "Franklin Records"
        self.colour = config.Colours.GOLD
        self.logo_url = os.getenv("RADIO_FRANKLIN_RECORDS_LOGO_URL", "")

        self.queue: deque[Song] = deque()
        self.current_song: Song | None = None
        self.loop_mode: bool = False
        self.voice_client: discord.VoiceClient | None = None
        self.current_channel: discord.VoiceChannel | None = None
        self.bound_text_channel: discord.TextChannel | None = None

        self.next_song_event = asyncio.Event()
        self._worker_task: asyncio.Task | None = None
        self._idle_task: asyncio.Task | None = None

    def count_human_listeners(self) -> int:
        if not self.current_channel:
            return 0
        return sum(1 for m in self.current_channel.members if not m.bot)

    async def ensure_voice(self, target_vc: discord.VoiceChannel, text_ch: discord.TextChannel) -> bool:
        """Connect or move to target Voice Channel."""
        self.bound_text_channel = text_ch
        self.current_channel = target_vc

        if self.voice_client and self.voice_client.is_connected():
            if self.voice_client.channel.id != target_vc.id:
                await self.voice_client.move_to(target_vc)
            return True

        try:
            self.voice_client = await target_vc.connect(timeout=20.0, reconnect=True)
            log.info(f"Franklin Records connected to VC '{target_vc.name}'")
            return True
        except Exception as e:
            log.error(f"Franklin Records connection error: {e}")
            return False

    async def stop_and_clear(self):
        """Stop playback and clear the queue."""
        self.queue.clear()
        self.current_song = None
        self.loop_mode = False
        if self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused()):
            self.voice_client.stop()

    async def disconnect(self):
        """Disconnect from Voice Channel."""
        await self.stop_and_clear()
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            self._worker_task = None
        if self.voice_client and self.voice_client.is_connected():
            try:
                await self.voice_client.disconnect(force=True)
            except Exception:
                pass
        self.voice_client = None
        self.current_channel = None

    async def _player_worker(self):
        """Background loop reading from queue and streaming to VC."""
        while True:
            self.next_song_event.clear()

            if self.loop_mode and self.current_song:
                song = self.current_song
            elif self.queue:
                song = self.queue.popleft()
                self.current_song = song
            else:
                self.current_song = None
                await asyncio.sleep(1)
                continue

            if self.count_human_listeners() == 0:
                log.info("Franklin Records: Empty VC detected. Disconnecting.")
                await self.disconnect()
                break

            if not self.voice_client or not self.voice_client.is_connected():
                await asyncio.sleep(2)
                continue

            # Ensure previous playback is stopped before playing next track
            if self.voice_client.is_playing() or self.voice_client.is_paused():
                try:
                    self.voice_client.stop()
                    await asyncio.sleep(0.2)
                except Exception:
                    pass

            try:
                song = await refresh_song_stream(song)
                self.current_song = song
                source = create_audio_source(song.stream_url)

                def after_play(err):
                    if err:
                        log.warning(f"Franklin Records playback notice for '{song.title}': {err}")
                    self.bot.loop.call_soon_threadsafe(self.next_song_event.set)

                self.voice_client.play(source, after=after_play)
                log.info(f"Franklin Records now playing: '{song.title}' in VC '{self.current_channel.name}'")
                await self._broadcast_now_playing(song)
            except Exception as play_err:
                log.error(f"Franklin Records stream error: {play_err}")
                self.next_song_event.set()

            await self.next_song_event.wait()

    async def _broadcast_now_playing(self, song: Song):
        if not self.bound_text_channel:
            return
        try:
            embed = self.get_player_embed(song)
            view = FranklinRecordsControlView(self)
            await self.bound_text_channel.send(embed=embed, view=view)
        except Exception as e:
            log.debug(f"Could not broadcast Franklin Records now playing: {e}")

    def get_player_embed(self, song: Song) -> discord.Embed:
        embed = discord.Embed(
            title=f"🎙️  {self.name} · Studio Playback",
            description=f"**[{song.title}]({song.url})**",
            colour=self.colour
        )
        embed.add_field(name="⏱️ Duration", value=song.duration_str, inline=True)
        embed.add_field(name="👤 Requested By", value=song.requester.mention, inline=True)
        embed.add_field(name="🔁 Loop", value="On" if self.loop_mode else "Off", inline=True)
        embed.add_field(name="📜 In Queue", value=f"{len(self.queue)} track(s)", inline=True)
        vc_name = self.current_channel.name if self.current_channel else "Voice Channel"
        embed.add_field(name="🔊 Voice Channel", value=vc_name, inline=True)
        if song.thumbnail:
            embed.set_thumbnail(url=song.thumbnail)
        embed.set_footer(text=f"The Richmen's Estate · Franklin Records · Premium Anywhere Audio")
        return embed

    def get_queue_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"📜  Queue · {self.name}",
            colour=self.colour
        )
        if self.current_song:
            embed.add_field(
                name="▶️ Now Playing",
                value=f"**[{self.current_song.title}]({self.current_song.url})** ({self.current_song.duration_str})",
                inline=False
            )
        if not self.queue:
            embed.description = "*The queue is empty. Use `/music play` to add tracks!*"
        else:
            items = []
            for idx, track in enumerate(list(self.queue)[:10], 1):
                items.append(f"`{idx}.` **[{track.title}]({track.url})** — `{track.duration_str}` (via {track.requester.display_name})")
            embed.add_field(name="Up Next", value="\n".join(items), inline=False)
        return embed


class FranklinMusicCog(commands.Cog):
    """Slash command cog for Franklin Records anywhere audio."""

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.player = FranklinRecordsPlayer(bot)

    music = discord.SlashCommandGroup("music", "Franklin Records anywhere audio commands")

    @music.command(name="play", description="Play or queue a song in your Voice Channel.")
    async def play(self, ctx: discord.ApplicationContext, song: str):
        await ctx.defer()
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.respond("❌ You must be in a Voice Channel to play music.", ephemeral=True)
            return

        target_vc = ctx.author.voice.channel
        connected = await self.player.ensure_voice(target_vc, ctx.channel)
        if not connected:
            await ctx.respond("❌ Failed to connect to your Voice Channel.", ephemeral=True)
            return

        track = await extract_song(song, ctx.author)
        if not track:
            await ctx.respond("❌ Could not find or stream that audio track. Please check the song query.", ephemeral=True)
            return

        if not self.player._worker_task or self.player._worker_task.done():
            self.player._worker_task = asyncio.create_task(self.player._player_worker())

        if not self.player.current_song and not (self.player.voice_client and self.player.voice_client.is_playing()):
            self.player.queue.append(track)
            await ctx.respond(f"🎶 **Starting Playback:** [{track.title}]({track.url}) (`{track.duration_str}`)")
            self.player.next_song_event.set()
        else:
            self.player.queue.append(track)
            pos = len(self.player.queue)
            embed = discord.Embed(
                title=f"➕  Added to Queue (Position #{pos})",
                description=f"**[{track.title}]({track.url})**",
                colour=self.player.colour
            )
            embed.add_field(name="⏱️ Duration", value=track.duration_str, inline=True)
            embed.add_field(name="👤 Requested By", value=ctx.author.mention, inline=True)
            if track.thumbnail:
                embed.set_thumbnail(url=track.thumbnail)
            await ctx.respond(embed=embed)

    @music.command(name="skip", description="Skip the currently playing track.")
    async def skip(self, ctx: discord.ApplicationContext):
        if self.player.voice_client and (self.player.voice_client.is_playing() or self.player.voice_client.is_paused()):
            self.player.voice_client.stop()
            await ctx.respond("⏭️ Skipped current track.")
        else:
            await ctx.respond("❌ Nothing is currently playing.", ephemeral=True)

    @music.command(name="pause", description="Pause audio playback.")
    async def pause(self, ctx: discord.ApplicationContext):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await ctx.respond("⏸️ Playback paused.")
        else:
            await ctx.respond("❌ Nothing is currently playing.", ephemeral=True)

    @music.command(name="resume", description="Resume paused playback.")
    async def resume(self, ctx: discord.ApplicationContext):
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await ctx.respond("▶️ Playback resumed.")
        else:
            await ctx.respond("❌ Playback is not paused.", ephemeral=True)

    @music.command(name="loop", description="Toggle loop mode for current track.")
    async def loop(self, ctx: discord.ApplicationContext):
        self.player.loop_mode = not self.player.loop_mode
        state = "ENABLED 🔁" if self.player.loop_mode else "DISABLED ➡️"
        await ctx.respond(f"Track loop is now **{state}**.")

    @music.command(name="queue", description="Display the current music queue.")
    async def queue(self, ctx: discord.ApplicationContext):
        embed = self.player.get_queue_embed()
        await ctx.respond(embed=embed)

    @music.command(name="stop", description="Stop playback and clear queue.")
    async def stop(self, ctx: discord.ApplicationContext):
        await self.player.stop_and_clear()
        await ctx.respond("⏹️ Playback stopped and queue cleared.")

    @music.command(name="join", description="Connect Franklin Records to your Voice Channel.")
    async def join(self, ctx: discord.ApplicationContext):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.respond("❌ You must be in a Voice Channel.", ephemeral=True)
            return
        target_vc = ctx.author.voice.channel
        connected = await self.player.ensure_voice(target_vc, ctx.channel)
        if connected:
            await ctx.respond(f"🎙️ **Franklin Records** connected to **{target_vc.name}**.")
        else:
            await ctx.respond("❌ Failed to connect to Voice Channel.", ephemeral=True)

    @music.command(name="leave", description="Disconnect Franklin Records from Voice Channel.")
    async def leave(self, ctx: discord.ApplicationContext):
        if self.player.voice_client and self.player.voice_client.is_connected():
            await self.player.disconnect()
            await ctx.respond("👋 Disconnected **Franklin Records**.")
        else:
            await ctx.respond("❌ Franklin Records is not in a Voice Channel.", ephemeral=True)

    @music.command(name="nowplaying", description="Display current track player card.")
    async def nowplaying(self, ctx: discord.ApplicationContext):
        if not self.player.current_song:
            await ctx.respond("❌ Nothing is currently playing.", ephemeral=True)
            return
        embed = self.player.get_player_embed(self.player.current_song)
        view = FranklinRecordsControlView(self.player)
        await ctx.respond(embed=embed, view=view)


def setup(bot: discord.Bot):
    import os
    bot.add_cog(FranklinMusicCog(bot))
