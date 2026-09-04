# ============================================================
#  THE ARCHITECT BOT — radio/manager.py
#  Dedicated 24/7 GTA V Radio Station Bot Engine
#  One instance per station, locked to its assigned Voice Channel
# ============================================================

import asyncio
import logging
from collections import deque
import discord
from discord.ext import commands, tasks

import config
from radio.audio import extract_song, create_audio_source, Song

log = logging.getLogger("architect.radio")


class RadioControlView(discord.ui.View):
    """Interactive Button Controls for the /nowplaying player."""

    def __init__(self, bot: "RadioStationBot"):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Pause / Resume", style=discord.ButtonStyle.secondary, emoji="⏯️", custom_id="radio_pause_resume")
    async def pause_resume_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.bot.is_in_assigned_vc(interaction.user):
            await interaction.response.send_message(
                f"❌ You must be inside the **{self.bot.station_name}** voice channel to use radio controls.",
                ephemeral=True
            )
            return

        vc = self.bot.voice_client
        if not vc:
            await interaction.response.send_message("❌ Station is not connected to voice.", ephemeral=True)
            return

        if vc.is_playing():
            vc.pause()
            await interaction.response.send_message("⏸️ Playback paused.", ephemeral=True)
        elif vc.is_paused():
            vc.resume()
            await interaction.response.send_message("▶️ Playback resumed.", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Nothing is currently playing.", ephemeral=True)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.secondary, emoji="⏭️", custom_id="radio_skip")
    async def skip_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.bot.is_in_assigned_vc(interaction.user):
            await interaction.response.send_message(
                f"❌ You must be inside the **{self.bot.station_name}** voice channel to use radio controls.",
                ephemeral=True
            )
            return

        vc = self.bot.voice_client
        if not vc or not vc.is_playing():
            await interaction.response.send_message("❌ Nothing is currently playing to skip.", ephemeral=True)
            return

        vc.stop()
        await interaction.response.send_message("⏭️ Skipped current track.", ephemeral=True)

    @discord.ui.button(label="Loop Track", style=discord.ButtonStyle.secondary, emoji="🔁", custom_id="radio_loop")
    async def loop_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.bot.is_in_assigned_vc(interaction.user):
            await interaction.response.send_message(
                f"❌ You must be inside the **{self.bot.station_name}** voice channel to use radio controls.",
                ephemeral=True
            )
            return

        self.bot.loop_mode = not self.bot.loop_mode
        status = "ENABLED 🔁" if self.bot.loop_mode else "DISABLED ➡️"
        await interaction.response.send_message(f"Track loop is now **{status}**.", ephemeral=True)

    @discord.ui.button(label="Queue", style=discord.ButtonStyle.secondary, emoji="📜", custom_id="radio_queue_view")
    async def queue_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        embed = self.bot.get_queue_embed()
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Stop", style=discord.ButtonStyle.danger, emoji="⏹️", custom_id="radio_stop")
    async def stop_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.bot.is_in_assigned_vc(interaction.user):
            await interaction.response.send_message(
                f"❌ You must be inside the **{self.bot.station_name}** voice channel to use radio controls.",
                ephemeral=True
            )
            return

        vc = self.bot.voice_client
        self.bot.queue.clear()
        self.bot.current_song = None
        self.bot.loop_mode = False
        if vc and (vc.is_playing() or vc.is_paused()):
            vc.stop()
        await interaction.response.send_message("⏹️ Playback stopped and radio queue cleared.", ephemeral=True)


class RadioStationBot(discord.Bot):
    """Dedicated bot instance controlling one specific GTA V Radio Station."""

    def __init__(self, station_config: dict):
        intents = discord.Intents.default()
        intents.voice_states = True
        intents.guilds = True
        intents.message_content = True

        super().__init__(
            intents=intents,
            debug_guilds=[config.GUILD_ID] if config.GUILD_ID else None,
            auto_sync_commands=True
        )

        self.station_config: dict = station_config
        self.station_id: str = station_config["id"]
        self.station_name: str = station_config["name"]
        self.freq: str = station_config["freq"]
        self.host: str = station_config["host"]
        self.genre: str = station_config["genre"]
        self.colour: int = station_config["colour"]
        self.logo_url: str = station_config["logo_url"]
        self.channel_id: int = station_config["channel_id"]
        self.token: str = station_config["token"]

        # Playback State
        self.queue: deque[Song] = deque()
        self.current_song: Song | None = None
        self.loop_mode: bool = False
        self.voice_client: discord.VoiceClient | None = None
        self.next_song_event = asyncio.Event()

        # Register slash commands
        self._register_commands()

    def is_in_assigned_vc(self, member: discord.Member) -> bool:
        """Check if a member is physically connected to this radio's assigned Voice Channel."""
        return member.voice is not None and member.voice.channel is not None and member.voice.channel.id == self.channel_id

    async def on_ready(self):
        log.info(f"📻 [{self.station_name} · {self.freq}] Online as {self.user} (ID: {self.user.id})")
        # Set dynamic GTA radio presence
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.listening,
                name=f"{self.freq} · {self.genre}"
            )
        )
        # Ensure 24/7 voice connection on boot
        await self.ensure_voice_connection()
        # Start 24/7 connection watchdog and queue worker
        if not self.voice_watchdog.is_running():
            self.voice_watchdog.start()
        if not hasattr(self, "_player_worker_task") or self._player_worker_task.done():
            self._player_worker_task = asyncio.create_task(self._player_worker())

    async def ensure_voice_connection(self):
        """Connect or reconnect to the assigned voice channel 24/7."""
        channel = self.get_channel(self.channel_id)
        if not channel or not isinstance(channel, discord.VoiceChannel):
            try:
                channel = await self.fetch_channel(self.channel_id)
            except Exception as e:
                log.warning(f"[{self.station_name}] Could not find Voice Channel {self.channel_id}: {e}")
                return

        # Check existing voice clients
        for vc in self.voice_clients:
            if vc.channel.id == self.channel_id and vc.is_connected():
                self.voice_client = vc
                return

        try:
            log.info(f"[{self.station_name}] Connecting to voice channel '{channel.name}' (24/7 Radio)...")
            self.voice_client = await channel.connect(reconnect=True, timeout=20.0)
            log.info(f"[{self.station_name}] Successfully connected to '{channel.name}'.")
        except discord.ClientException as e:
            if "already connected" in str(e).lower():
                self.voice_client = channel.guild.voice_client
            else:
                log.error(f"[{self.station_name}] Connection error: {e}")
        except Exception as e:
            log.error(f"[{self.station_name}] Failed to join voice channel: {e}")

    @tasks.loop(seconds=20)
    async def voice_watchdog(self):
        """24/7 Watchdog: Ensures the bot stays connected to its assigned Voice Channel."""
        if not self.is_ready():
            return

        needs_reconnect = False
        if not self.voice_client or not self.voice_client.is_connected():
            needs_reconnect = True
        elif self.voice_client.channel.id != self.channel_id:
            # Move back to assigned channel if somehow moved
            try:
                target_channel = self.get_channel(self.channel_id) or await self.fetch_channel(self.channel_id)
                await self.voice_client.move_to(target_channel)
            except Exception:
                needs_reconnect = True

        if needs_reconnect:
            await self.ensure_voice_connection()

    async def _player_worker(self):
        """Continuous background worker that streams songs from the queue."""
        await self.wait_until_ready()
        while not self.is_closed():
            self.next_song_event.clear()

            # If loop mode is enabled and a song was just playing, replay it
            if self.loop_mode and self.current_song:
                song = self.current_song
            elif self.queue:
                song = self.queue.popleft()
                self.current_song = song
            else:
                self.current_song = None
                await asyncio.sleep(2)
                continue

            # Ensure voice client is ready
            await self.ensure_voice_connection()
            if not self.voice_client or not self.voice_client.is_connected():
                await asyncio.sleep(3)
                continue

            try:
                source = create_audio_source(song.stream_url)

                def after_playback(err):
                    if err:
                        log.error(f"[{self.station_name}] Playback error: {err}")
                    self.loop.call_soon_threadsafe(self.next_song_event.set)

                self.voice_client.play(source, after=after_playback)
                log.info(f"[{self.station_name}] Now playing: '{song.title}'")

                # Post Now Playing announcement in the VC chat
                await self._broadcast_now_playing(song)

            except Exception as play_err:
                log.error(f"[{self.station_name}] Error initiating stream for '{song.title}': {play_err}")
                self.next_song_event.set()

            # Wait until current track finishes
            await self.next_song_event.wait()

    async def _broadcast_now_playing(self, song: Song):
        """Send formatted player card with buttons to the assigned VC chat."""
        try:
            channel = self.get_channel(self.channel_id) or await self.fetch_channel(self.channel_id)
            embed = self.get_player_embed(song)
            view = RadioControlView(self)
            await channel.send(embed=embed, view=view)
        except Exception as e:
            log.warning(f"[{self.station_name}] Could not send now playing card: {e}")

    def get_player_embed(self, song: Song) -> discord.Embed:
        """Create a styled Los Santos radio dial player embed."""
        embed = discord.Embed(
            title=f"📻  {self.station_name} · {self.freq}",
            description=f"**[{song.title}]({song.url})**",
            colour=self.colour
        )
        embed.add_field(name="🎙️ Host", value=self.host, inline=True)
        embed.add_field(name="🎵 Genre", value=self.genre, inline=True)
        embed.add_field(name="⏱️ Duration", value=song.duration_str, inline=True)
        embed.add_field(name="👤 Requested By", value=song.requester.mention, inline=True)

        loop_status = "🔁 Active" if self.loop_mode else "Off"
        embed.add_field(name="🔁 Loop", value=loop_status, inline=True)
        embed.add_field(name="📜 In Queue", value=f"{len(self.queue)} track(s)", inline=True)

        if song.thumbnail:
            embed.set_thumbnail(url=song.thumbnail)

        embed.set_footer(
            text=f"The Richmen's Estate · 24/7 Radio Network · {self.freq}",
            icon_url=self.logo_url
        )
        return embed

    def get_queue_embed(self) -> discord.Embed:
        """Create a queue list embed."""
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
            embed.description = "*The queue is empty. Use `/play` to add tracks!*"
        else:
            lines = []
            for idx, track in enumerate(list(self.queue)[:10], 1):
                lines.append(f"`{idx}.` **[{track.title}]({track.url})** — `{track.duration_str}` (via {track.requester.display_name})")
            if len(self.queue) > 10:
                lines.append(f"*... and {len(self.queue) - 10} more track(s)*")
            embed.add_field(name="Up Next", value="\n".join(lines), inline=False)

        embed.set_footer(text=f"Total: {len(self.queue)} track(s) in queue · {self.station_name}")
        return embed

    def _register_commands(self):
        """Register slash commands locked strictly to this radio's VC built-in chat."""

        @self.slash_command(name="play", description=f"Search and play a song on {self.station_name} (VC chat only)")
        async def play_command(ctx: discord.ApplicationContext, query: discord.Option(str, "Song title or URL (YouTube/SoundCloud)", required=True)):
            # Strict channel check: Must be in this radio's VC chat
            if ctx.channel.id != self.channel_id:
                await ctx.respond(
                    f"❌ **Wrong Radio Station Channel!**\n"
                    f"This command only works inside the **{self.station_name}** Voice Channel's built-in text chat (<#{self.channel_id}>).",
                    ephemeral=True
                )
                return

            if not self.is_in_assigned_vc(ctx.author):
                await ctx.respond(
                    f"❌ You must be connected inside the **{self.station_name}** voice channel (<#{self.channel_id}>) to play music!",
                    ephemeral=True
                )
                return

            await ctx.defer()

            song = await extract_song(query, ctx.author)
            if not song:
                await ctx.respond("❌ Could not find or stream that audio track. Please try a different query or link.", ephemeral=True)
                return

            # If nothing currently playing, push and trigger immediately
            if not self.current_song and not (self.voice_client and self.voice_client.is_playing()):
                self.queue.append(song)
                await ctx.respond(
                    f"🎶 **Starting Playback on {self.station_name}:** [{song.title}]({song.url}) (`{song.duration_str}`)"
                )
                self.next_song_event.set()
            else:
                self.queue.append(song)
                position = len(self.queue)
                embed = discord.Embed(
                    title=f"➕  Added to {self.station_name} Queue (Position #{position})",
                    description=f"**[{song.title}]({song.url})**",
                    colour=self.colour
                )
                embed.add_field(name="⏱️ Duration", value=song.duration_str, inline=True)
                embed.add_field(name="👤 Requested By", value=ctx.author.mention, inline=True)
                if song.thumbnail:
                    embed.set_thumbnail(url=song.thumbnail)
                embed.set_footer(text=f"Queue size: {len(self.queue)} | {self.freq}")
                await ctx.respond(embed=embed)

        @self.slash_command(name="skip", description=f"Skip the current song on {self.station_name}")
        async def skip_command(ctx: discord.ApplicationContext):
            if ctx.channel.id != self.channel_id:
                await ctx.respond(f"❌ This command only works inside <#{self.channel_id}>.", ephemeral=True)
                return
            if not self.is_in_assigned_vc(ctx.author):
                await ctx.respond("❌ You must be in this station's voice channel to skip.", ephemeral=True)
                return

            if self.voice_client and self.voice_client.is_playing():
                self.voice_client.stop()
                await ctx.respond("⏭️ Skipped track!")
            else:
                await ctx.respond("❌ Nothing is currently playing.", ephemeral=True)

        @self.slash_command(name="pause", description=f"Pause playback on {self.station_name}")
        async def pause_command(ctx: discord.ApplicationContext):
            if ctx.channel.id != self.channel_id:
                await ctx.respond(f"❌ This command only works inside <#{self.channel_id}>.", ephemeral=True)
                return
            if not self.is_in_assigned_vc(ctx.author):
                await ctx.respond("❌ You must be in this station's voice channel.", ephemeral=True)
                return

            if self.voice_client and self.voice_client.is_playing():
                self.voice_client.pause()
                await ctx.respond("⏸️ Playback paused. Use `/resume` to continue.")
            else:
                await ctx.respond("❌ Nothing is currently playing.", ephemeral=True)

        @self.slash_command(name="resume", description=f"Resume playback on {self.station_name}")
        async def resume_command(ctx: discord.ApplicationContext):
            if ctx.channel.id != self.channel_id:
                await ctx.respond(f"❌ This command only works inside <#{self.channel_id}>.", ephemeral=True)
                return
            if not self.is_in_assigned_vc(ctx.author):
                await ctx.respond("❌ You must be in this station's voice channel.", ephemeral=True)
                return

            if self.voice_client and self.voice_client.is_paused():
                self.voice_client.resume()
                await ctx.respond("▶️ Playback resumed.")
            else:
                await ctx.respond("❌ Playback is not paused.", ephemeral=True)

        @self.slash_command(name="stop", description=f"Stop playback and clear the queue on {self.station_name}")
        async def stop_command(ctx: discord.ApplicationContext):
            if ctx.channel.id != self.channel_id:
                await ctx.respond(f"❌ This command only works inside <#{self.channel_id}>.", ephemeral=True)
                return
            if not self.is_in_assigned_vc(ctx.author):
                await ctx.respond("❌ You must be in this station's voice channel.", ephemeral=True)
                return

            self.queue.clear()
            self.current_song = None
            self.loop_mode = False
            if self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused()):
                self.voice_client.stop()
            await ctx.respond(f"⏹️ Stopped {self.station_name} and cleared the queue.")

        @self.slash_command(name="queue", description=f"View the current song queue for {self.station_name}")
        async def queue_command(ctx: discord.ApplicationContext):
            if ctx.channel.id != self.channel_id:
                await ctx.respond(f"❌ This command only works inside <#{self.channel_id}>.", ephemeral=True)
                return
            embed = self.get_queue_embed()
            await ctx.respond(embed=embed)

        @self.slash_command(name="nowplaying", description=f"View the track currently playing on {self.station_name}")
        async def nowplaying_command(ctx: discord.ApplicationContext):
            if ctx.channel.id != self.channel_id:
                await ctx.respond(f"❌ This command only works inside <#{self.channel_id}>.", ephemeral=True)
                return
            if not self.current_song:
                await ctx.respond("📻 Nothing is currently playing on this station. Use `/play` to tune in!", ephemeral=True)
                return
            embed = self.get_player_embed(self.current_song)
            view = RadioControlView(self)
            await ctx.respond(embed=embed, view=view)


    async def handle_play(self, ctx: discord.ApplicationContext, query: str):
        """Called by main bot slash command to play/queue audio on this station."""
        await ctx.defer()
        song = await extract_song(query, ctx.author)
        if not song:
            await ctx.respond("❌ Could not find or stream that audio track. Please try a different query or link.", ephemeral=True)
            return

        if not self.current_song and not (self.voice_client and self.voice_client.is_playing()):
            self.queue.append(song)
            await ctx.respond(
                f"🎶 **Starting Playback on {self.station_name} ({self.freq}):** [{song.title}]({song.url}) (`{song.duration_str}`)"
            )
            self.next_song_event.set()
        else:
            self.queue.append(song)
            position = len(self.queue)
            embed = discord.Embed(
                title=f"➕  Added to {self.station_name} Queue (Position #{position})",
                description=f"**[{song.title}]({song.url})**",
                colour=self.colour
            )
            embed.add_field(name="⏱️ Duration", value=song.duration_str, inline=True)
            embed.add_field(name="👤 Requested By", value=ctx.author.mention, inline=True)
            if song.thumbnail:
                embed.set_thumbnail(url=song.thumbnail)
            embed.set_footer(text=f"Queue size: {len(self.queue)} | {self.freq}")
            await ctx.respond(embed=embed)

    async def handle_skip(self, ctx: discord.ApplicationContext):
        """Called by main bot slash command to skip current song."""
        if self.voice_client and self.voice_client.is_playing():
            self.voice_client.stop()
            await ctx.respond(f"⏭️ Skipped current track on **{self.station_name}**!")
        else:
            await ctx.respond("❌ Nothing is currently playing on this station.", ephemeral=True)

    async def handle_pause(self, ctx: discord.ApplicationContext):
        """Called by main bot slash command to pause playback."""
        if self.voice_client and self.voice_client.is_playing():
            self.voice_client.pause()
            await ctx.respond(f"⏸️ **{self.station_name}** paused. Use `/resume` to continue.")
        else:
            await ctx.respond("❌ Nothing is currently playing on this station.", ephemeral=True)

    async def handle_resume(self, ctx: discord.ApplicationContext):
        """Called by main bot slash command to resume playback."""
        if self.voice_client and self.voice_client.is_paused():
            self.voice_client.resume()
            await ctx.respond(f"▶️ **{self.station_name}** playback resumed.")
        else:
            await ctx.respond("❌ Playback is not paused on this station.", ephemeral=True)

    async def handle_stop(self, ctx: discord.ApplicationContext):
        """Called by main bot slash command to stop playback and clear queue."""
        self.queue.clear()
        self.current_song = None
        self.loop_mode = False
        if self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused()):
            self.voice_client.stop()
        await ctx.respond(f"⏹️ Stopped **{self.station_name}** and cleared the queue.")


# Global registry mapping channel_id to the running RadioStationBot instance
ACTIVE_RADIO_BOTS: dict[int, RadioStationBot] = {}


def get_radio_bot_by_channel(channel_id: int) -> RadioStationBot | None:
    """Retrieve the active RadioStationBot instance assigned to a Voice Channel."""
    return ACTIVE_RADIO_BOTS.get(channel_id)


def create_radio_bots() -> list[RadioStationBot]:
    """Instantiate bot objects for all stations that have both a token and a VC ID configured in .env."""
    bots = []
    ACTIVE_RADIO_BOTS.clear()
    for station in config.RadioStations.ALL_STATIONS:
        token = station.get("token")
        channel_id = station.get("channel_id")
        if token and channel_id:
            bot = RadioStationBot(station)
            bots.append(bot)
            ACTIVE_RADIO_BOTS[channel_id] = bot
        elif not token:
            log.info(f"Radio station '{station['name']}' has no token configured in .env (skipped).")
        elif not channel_id:
            log.warning(f"Radio station '{station['name']}' has a token but no Voice Channel ID configured in .env (skipped).")
    return bots
