# ============================================================
#  THE ARCHITECT BOT — radio/manager.py
#  Dedicated 24/7 GTA V Radio Station Bot Engine
#  One sub-bot instance per station, locked to its assigned Voice Channel
# ============================================================

import asyncio
import logging
from collections import deque
import discord
from discord.ext import commands, tasks

import config
from radio.audio import extract_song, create_audio_source, refresh_song_stream, Song

log = logging.getLogger("architect")


class RadioControlView(discord.ui.View):
    """Interactive Button Controls for the 24/7 radio station player."""

    def __init__(self, bot: "RadioStationBot"):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Pause / Resume", style=discord.ButtonStyle.secondary, emoji="⏯️", custom_id="radio_pause_resume")
    async def pause_resume_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.bot.voice_client:
            await interaction.response.send_message("❌ Station is not connected to Voice.", ephemeral=True)
            return
        if self.bot.voice_client.is_playing():
            self.bot.voice_client.pause()
            await interaction.response.send_message(f"⏸️ Paused **{self.bot.station_name}**.", ephemeral=True)
        elif self.bot.voice_client.is_paused():
            self.bot.voice_client.resume()
            await interaction.response.send_message(f"▶️ Resumed **{self.bot.station_name}**.", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Nothing is currently playing.", ephemeral=True)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.secondary, emoji="⏭️", custom_id="radio_skip")
    async def skip_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if self.bot.voice_client and (self.bot.voice_client.is_playing() or self.bot.voice_client.is_paused()):
            self.bot.voice_client.stop()
            await interaction.response.send_message(f"⏭️ Skipped track on **{self.bot.station_name}**.", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Nothing is currently playing.", ephemeral=True)

    @discord.ui.button(label="Loop Track", style=discord.ButtonStyle.secondary, emoji="🔁", custom_id="radio_loop")
    async def loop_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        self.bot.loop_mode = not self.bot.loop_mode
        state = "ENABLED 🔁" if self.bot.loop_mode else "DISABLED ➡️"
        await interaction.response.send_message(f"Track loop is now **{state}** for **{self.bot.station_name}**.", ephemeral=True)

    @discord.ui.button(label="Queue", style=discord.ButtonStyle.secondary, emoji="📜", custom_id="radio_queue")
    async def queue_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        embed = self.bot.get_queue_embed()
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Stop", style=discord.ButtonStyle.danger, emoji="⏹️", custom_id="radio_stop")
    async def stop_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        await self.bot.stop_playback()
        await interaction.response.send_message(f"⏹️ Stopped **{self.bot.station_name}** playback.", ephemeral=True)


class RadioStationBot(discord.Bot):
    """
    Dedicated sub-bot instance representing a GTA V radio station.
    Locked to a single assigned Voice Channel, streams 24/7 audio.
    """

    def __init__(self, station_cfg: dict, *args, **kwargs):
        intents = discord.Intents.default()
        intents.voice_states = True
        intents.guilds = True
        intents.members = True

        super().__init__(intents=intents, *args, **kwargs)

        self.station_id: str = station_cfg["id"]
        self.station_name: str = station_cfg["name"]
        self.freq: str = station_cfg["freq"]
        self.host: str = station_cfg["host"]
        self.genre: str = station_cfg["genre"]
        self.colour: int = station_cfg["colour"]
        self.logo_url: str = station_cfg["logo_url"]
        self.token: str = station_cfg["token"]
        self.channel_id: int = station_cfg["channel_id"]

        self.queue: deque[Song] = deque()
        self.current_song: Song | None = None
        self.loop_mode: bool = False
        self.next_song_event = asyncio.Event()

        self._player_task: asyncio.Task | None = None

    async def on_ready(self):
        log.info(f"🎙️ Radio Station : {self.station_name} ({self.freq}) ── Ready")
        if not self._player_task or self._player_task.done():
            self._player_task = asyncio.create_task(self._player_worker())
        if not self.voice_watchdog.is_running():
            self.voice_watchdog.start()

    def count_human_listeners(self) -> int:
        """Count non-bot members in assigned VC."""
        channel = self.get_channel(self.channel_id)
        if not channel or not isinstance(channel, discord.VoiceChannel):
            return 0
        return sum(1 for m in channel.members if not m.bot)

    async def ensure_voice_connection(self):
        """Ensure sub-bot stays connected to its assigned Voice Channel."""
        if not self.channel_id:
            return
        channel = self.get_channel(self.channel_id)
        if not channel or not isinstance(channel, discord.VoiceChannel):
            return

        if self.voice_clients:
            vc = self.voice_clients[0]
            if vc.channel.id != self.channel_id:
                await vc.move_to(channel)
            return

        try:
            await channel.connect(timeout=20.0, reconnect=True)
            log.info(f"[{self.station_name}] Connected to Voice Channel '{channel.name}'")
        except Exception as e:
            log.warning(f"[{self.station_name}] Voice connection notice: {e}")

    async def stop_playback(self):
        """Stop current track and clear queue."""
        self.queue.clear()
        self.current_song = None
        self.loop_mode = False
        if self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused()):
            self.voice_client.stop()

    @tasks.loop(seconds=20)
    async def voice_watchdog(self):
        """Background loop ensuring connection state and stopping playback if VC is empty."""
        await self.wait_until_ready()
        if self.count_human_listeners() > 0:
            await self.ensure_voice_connection()
        elif self.voice_client and self.voice_client.is_connected():
            if not self.current_song and len(self.queue) == 0:
                pass  # idle state
            else:
                log.info(f"[{self.station_name}] Empty VC. Pausing station playback.")
                await self.stop_playback()

    async def _player_worker(self):
        """Continuous background loop streaming audio tracks."""
        await self.wait_until_ready()
        while not self.is_closed():
            self.next_song_event.clear()

            if self.loop_mode and self.current_song:
                song = self.current_song
            elif self.queue:
                song = self.queue.popleft()
                self.current_song = song
            else:
                self.current_song = None
                await asyncio.sleep(2)
                continue

            if self.count_human_listeners() == 0:
                await asyncio.sleep(2)
                continue

            await self.ensure_voice_connection()
            if not self.voice_client or not self.voice_client.is_connected():
                await asyncio.sleep(3)
                continue

            # Ensure clean state before playing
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
                        log.warning(f"[{self.station_name}] Playback notice for '{song.title}': {err}")
                    self.loop.call_soon_threadsafe(self.next_song_event.set)

                self.voice_client.play(source, after=after_play)
                log.info(f"[{self.station_name}] Now Playing: '{song.title}'")
                await self._broadcast_now_playing(song)
            except Exception as e:
                log.error(f"[{self.station_name}] Error starting '{song.title}': {e}")
                self.next_song_event.set()

            await self.next_song_event.wait()

    async def _broadcast_now_playing(self, song: Song):
        """Send player card embed to VC chat."""
        try:
            channel = self.get_channel(self.channel_id)
            if not channel:
                return
            embed = self.get_player_embed(song)
            view = RadioControlView(self)
            await channel.send(embed=embed, view=view)
        except Exception as e:
            log.debug(f"[{self.station_name}] Could not broadcast player card: {e}")

    def get_player_embed(self, song: Song) -> discord.Embed:
        embed = discord.Embed(
            title=f"📻  {self.station_name} · {self.freq}",
            description=f"**[{song.title}]({song.url})**",
            colour=self.colour
        )
        embed.add_field(name="🎙️ Host", value=self.host, inline=True)
        embed.add_field(name="🎵 Genre", value=self.genre, inline=True)
        embed.add_field(name="⏱️ Duration", value=song.duration_str, inline=True)
        embed.add_field(name="👤 Requested By", value=song.requester.mention, inline=True)
        embed.add_field(name="🔁 Loop", value="On" if self.loop_mode else "Off", inline=True)
        embed.add_field(name="📜 In Queue", value=f"{len(self.queue)} track(s)", inline=True)
        if song.thumbnail:
            embed.set_thumbnail(url=song.thumbnail)
        embed.set_footer(text=f"The Richmen's Estate · 24/7 Radio Network · {self.freq}")
        return embed

    def get_queue_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"📜  Queue · {self.station_name} ({self.freq})",
            colour=self.colour
        )
        if self.current_song:
            embed.add_field(
                name="▶️ Now Playing",
                value=f"**[{self.current_song.title}]({self.current_song.url})** ({self.current_song.duration_str})",
                inline=False
            )
        if not self.queue:
            embed.description = "*Queue is currently empty.*"
        else:
            items = []
            for idx, track in enumerate(list(self.queue)[:10], 1):
                items.append(f"`{idx}.` **[{track.title}]({track.url})** — `{track.duration_str}` (via {track.requester.display_name})")
            embed.add_field(name="Up Next", value="\n".join(items), inline=False)
        return embed
