# ============================================================
#  THE ARCHITECT BOT — radio/franklin_records.py
#  Dedicated Anywhere Music Bot — Franklin Records
#  Can join ANY Voice Channel on-demand via /music commands
# ============================================================

import asyncio
import logging
from collections import deque
import discord
from discord.ext import tasks

import config
from radio.audio import extract_song, create_audio_source, Song

log = logging.getLogger("architect.franklin_records")

VINYL_LOGO_URL = "https://images.unsplash.com/photo-1539185441755-769473a23570?w=200&auto=format&fit=crop&q=80"
ESTATE_GOLD = 0xC9A84C


class FranklinRecordsControlView(discord.ui.View):
    """Interactive Button Controls for Franklin Records /music player."""

    def __init__(self, player: "FranklinRecordsPlayer"):
        super().__init__(timeout=None)
        self.player = player

    @discord.ui.button(label="Pause / Resume", style=discord.ButtonStyle.secondary, emoji="⏯️", custom_id="fr_pause_resume")
    async def pause_resume_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.player.is_user_in_same_vc(interaction.user):
            await interaction.response.send_message("❌ You must be inside the same Voice Channel as Franklin Records to use controls.", ephemeral=True)
            return

        vc = self.player.voice_client
        if not vc:
            await interaction.response.send_message("❌ Franklin Records is not connected to voice.", ephemeral=True)
            return

        if vc.is_playing():
            vc.pause()
            await interaction.response.send_message("⏸️ Playback paused.", ephemeral=True)
        elif vc.is_paused():
            vc.resume()
            await interaction.response.send_message("▶️ Playback resumed.", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Nothing is currently playing.", ephemeral=True)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.secondary, emoji="⏭️", custom_id="fr_skip")
    async def skip_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.player.is_user_in_same_vc(interaction.user):
            await interaction.response.send_message("❌ You must be inside the same Voice Channel as Franklin Records.", ephemeral=True)
            return

        vc = self.player.voice_client
        if not vc or not vc.is_playing():
            await interaction.response.send_message("❌ Nothing is currently playing to skip.", ephemeral=True)
            return

        vc.stop()
        await interaction.response.send_message("⏭️ Skipped current track.", ephemeral=True)

    @discord.ui.button(label="Loop Track", style=discord.ButtonStyle.secondary, emoji="🔁", custom_id="fr_loop")
    async def loop_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.player.is_user_in_same_vc(interaction.user):
            await interaction.response.send_message("❌ You must be inside the same Voice Channel as Franklin Records.", ephemeral=True)
            return

        self.player.loop_mode = not self.player.loop_mode
        status = "ENABLED 🔁" if self.player.loop_mode else "DISABLED ➡️"
        await interaction.response.send_message(f"Track loop is now **{status}**.", ephemeral=True)

    @discord.ui.button(label="Queue", style=discord.ButtonStyle.secondary, emoji="📜", custom_id="fr_queue_view")
    async def queue_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        embed = self.player.get_queue_embed()
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Stop", style=discord.ButtonStyle.danger, emoji="⏹️", custom_id="fr_stop")
    async def stop_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not self.player.is_user_in_same_vc(interaction.user):
            await interaction.response.send_message("❌ You must be inside the same Voice Channel as Franklin Records.", ephemeral=True)
            return

        await self.player.stop_and_clear()
        await interaction.response.send_message("⏹️ Playback stopped and queue cleared.", ephemeral=True)


class FranklinRecordsPlayer:
    """Core audio streaming and state manager for Franklin Records."""

    def __init__(self, bot_instance: discord.Bot):
        self.bot: discord.Bot = bot_instance
        self.name: str = "Franklin Records"
        self.colour: int = ESTATE_GOLD
        self.logo_url: str = VINYL_LOGO_URL

        # State
        self.queue: deque[Song] = deque()
        self.current_song: Song | None = None
        self.loop_mode: bool = False
        self.voice_client: discord.VoiceClient | None = None
        self.current_channel: discord.VoiceChannel | None = None
        self.bound_text_channel: discord.VoiceChannel | discord.TextChannel | None = None

        self.next_song_event = asyncio.Event()
        self._voice_lock = asyncio.Lock()
        self._worker_task: asyncio.Task | None = None
        self._idle_disconnect_task: asyncio.Task | None = None

    def is_user_in_same_vc(self, member: discord.Member) -> bool:
        if not self.voice_client or not self.voice_client.channel:
            return False
        return member.voice is not None and member.voice.channel == self.voice_client.channel

    def is_connected(self) -> bool:
        return self.voice_client is not None and self.voice_client.is_connected()

    def is_playing(self) -> bool:
        return self.voice_client is not None and self.voice_client.is_playing()

    async def ensure_voice(self, target_vc: discord.VoiceChannel, text_channel=None) -> bool:
        """Connects or moves to target_vc and self-deafens."""
        # Cannot connect to the 3 allocated 24/7 GTA V radio stations
        reserved_vcs = {
            config.RadioStations.RADIO_LOS_SANTOS["channel_id"],
            config.RadioStations.WEST_COAST_CLASSICS["channel_id"],
            config.RadioStations.NON_STOP_POP_FM["channel_id"],
        }
        if target_vc.id in reserved_vcs:
            log.warning(f"Franklin Records connection rejected: '{target_vc.name}' ({target_vc.id}) is a reserved radio station.")
            return False

        async with self._voice_lock:
            # Resolve target_vc on self.bot (crucial when self.bot is dedicated FranklinRecordsBot)
            bot_vc = self.bot.get_channel(target_vc.id)
            if not bot_vc:
                try:
                    bot_vc = await self.bot.fetch_channel(target_vc.id)
                except Exception:
                    bot_vc = target_vc

            self.current_channel = bot_vc
            self.bound_text_channel = text_channel or bot_vc

            # Already connected to the right channel
            if self.voice_client and self.voice_client.is_connected() and self.voice_client.channel.id == bot_vc.id:
                return True

            # If connected elsewhere, move
            if self.voice_client and self.voice_client.is_connected():
                try:
                    await self.voice_client.move_to(bot_vc)
                    await asyncio.sleep(0.5)
                    guild = bot_vc.guild
                    if guild and guild.me:
                        await guild.change_voice_state(channel=bot_vc, self_mute=False, self_deaf=True)
                    log.info(f"Franklin Records moved to VC '{bot_vc.name}' and self-deafened.")
                    return True
                except Exception as e:
                    log.warning(f"Could not move Franklin Records, reconnecting: {e}")
                    try:
                        await self.voice_client.disconnect(force=True)
                    except Exception:
                        pass
                    self.voice_client = None

            # Connect cleanly
            try:
                self.voice_client = await bot_vc.connect(reconnect=True, timeout=20.0)
                guild = bot_vc.guild
                if guild and guild.me:
                    await guild.change_voice_state(channel=bot_vc, self_mute=False, self_deaf=True)
                log.info(f"Franklin Records connected to VC '{bot_vc.name}' and self-deafened.")
                return True
            except Exception as e:
                log.error(f"Franklin Records failed to connect to VC '{bot_vc.name}': {e}")
                return False

    async def _cancel_idle_disconnect(self):
        if self._idle_disconnect_task and not self._idle_disconnect_task.done():
            self._idle_disconnect_task.cancel()
            self._idle_disconnect_task = None

    async def _start_idle_disconnect(self):
        await self._cancel_idle_disconnect()

        async def _idle_countdown():
            try:
                await asyncio.sleep(300)  # 5 minutes idle timeout
                if not self.is_playing() and len(self.queue) == 0:
                    log.info("Franklin Records: Idle timeout reached (5 mins). Disconnecting.")
                    await self.disconnect()
            except asyncio.CancelledError:
                pass

        self._idle_disconnect_task = asyncio.create_task(_idle_countdown())

    async def _player_worker(self):
        """Continuous background worker that streams tracks from the queue."""
        while True:
            self.next_song_event.clear()

            if self.loop_mode and self.current_song:
                song = self.current_song
            elif self.queue:
                song = self.queue.popleft()
                self.current_song = song
            else:
                self.current_song = None
                await self._start_idle_disconnect()
                # Wait until a new song is queued or task cancelled
                while not self.queue and not (self.loop_mode and self.current_song):
                    await asyncio.sleep(1)
                await self._cancel_idle_disconnect()
                continue

            await self._cancel_idle_disconnect()

            # Ensure voice client is connected
            if not self.voice_client or not self.voice_client.is_connected():
                if self.current_channel:
                    connected = await self.ensure_voice(self.current_channel, self.bound_text_channel)
                    if not connected:
                        await asyncio.sleep(3)
                        continue
                else:
                    break

            try:
                source = create_audio_source(song.stream_url)

                def after_playback(err):
                    if err:
                        log.error(f"Franklin Records playback error: {err}")
                    self.bot.loop.call_soon_threadsafe(self.next_song_event.set)

                self.voice_client.play(source, after=after_playback)
                log.info(f"Franklin Records now playing: '{song.title}' in VC '{self.current_channel.name if self.current_channel else 'VC'}'")

                # Send Now Playing card in VC built-in text chat
                await self._broadcast_now_playing(song)
            except Exception as play_err:
                log.error(f"Franklin Records stream error for '{song.title}': {play_err}")
                self.next_song_event.set()

            await self.next_song_event.wait()

    async def _broadcast_now_playing(self, song: Song):
        if not self.bound_text_channel:
            return
        try:
            embed = self.get_player_embed(song)
            view = FranklinRecordsControlView(self)
            send_ch = self.bot.get_channel(self.bound_text_channel.id) or self.bound_text_channel
            await send_ch.send(embed=embed, view=view)
        except Exception as e:
            log.warning(f"Could not broadcast now playing for Franklin Records: {e}")

    def get_player_embed(self, song: Song) -> discord.Embed:
        embed = discord.Embed(
            title=f"🎙️  {self.name} · Studio Playback",
            description=f"**[{song.title}]({song.url})**",
            colour=self.colour,
        )
        embed.add_field(name="⏱️ Duration", value=song.duration_str, inline=True)
        embed.add_field(name="👤 Requested By", value=song.requester.mention, inline=True)
        loop_status = "🔁 Active" if self.loop_mode else "Off"
        embed.add_field(name="🔁 Loop", value=loop_status, inline=True)
        embed.add_field(name="📜 In Queue", value=f"{len(self.queue)} track(s)", inline=True)
        if self.current_channel:
            embed.add_field(name="🔊 Voice Channel", value=self.current_channel.name, inline=True)

        if song.thumbnail:
            embed.set_thumbnail(url=song.thumbnail)

        embed.set_footer(
            text="The Richmen's Estate · Franklin Records · Premium Anywhere Audio",
            icon_url=self.logo_url
        )
        return embed

    def get_queue_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"📜  Queue · {self.name}",
            colour=self.colour,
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
            lines = []
            for idx, track in enumerate(list(self.queue)[:10], 1):
                lines.append(f"`{idx}.` **[{track.title}]({track.url})** — `{track.duration_str}` (via {track.requester.display_name})")
            if len(self.queue) > 10:
                lines.append(f"*... and {len(self.queue) - 10} more track(s)*")
            embed.add_field(name="Up Next", value="\n".join(lines), inline=False)

        embed.set_footer(text=f"Total: {len(self.queue)} track(s) in queue · {self.name}")
        return embed

    async def handle_play(self, ctx: discord.ApplicationContext, query: str):
        await ctx.defer()
        target_vc = ctx.author.voice.channel

        connected = await self.ensure_voice(target_vc, ctx.channel)
        if not connected:
            await ctx.respond("❌ Failed to connect to your Voice Channel.", ephemeral=True)
            return

        song = await extract_song(query, ctx.author)
        if not song:
            await ctx.respond("❌ Could not find or stream that audio track. Try a different query or link.", ephemeral=True)
            return

        # Start worker if not already running
        if not self._worker_task or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._player_worker())

        if not self.current_song and not (self.voice_client and self.voice_client.is_playing()):
            self.queue.append(song)
            await ctx.respond(
                f"🎶 **Starting Playback on {self.name}:** [{song.title}]({song.url}) (`{song.duration_str}`)"
            )
            self.next_song_event.set()
        else:
            self.queue.append(song)
            position = len(self.queue)
            embed = discord.Embed(
                title=f"➕  Added to {self.name} Queue (Position #{position})",
                description=f"**[{song.title}]({song.url})**",
                colour=self.colour
            )
            embed.add_field(name="⏱️ Duration", value=song.duration_str, inline=True)
            embed.add_field(name="👤 Requested By", value=ctx.author.mention, inline=True)
            if song.thumbnail:
                embed.set_thumbnail(url=song.thumbnail)
            embed.set_footer(text=f"Queue size: {len(self.queue)} | Franklin Records")
            await ctx.respond(embed=embed)

    async def handle_skip(self, ctx: discord.ApplicationContext):
        if self.voice_client and self.voice_client.is_playing():
            self.voice_client.stop()
            await ctx.respond(f"⏭️ Skipped current track on **{self.name}**!")
        else:
            await ctx.respond("❌ Nothing is currently playing.", ephemeral=True)

    async def handle_pause(self, ctx: discord.ApplicationContext):
        if self.voice_client and self.voice_client.is_playing():
            self.voice_client.pause()
            await ctx.respond(f"⏸️ **{self.name}** paused. Use `/music resume` to continue.")
        else:
            await ctx.respond("❌ Nothing is currently playing.", ephemeral=True)

    async def handle_resume(self, ctx: discord.ApplicationContext):
        if self.voice_client and self.voice_client.is_paused():
            self.voice_client.resume()
            await ctx.respond(f"▶️ **{self.name}** playback resumed.")
        else:
            await ctx.respond("❌ Playback is not paused.", ephemeral=True)

    async def handle_loop(self, ctx: discord.ApplicationContext):
        self.loop_mode = not self.loop_mode
        status = "ENABLED 🔁" if self.loop_mode else "DISABLED ➡️"
        await ctx.respond(f"Track loop is now **{status}**.")

    async def stop_and_clear(self):
        self.queue.clear()
        self.current_song = None
        self.loop_mode = False
        if self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused()):
            self.voice_client.stop()

    async def handle_stop(self, ctx: discord.ApplicationContext):
        await self.stop_and_clear()
        await ctx.respond(f"⏹️ Stopped **{self.name}** and cleared the queue.")

    async def disconnect(self):
        await self.stop_and_clear()
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            self._worker_task = None
        await self._cancel_idle_disconnect()

        if self.voice_client and self.voice_client.is_connected():
            try:
                await self.voice_client.disconnect(force=True)
            except Exception:
                pass
        self.voice_client = None
        self.current_channel = None
        self.bound_text_channel = None

    async def handle_leave(self, ctx: discord.ApplicationContext):
        if not self.voice_client or not self.voice_client.is_connected():
            await ctx.respond(f"⚠️ **{self.name}** is not in a Voice Channel.", ephemeral=True)
            return
        vc_name = self.current_channel.name if self.current_channel else "Voice Channel"
        await self.disconnect()
        await ctx.respond(f"👋 **{self.name}** has left **{vc_name}**.")

    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        """Auto-leave if all humans leave the VC."""
        if not self.voice_client or not self.voice_client.is_connected() or not self.current_channel:
            return

        # Check if the update is related to our VC
        if (before.channel and before.channel.id == self.current_channel.id) or (after.channel and after.channel.id == self.current_channel.id):
            humans = sum(1 for m in self.current_channel.members if not m.bot)
            if humans == 0:
                log.info(f"Franklin Records: All humans left VC '{self.current_channel.name}'. Auto-disconnecting.")
                await self.disconnect()


class FranklinRecordsBot(discord.Bot):
    """Dedicated bot instance for Franklin Records when FRANKLIN_RECORDS_TOKEN is configured."""

    def __init__(self, token: str):
        intents = discord.Intents.default()
        intents.voice_states = True
        intents.guilds = True
        intents.message_content = True

        super().__init__(intents=intents, auto_sync_commands=False)
        self.token = token
        self.station_name = "Franklin Records"
        self.player = FranklinRecordsPlayer(self)

    async def on_ready(self):
        log.info(f"🎙️ [Franklin Records] Online as {self.user} (ID: {self.user.id})")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.listening,
                name="anywhere · /music"
            )
        )

    @tasks.loop(seconds=15)
    async def deafen_watchdog(self):
        """Ensure Franklin Records stays self-deafened when inside a VC."""
        if self.player.voice_client and self.player.voice_client.is_connected() and self.player.voice_client.channel:
            guild = self.player.voice_client.channel.guild
            if guild and guild.me and guild.me.voice and not guild.me.voice.self_deaf:
                try:
                    await guild.change_voice_state(channel=self.player.voice_client.channel, self_mute=False, self_deaf=True)
                except Exception:
                    pass


# Global singleton instance holder
_GLOBAL_FRANKLIN_RECORDS_BOT: FranklinRecordsBot | None = None
_GLOBAL_FRANKLIN_RECORDS_PLAYER: FranklinRecordsPlayer | None = None


def get_franklin_records_player(fallback_bot: discord.Bot | None = None) -> FranklinRecordsPlayer:
    """Retrieve the active Franklin Records player."""
    global _GLOBAL_FRANKLIN_RECORDS_BOT, _GLOBAL_FRANKLIN_RECORDS_PLAYER
    if _GLOBAL_FRANKLIN_RECORDS_BOT:
        return _GLOBAL_FRANKLIN_RECORDS_BOT.player
    if not _GLOBAL_FRANKLIN_RECORDS_PLAYER and fallback_bot:
        _GLOBAL_FRANKLIN_RECORDS_PLAYER = FranklinRecordsPlayer(fallback_bot)
    return _GLOBAL_FRANKLIN_RECORDS_PLAYER


def get_franklin_records_bot() -> FranklinRecordsBot | None:
    global _GLOBAL_FRANKLIN_RECORDS_BOT
    return _GLOBAL_FRANKLIN_RECORDS_BOT


def create_franklin_records_bot() -> FranklinRecordsBot | None:
    """Instantiate Franklin Records dedicated bot if token is configured in .env."""
    global _GLOBAL_FRANKLIN_RECORDS_BOT
    token = config.FRANKLIN_RECORDS_TOKEN
    if token:
        bot = FranklinRecordsBot(token)
        _GLOBAL_FRANKLIN_RECORDS_BOT = bot
        return bot
    return None
