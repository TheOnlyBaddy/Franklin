# ============================================================
#  THE ARCHITECT BOT — cogs/music.py
#  Main Bot Music Controller & Dispatcher
#  Directs GTA V Radio Stations (24/7) and Franklin Records (Anywhere VC)
# ============================================================

import asyncio
import logging
from collections import deque
import discord
from discord.ext import commands, tasks

import config
from radio.manager import (
    get_radio_bot_by_channel,
    get_allotted_radio_vcs,
    ALL_RADIO_BOTS,
    ACTIVE_RADIO_BOTS,
    RadioControlView,
)
from radio.audio import extract_song, create_audio_source, refresh_song_stream, Song
from utils.checks import is_staff

log = logging.getLogger("architect")

VINYL_LOGO_URL = config.FRANKLIN_RECORDS_LOGO_URL
ESTATE_GOLD = 0xC9A84C


# ── Franklin Records Interactive Button Controls ──────────────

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


# ── Franklin Records Audio Engine ─────────────────────────────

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
        # Never connect to allotted 24/7 radio VCs
        allotted_vcs = get_allotted_radio_vcs()
        if target_vc.id in allotted_vcs:
            log.warning(f"Franklin Records refused connection to allotted radio VC: {target_vc.name}")
            return False

        async with self._voice_lock:
            # Crucial: Resolve the voice channel object belonging to FranklinRecordsBot instance
            bot_client = self.bot
            target_channel = bot_client.get_channel(target_vc.id)
            if not target_channel or not isinstance(target_channel, discord.VoiceChannel):
                try:
                    target_channel = await bot_client.fetch_channel(target_vc.id)
                except Exception as e:
                    log.warning(f"Franklin Records could not fetch VC {target_vc.id}: {e}")
                    target_channel = target_vc

            self.current_channel = target_channel
            self.bound_text_channel = text_channel or target_channel

            # Already connected to the right channel
            if self.voice_client and self.voice_client.is_connected() and self.voice_client.channel and self.voice_client.channel.id == target_vc.id:
                return True

            # Check if bot_client already has an active voice client in this channel
            for vc in list(bot_client.voice_clients):
                if vc.channel and vc.channel.id == target_vc.id and vc.is_connected():
                    self.voice_client = vc
                    if target_channel.guild:
                        try:
                            await target_channel.guild.change_voice_state(channel=target_channel, self_mute=False, self_deaf=True)
                        except Exception:
                            pass
                    return True
                else:
                    try:
                        await vc.disconnect(force=True)
                    except Exception:
                        pass

            # If connected elsewhere, move
            if self.voice_client and self.voice_client.is_connected():
                try:
                    await self.voice_client.move_to(target_channel)
                    await asyncio.sleep(0.5)
                    if target_channel.guild:
                        await target_channel.guild.change_voice_state(channel=target_channel, self_mute=False, self_deaf=True)
                    log.info(f"Franklin Records moved to VC '{target_channel.name}' and self-deafened.")
                    return True
                except Exception as e:
                    log.warning(f"Could not move Franklin Records, reconnecting: {e}")
                    try:
                        await self.voice_client.disconnect(force=True)
                    except Exception:
                        pass
                    self.voice_client = None

            # Connect cleanly using target_channel on FranklinRecordsBot
            try:
                self.voice_client = await target_channel.connect(reconnect=True, timeout=20.0)
                if target_channel.guild:
                    try:
                        await target_channel.guild.change_voice_state(channel=target_channel, self_mute=False, self_deaf=True)
                    except Exception:
                        pass
                log.info(f"Franklin Records connected to VC '{target_channel.name}' and self-deafened.")
                return True
            except Exception as e:
                err_str = str(e)
                if any(term in err_str for term in ("closing transport", "1232", "1231", "1236", "11004", "getaddrinfo", "Connection reset")):
                    log.info(f"Franklin Records connection paused (network blip); auto-reconnecting...")
                else:
                    log.error(f"Franklin Records failed to connect to VC '{target_channel.name}': {e}")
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
                while not self.queue and not (self.loop_mode and self.current_song):
                    await asyncio.sleep(1)
                await self._cancel_idle_disconnect()
                continue

            await self._cancel_idle_disconnect()

            if self.count_human_listeners() == 0:
                await self.disconnect(reason="empty_vc")
                break

            if not self.voice_client or not self.voice_client.is_connected():
                if self.current_channel:
                    connected = await self.ensure_voice(self.current_channel, self.bound_text_channel)
                    if not connected:
                        await asyncio.sleep(3)
                        continue
                else:
                    break

            # Pre-stop cleanup: halt any current audio before starting a new track
            if self.voice_client.is_playing() or self.voice_client.is_paused():
                self.voice_client.stop()

            # Mutable closure to capture errors from the voice thread callback
            playback_error = [None]

            try:
                song = await refresh_song_stream(song)
                self.current_song = song

                if not song.stream_url:
                    log.warning(f"Franklin Records: No stream URL for '{song.title}', skipping.")
                    continue

                source = create_audio_source(song.stream_url, duration=song.duration)

                def after_playback(err, _pe=playback_error):
                    if err:
                        _pe[0] = err
                        log.warning(f"Franklin Records playback error: {err}")
                    self.bot.loop.call_soon_threadsafe(self.next_song_event.set)

                self.voice_client.play(source, after=after_playback)
                log.info(f"Franklin Records now playing: '{song.title}'")
                await self._broadcast_now_playing(song)

            except Exception as play_err:
                log.error(f"Franklin Records stream error for '{song.title}': {play_err}")
                playback_error[0] = play_err
                self.next_song_event.set()

            await self.next_song_event.wait()

            # Retry logic: re-queue with cleared stream_url for a fresh extraction
            # Skip retry on ClientException (unrecoverable discord voice client errors)
            import discord as _discord
            err = playback_error[0]
            if err and not self.loop_mode:
                if not isinstance(err, _discord.ClientException) and song.retry_count < 1:
                    log.info(f"Franklin Records retrying '{song.title}' (attempt {song.retry_count + 1})...")
                    song.stream_url = ""
                    song.retry_count += 1
                    self.queue.appendleft(song)


    async def _broadcast_now_playing(self, song: Song):
        if not self.bound_text_channel:
            return
        try:
            embed = self.get_player_embed(song)
            view = FranklinRecordsControlView(self)
            await self.bound_text_channel.send(embed=embed, view=view)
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
            embed.set_image(url=song.thumbnail)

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
        # Instant status response (< 50ms) to clear generic "thinking..." immediately
        loading_embed = discord.Embed(
            description=f"🔎 **Searching & tuning track:** `{query}`...",
            colour=self.colour or ESTATE_GOLD
        )
        await ctx.respond(embed=loading_embed)
        target_vc = ctx.author.voice.channel

        connected = await self.ensure_voice(target_vc, ctx.channel)
        if not connected:
            await ctx.interaction.edit_original_response(content="❌ Failed to connect to your Voice Channel.", embed=None)
            return

        song = await extract_song(query, ctx.author)
        if not song:
            await ctx.interaction.edit_original_response(content="❌ Could not find or stream that audio track. Try a different query or link.", embed=None)
            return

        # Start worker if not already running
        if not self._worker_task or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._player_worker())

        if not self.current_song and not (self.voice_client and self.voice_client.is_playing()):
            self.queue.append(song)
            start_text = f"🎶 **Starting Playback on {self.name}:**\n[{song.title}]({song.url}) (`{song.duration_str}`)"
            await ctx.interaction.edit_original_response(content=start_text, embed=None)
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
                embed.set_image(url=song.thumbnail)
            embed.set_footer(text=f"Queue size: {len(self.queue)} | Franklin Records")
            await ctx.interaction.edit_original_response(content=None, embed=embed)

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

    async def disconnect(self, reason: str = "manual"):
        stopped_song = self.current_song
        cleared_count = len(self.queue)
        was_active = bool(stopped_song or cleared_count > 0 or (self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused())))
        target_text_channel = self.bound_text_channel
        vc_name = self.current_channel.name if self.current_channel else "Voice Channel"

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

        if was_active and reason == "empty_vc" and target_text_channel:
            try:
                embed = discord.Embed(
                    title=f"⏹️  Playback Stopped · {self.name}",
                    description=(
                        f"**No listeners remaining in {vc_name}.**\n"
                        f"Playback was stopped, the queue was cleared, and {self.name} has disconnected.\n\n"
                        f"🎙️ *Join a voice channel and run `/music play <song>` in <#{config.Channels.MUSIC_COMMANDS}> anytime to play music!*"
                    ),
                    colour=self.colour
                )
                if stopped_song:
                    embed.add_field(
                        name="⏹️ Stopped Song",
                        value=f"[{stopped_song.title}]({stopped_song.url}) (`{stopped_song.duration_str}`)",
                        inline=False
                    )
                if cleared_count > 0:
                    embed.add_field(
                        name="🗑️ Queue Cleared",
                        value=f"Removed **{cleared_count}** upcoming track(s) from queue.",
                        inline=False
                    )
                embed.set_footer(
                    text="The Richmen's Estate · Franklin Records · Premium Anywhere Audio",
                    icon_url=self.logo_url
                )
                await target_text_channel.send(embed=embed)
            except Exception as e:
                log.warning(f"Could not send Franklin Records empty VC notification: {e}")

    async def handle_leave(self, ctx: discord.ApplicationContext):
        if not self.voice_client or not self.voice_client.is_connected():
            await ctx.respond(f"⚠️ **{self.name}** is not in a Voice Channel.", ephemeral=True)
            return
        vc_name = self.current_channel.name if self.current_channel else "Voice Channel"
        await self.disconnect(reason="manual")
        await ctx.respond(f"👋 **{self.name}** has left **{vc_name}**.", ephemeral=True)

    def count_human_listeners(self, leaving_member_id: int | None = None) -> int:
        """Count human (non-bot) members currently inside Franklin Records' active VC."""
        if not self.current_channel:
            return 0
        channel = self.bot.get_channel(self.current_channel.id) or self.current_channel
        members = getattr(channel, "members", [])
        count = 0
        for m in members:
            if m.bot:
                continue
            if leaving_member_id and m.id == leaving_member_id:
                continue
            if m.voice is None or (m.voice.channel and m.voice.channel.id == self.current_channel.id):
                count += 1
        return count

    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        """Auto-leave and stop playback immediately if all humans leave the VC."""
        if not self.voice_client or not self.voice_client.is_connected() or not self.current_channel:
            return

        # Check if the update is related to our VC
        was_in_ch = before.channel and before.channel.id == self.current_channel.id
        is_in_ch = after.channel and after.channel.id == self.current_channel.id

        if not was_in_ch and not is_in_ch:
            return

        if was_in_ch and not is_in_ch:
            if self.count_human_listeners(leaving_member_id=member.id) == 0:
                log.info(f"Franklin Records: All humans left VC '{self.current_channel.name}'. Auto-stopping and disconnecting.")
                await self.disconnect(reason="empty_vc")


# ── Franklin Records Dedicated Bot Class ──────────────────────

class FranklinRecordsBot(discord.Bot):
    """Dedicated bot instance for Franklin Records when FRANKLIN_RECORDS_TOKEN is configured."""

    def __init__(self, token: str):
        intents = discord.Intents.default()
        intents.members = True
        intents.voice_states = True
        intents.guilds = True
        intents.message_content = True

        super().__init__(intents=intents, auto_sync_commands=False)
        self.token = token
        self.station_name = "Franklin Records"
        self.player = FranklinRecordsPlayer(self)

    async def on_ready(self):
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.listening,
                name="anywhere · /music"
            )
        )
        await asyncio.sleep(1.2)
        log.info("  🎙️  Audio Studio   : Franklin Records ── Ready for /music anywhere")

    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        """Direct listener for voice state events on dedicated Franklin Records bot."""
        if self.player:
            await self.player.on_voice_state_update(member, before, after)

    @tasks.loop(seconds=15)
    async def deafen_watchdog(self):
        """Ensure Franklin Records stays self-deafened and disconnects if VC is empty."""
        if not self.is_ready() or self.is_closed():
            return
        if self.player.voice_client and self.player.voice_client.is_connected() and self.player.voice_client.channel:
            guild = self.player.voice_client.channel.guild
            if guild and guild.me and guild.me.voice and not guild.me.voice.self_deaf:
                try:
                    await guild.change_voice_state(channel=self.player.voice_client.channel, self_mute=False, self_deaf=True)
                except Exception:
                    pass

            # Failsafe: Disconnect if VC is empty of humans
            if self.player.count_human_listeners() == 0:
                log.info("Franklin Records: Watchdog detected empty VC. Disconnecting.")
                await self.player.disconnect(reason="empty_vc")

    async def close(self):
        """Cleanly cancel loops and disconnect when shutting down."""
        if self.deafen_watchdog.is_running():
            self.deafen_watchdog.cancel()
        if self.player:
            await self.player.disconnect()
        await super().close()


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


def build_music_commands_info_embed() -> discord.Embed:
    """Build the official gold-embellished music directory guide for #music-commands-info as 1 cohesive embed."""
    embed = discord.Embed(
        title="🎵  THE RICHMEN'S MUSIC & AUDIO NETWORK  🎵",
        description=(
            "Welcome to **The Richmen's Estate Audio Network**! 🔊\n"
            "We provide two distinct music systems tailored for our estate:\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "### 🎙️ 1. FRANKLIN RECORDS — ANYWHERE MUSIC BOT\n"
            "*High-fidelity on-demand audio that can join any general voice channel on the estate.*\n\n"
            f"📍 **Command Channel:** <#{config.Channels.MUSIC_COMMANDS}>\n"
            f"*(All Franklin Records commands must be run in <#{config.Channels.MUSIC_COMMANDS}>)*\n\n"
            "**Commands:**\n"
            "• `/music` or `/records` — Summon Franklin Records to your current Voice Channel (defaults to join)\n"
            "• `/music song:<song>` — Stream tracks directly (YouTube, SoundCloud, URLs)\n"
            "• `/music action:<choice>` — Control playback (`pause`, `resume`, `skip`, `stop`, `queue`, `nowplaying`, `loop`, `leave`)\n\n"
            "💡 **How to Listen:** Connect to any general VC, head to `#music-commands` (or that VC's chat), and run `/music song:<query>`!\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "### 📻 2. GTA V 24/7 RADIO STATIONS\n"
            "Three dedicated, non-stop radio stations streaming 24 hours a day in reserved lounges!\n\n"
            "📍 **Designated Radio Lounges:**\n"
            f"• <#{config.RadioStations.RADIO_LOS_SANTOS['channel_id']}> — **Radio Los Santos (106.1 FM)**\n"
            f"• <#{config.RadioStations.WEST_COAST_CLASSICS['channel_id']}> — **West Coast Classics (95.6 FM)**\n"
            f"• <#{config.RadioStations.NON_STOP_POP_FM['channel_id']}> — **Non-Stop-Pop FM (100.7 FM)**\n\n"
            "📍 **How to Control Radio Stations:**\n"
            "1. Connect inside one of the 3 radio Voice Channels above.\n"
            "2. Click the **speech bubble icon** on the Voice Channel to open its built-in text chat.\n"
            "3. Use `/play song:<query>` directly inside that VC chat to add songs to the radio queue.\n"
            "4. Use `/play action:<choice>` (`pause`, `resume`, `skip`, `stop`, `queue`, `nowplaying`) to control playback.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "### 🎤 3. VOICE CHANNEL TEXT-TO-SPEECH (Franklin TTS)\n"
            "• Connect to any Voice Channel, click its speech bubble icon, and run `/tts`!\n"
            "• Messages sent in that VC chat are read aloud in HD natural AI voice.\n"
            "• Set your preferred voice anytime: `/tts language:<name>` (35+ voices).\n"
            "• Disconnect Franklin anytime with `/leave`, `/tts leave`, `/music leave`, or `/records leave`."
        ),
        colour=ESTATE_GOLD
    )
    embed.set_footer(text="The Richmen's Estate · Audio Network Guide", icon_url=VINYL_LOGO_URL)
    return embed


def build_music_commands_info_embeds() -> list[discord.Embed]:
    """Compatibility wrapper returning a list with the single combined embed."""
    return [build_music_commands_info_embed()]


# ── Music Controller Cog ──────────────────────────────────────

class MusicCog(commands.Cog):
    """Main bot controller for GTA V 24/7 Radio Stations and Franklin Records anywhere music bot."""

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    def _get_target_station(self, ctx: discord.ApplicationContext):
        """Find the radio bot corresponding to this Voice Channel's built-in chat or author's VC."""
        vc_channel = None
        if isinstance(ctx.channel, discord.VoiceChannel) or getattr(ctx.channel, "type", None) == discord.ChannelType.voice:
            vc_channel = ctx.channel
        elif ctx.author and ctx.author.voice and ctx.author.voice.channel:
            vc_channel = ctx.author.voice.channel

        if not vc_channel:
            return None

        # 1. Try ID lookup
        target_bot = get_radio_bot_by_channel(vc_channel.id)
        if target_bot:
            return target_bot

        # 2. Fallback: Fuzzy name match against station vc_search or station name
        ch_name_clean = config._clean_name(vc_channel.name)
        for bot in ALL_RADIO_BOTS:
            search_terms = bot.station_config.get("vc_search", [bot.station_name])
            for term in search_terms:
                term_clean = config._clean_name(term)
                if term_clean == ch_name_clean or term_clean in ch_name_clean or ch_name_clean in term_clean:
                    # Found match! Bind channel_id dynamically
                    bot.channel_id = vc_channel.id
                    bot.station_config["channel_id"] = vc_channel.id
                    for st in config.RadioStations.ALL_STATIONS:
                        if st["id"] == bot.station_id:
                            st["channel_id"] = vc_channel.id
                    ACTIVE_RADIO_BOTS[vc_channel.id] = bot
                    log.info(f"📻 [RADIO] Dynamic voice channel binding: Paired {bot.station_name} with voice channel #{vc_channel.name} ({vc_channel.id})")
                    return bot

        return None

    def _get_franklin_player(self):
        """Get the active Franklin Records audio engine."""
        return get_franklin_records_player(self.bot)

    async def _verify_music_channel(self, ctx: discord.ApplicationContext) -> bool:
        """Enforce that /music commands are run inside #music-commands or within an allowed Voice Channel chat."""
        music_ch_id = config.Channels.MUSIC_COMMANDS

        is_vc_chat = isinstance(ctx.channel, discord.VoiceChannel) or getattr(ctx.channel, "type", None) == discord.ChannelType.voice
        is_music_cmd_ch = (music_ch_id and ctx.channel.id == music_ch_id) or ("music-commands" in getattr(ctx.channel, "name", "").lower()) or ("the-deck" in getattr(ctx.channel, "name", "").lower())

        if not is_music_cmd_ch and not is_vc_chat:
            ctx.action_denied = True
            log.warning(f"🚫 [BLOCKED] /{getattr(ctx.command, 'qualified_name', ctx.command)} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Restricted to #the-deck or VC chat")
            await ctx.respond(
                "❌ **Command Restricted!**\n"
                f"Franklin Records `/music` commands can be executed in <#{music_ch_id}> or inside your Voice Channel's built-in chat!\n"
                f"• Connect to your Voice Channel, then use commands in <#{music_ch_id}> or this VC's chat.",
                ephemeral=True
            )
            return False

        # Author must be connected to a Voice Channel
        if not ctx.author.voice or not ctx.author.voice.channel:
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /{getattr(ctx.command, 'qualified_name', ctx.command)} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — User not connected to any voice channel")
            await ctx.respond(
                "❌ You must be connected to a Voice Channel for Franklin Records to join!",
                ephemeral=True
            )
            return False

        # Cannot be one of the 3 allotted 24/7 GTA V radio stations!
        target_vc = ctx.author.voice.channel
        allotted_vcs = get_allotted_radio_vcs()
        if target_vc.id in allotted_vcs or get_radio_bot_by_channel(target_vc.id) is not None:
            station_name = allotted_vcs.get(target_vc.id, "GTA V Radio")
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /{getattr(ctx.command, 'qualified_name', ctx.command)} by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Channel is permanently reserved for {station_name}")
            await ctx.respond(
                f"❌ **Reserved Radio Channel!**\n"
                f"Franklin Records cannot join **{target_vc.name}** because it is permanently reserved for **{station_name}**.\n"
                f"• Connect to **{target_vc.name}** and use `/play` in its voice chat to stream music on that station!",
                ephemeral=True
            )
            return False

        return True

    # ── GTA V 24/7 Radio Station Commands (/play & /radio) ────────────

    @discord.slash_command(
        name="play",
        description="The Music Locker — 24/7 GTA V Radio Stations player & station controls.",
    )
    async def play_cmd(
        self,
        ctx: discord.ApplicationContext,
        song: discord.Option(
            str,
            "Song title or URL (YouTube/SoundCloud) to stream on this 24/7 Radio Station",
            required=False,
            default=None,
        ) = None,
        action: discord.Option(
            str,
            "Action to perform on this radio station (defaults to play)",
            choices=[
                "play",
                "pause",
                "resume",
                "skip",
                "stop",
                "queue",
                "nowplaying",
            ],
            required=False,
            default="play",
        ) = "play",
    ) -> None:
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /play by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Not in a designated 24/7 radio station voice channel")
            await ctx.respond(
                "❌ **Wrong Radio Station Channel!**\n"
                "The `/play` command is for designated 24/7 Radio Voice Channels:\n"
                f"• <#{config.RadioStations.RADIO_LOS_SANTOS['channel_id']}> (Radio Los Santos)\n"
                f"• <#{config.RadioStations.WEST_COAST_CLASSICS['channel_id']}> (West Coast Classics)\n"
                f"• <#{config.RadioStations.NON_STOP_POP_FM['channel_id']}> (Non-Stop-Pop FM)\n\n"
                "💡 **To play music in ANY other voice channel**, use `/music` or `/records` with **Franklin Records**!",
                ephemeral=True
            )
            return

        if not target_bot.is_in_assigned_vc(ctx.author):
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /play by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Must be connected inside {target_bot.station_name}")
            await ctx.respond(
                f"❌ You must be connected inside **{target_bot.station_name}** (<#{target_bot.channel_id}>) to use station controls!",
                ephemeral=True
            )
            return

        log.info(f"✅ [ACTION] /play ({action}) by @{ctx.author} on {target_bot.station_name}")

        if action == "play":
            if not song:
                if target_bot.current_song:
                    embed = target_bot.get_player_embed(target_bot.current_song)
                    view = RadioControlView(target_bot)
                    await ctx.respond(embed=embed, view=view)
                else:
                    await ctx.respond(
                        f"📻 Nothing is currently playing on **{target_bot.station_name}**.\n"
                        f"• Use `/play song:<query>` to queue a track!",
                        ephemeral=True
                    )
                return
            await target_bot.handle_play(ctx, song)
        elif action == "pause":
            await target_bot.handle_pause(ctx)
        elif action == "resume":
            await target_bot.handle_resume(ctx)
        elif action == "skip":
            await target_bot.handle_skip(ctx)
        elif action == "stop":
            await target_bot.handle_stop(ctx)
        elif action == "queue":
            embed = target_bot.get_queue_embed()
            await ctx.respond(embed=embed)
        elif action == "nowplaying":
            if not target_bot.current_song:
                await ctx.respond(f"📻 Nothing is currently playing on **{target_bot.station_name}**. Use `/play song:<title>` to tune in!", ephemeral=True)
                return
            embed = target_bot.get_player_embed(target_bot.current_song)
            view = RadioControlView(target_bot)
            await ctx.respond(embed=embed, view=view)
        else:
            await target_bot.handle_play(ctx, song)

    @discord.slash_command(
        name="radio",
        description="The Music Locker — 24/7 GTA V Radio Stations player & station controls.",
    )
    async def radio_cmd(
        self,
        ctx: discord.ApplicationContext,
        song: discord.Option(
            str,
            "Song title or URL to stream on this 24/7 Radio Station",
            required=False,
            default=None,
        ) = None,
        action: discord.Option(
            str,
            "Action to perform on this radio station (defaults to play)",
            choices=[
                "play",
                "pause",
                "resume",
                "skip",
                "stop",
                "queue",
                "nowplaying",
            ],
            required=False,
            default="play",
        ) = "play",
    ) -> None:
        await self.play_cmd(ctx, song=song, action=action)

    # ── GTA V 24/7 Radio Station Underlying Functions ──────────────────

    async def play(
        self,
        ctx: discord.ApplicationContext,
        song: str = None
    ):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond(
                "❌ **Wrong Radio Station Channel!**\n"
                "The `/play` command is for designated 24/7 Radio Voice Channels:\n"
                f"• <#{config.RadioStations.RADIO_LOS_SANTOS['channel_id']}> (Radio Los Santos)\n"
                f"• <#{config.RadioStations.WEST_COAST_CLASSICS['channel_id']}> (West Coast Classics)\n"
                f"• <#{config.RadioStations.NON_STOP_POP_FM['channel_id']}> (Non-Stop-Pop FM)\n\n"
                "💡 **To play music in ANY other voice channel**, use `/music play` with **Franklin Records**!",
                ephemeral=True
            )
            return

        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(
                f"❌ You must be connected inside **{target_bot.station_name}** (<#{target_bot.channel_id}>) to play music!",
                ephemeral=True
            )
            return

        await target_bot.handle_play(ctx, song)

    async def skip(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music skip` for Franklin Records.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}** to skip.", ephemeral=True)
            return

        await target_bot.handle_skip(ctx)

    async def pause(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music pause` for Franklin Records.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_pause(ctx)

    async def resume(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music resume` for Franklin Records.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_resume(ctx)

    async def stop(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music stop` for Franklin Records.", ephemeral=True)
            return
        if not target_bot.is_in_assigned_vc(ctx.author):
            await ctx.respond(f"❌ You must be connected inside **{target_bot.station_name}**.", ephemeral=True)
            return

        await target_bot.handle_stop(ctx)

    async def queue(self, ctx: discord.ApplicationContext):
        target_bot = self._get_target_station(ctx)
        if not target_bot:
            await ctx.respond("❌ This command only works inside a Radio Voice Channel's built-in text chat. Use `/music queue` for Franklin Records.", ephemeral=True)
            return

        embed = target_bot.get_queue_embed()
        await ctx.respond(embed=embed)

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

    # ── Franklin Records Slash Commands (/music & /records) ───────────

    music = discord.SlashCommandGroup("music", "Franklin Records — High-Fidelity Music in any Voice Channel.")

    @music.command(name="join", description="Summon Franklin Records to join your Voice Channel.")
    async def music_cmd_join(self, ctx: discord.ApplicationContext):
        log.info(f"✅ [ACTION] /music join by @{ctx.author}")
        await self.music_join(ctx)

    @music.command(name="leave", description="Disconnect Franklin Records from the Voice Channel.")
    async def music_cmd_leave(self, ctx: discord.ApplicationContext):
        log.info(f"✅ [ACTION] /music leave by @{ctx.author}")
        await self.music_leave(ctx)

    @music.command(name="play", description="Play or stream a song from YouTube/SoundCloud.")
    async def music_cmd_play(
        self,
        ctx: discord.ApplicationContext,
        song: discord.Option(str, "Song title or URL to stream", required=True),
    ):
        log.info(f"✅ [ACTION] /music play by @{ctx.author}: {song}")
        await self.music_play(ctx, song=song)

    @music.command(name="pause", description="Pause current playback.")
    async def music_cmd_pause(self, ctx: discord.ApplicationContext):
        await self.music_pause(ctx)

    @music.command(name="resume", description="Resume current playback.")
    async def music_cmd_resume(self, ctx: discord.ApplicationContext):
        await self.music_resume(ctx)

    @music.command(name="skip", description="Skip current playing track.")
    async def music_cmd_skip(self, ctx: discord.ApplicationContext):
        await self.music_skip(ctx)

    @music.command(name="stop", description="Stop playback and clear music queue.")
    async def music_cmd_stop(self, ctx: discord.ApplicationContext):
        await self.music_stop(ctx)

    @music.command(name="queue", description="View current track queue.")
    async def music_cmd_queue(self, ctx: discord.ApplicationContext):
        await self.music_queue(ctx)

    @music.command(name="nowplaying", description="View currently playing track.")
    async def music_cmd_nowplaying(self, ctx: discord.ApplicationContext):
        await self.music_nowplaying(ctx)

    @music.command(name="loop", description="Toggle loop mode.")
    async def music_cmd_loop(self, ctx: discord.ApplicationContext):
        await self.music_loop(ctx)

    # ── Franklin Records Shortcut Group (/records) ────────────────────

    records = discord.SlashCommandGroup("records", "Franklin Records shortcuts.")

    @records.command(name="join", description="Summon Franklin Records to join your Voice Channel.")
    async def records_cmd_join(self, ctx: discord.ApplicationContext):
        log.info(f"✅ [ACTION] /records join by @{ctx.author}")
        await self.music_join(ctx)

    @records.command(name="leave", description="Disconnect Franklin Records from the Voice Channel.")
    async def records_cmd_leave(self, ctx: discord.ApplicationContext):
        log.info(f"✅ [ACTION] /records leave by @{ctx.author}")
        await self.music_leave(ctx)

    @records.command(name="play", description="Play or stream a song from YouTube/SoundCloud.")
    async def records_cmd_play(
        self,
        ctx: discord.ApplicationContext,
        song: discord.Option(str, "Song title or URL to stream", required=True),
    ):
        log.info(f"✅ [ACTION] /records play by @{ctx.author}: {song}")
        await self.music_play(ctx, song=song)

    @records.command(name="pause", description="Pause current playback.")
    async def records_cmd_pause(self, ctx: discord.ApplicationContext):
        await self.music_pause(ctx)

    @records.command(name="resume", description="Resume current playback.")
    async def records_cmd_resume(self, ctx: discord.ApplicationContext):
        await self.music_resume(ctx)

    @records.command(name="skip", description="Skip current playing track.")
    async def records_cmd_skip(self, ctx: discord.ApplicationContext):
        await self.music_skip(ctx)

    @records.command(name="stop", description="Stop playback and clear music queue.")
    async def records_cmd_stop(self, ctx: discord.ApplicationContext):
        await self.music_stop(ctx)

    @records.command(name="queue", description="View current track queue.")
    async def records_cmd_queue(self, ctx: discord.ApplicationContext):
        await self.music_queue(ctx)

    @records.command(name="nowplaying", description="View currently playing track.")
    async def records_cmd_nowplaying(self, ctx: discord.ApplicationContext):
        await self.music_nowplaying(ctx)

    @records.command(name="loop", description="Toggle loop mode.")
    async def records_cmd_loop(self, ctx: discord.ApplicationContext):
        await self.music_loop(ctx)

    # ── Franklin Records Underlying Functions ─────────────────────────

    async def music_join(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        loading_embed = discord.Embed(
            description="🎙️ **Summoning Franklin Records to your Voice Channel...**",
            colour=ESTATE_GOLD
        )
        await ctx.respond(embed=loading_embed, ephemeral=True)
        target_vc = ctx.author.voice.channel
        connected = await player.ensure_voice(target_vc, ctx.channel)
        if connected:
            chat_label = " *(Built-in VC Chat)*" if ctx.channel.id == target_vc.id else ""
            embed = discord.Embed(
                title="🎙️  Franklin Records Connected",
                description=(
                    f"**Franklin Records** has joined <#{target_vc.id}> and is self-deafened! 🎧\n\n"
                    f"**Bound Text Chat:** <#{ctx.channel.id}>{chat_label}\n"
                    f"**Requested By:** {ctx.author.mention}\n\n"
                    "• Use `/music play <query>` here to stream tracks\n"
                    "• Use `/music leave` to disconnect"
                ),
                colour=ESTATE_GOLD
            )
            embed.set_footer(text="Franklin Records · The Richmen's Estate")
            await ctx.interaction.edit_original_response(embed=embed)
        else:
            await ctx.interaction.edit_original_response(content="❌ Franklin Records failed to connect to your Voice Channel.", embed=None)

    async def record_join_cmd(self, ctx: discord.ApplicationContext):
        """Top-level shortcut to summon Franklin Records."""
        await self.music_join(ctx)

    async def records_join_cmd(self, ctx: discord.ApplicationContext):
        """Top-level shortcut to summon Franklin Records."""
        await self.music_join(ctx)

    async def music_play(
        self,
        ctx: discord.ApplicationContext,
        song: str = None
    ):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_play(ctx, song)

    async def music_pause(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_pause(ctx)

    async def music_resume(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_resume(ctx)

    async def music_skip(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_skip(ctx)

    async def music_stop(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_stop(ctx)

    async def music_queue(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        embed = player.get_queue_embed()
        await ctx.respond(embed=embed)

    async def music_nowplaying(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        if not player.current_song:
            await ctx.respond("🎙️ Nothing is currently playing on **Franklin Records**. Use `/music play` to start playing!", ephemeral=True)
            return

        embed = player.get_player_embed(player.current_song)
        view = FranklinRecordsControlView(player)
        await ctx.respond(embed=embed, view=view)

    async def music_loop(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_loop(ctx)

    async def music_leave(self, ctx: discord.ApplicationContext):
        if not await self._verify_music_channel(ctx):
            return
        player = self._get_franklin_player()
        await player.handle_leave(ctx)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        """Auto-stop/leave when VC is empty for Franklin Records and Radio Stations."""
        if member.guild.id != config.GUILD_ID:
            return
        player = self._get_franklin_player()
        if player:
            await player.on_voice_state_update(member, before, after)

        try:
            from radio.manager import ACTIVE_RADIO_BOTS
            for ch_id, r_bot in ACTIVE_RADIO_BOTS.items():
                was_in_ch = before.channel and before.channel.id == ch_id
                is_in_ch = after.channel and after.channel.id == ch_id
                if was_in_ch or is_in_ch:
                    await r_bot.on_voice_state_update(member, before, after)
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        """
        Backup Music Bot Suppressor & Failsafe Controller.
        Suppresses external music bot commands (FredBoat, Jockie) while Franklin
        audio is operational. If Franklin's audio engine is down, allows them as a failsafe.
        """
        if not message.guild or message.guild.id != config.GUILD_ID:
            return

        # Dynamically detect third-party backup music bots by name
        author_name = f"{message.author.name} {message.author.display_name}".lower()
        is_backup_music_bot = message.author.bot and any(
            b in author_name for b in ("fredboat", "jockie", "rythm", "groovy", "hydra", "music bot", "pancake")
        )
        BACKUP_PREFIXES = (";;", "m!", "m2!", "m3!", "m4!", "!play", "-play")

        # 1. Check if Franklin / Radio audio engine is operational
        player = self._get_franklin_player()
        is_franklin_healthy = player is not None

        # While Franklin is healthy, suppress external backup bots
        if is_franklin_healthy:
            # A) Auto-delete responses from backup music bots to keep chat 100% clean
            if is_backup_music_bot:
                try:
                    await message.delete()
                    log.info(f"🧹 Suppressed backup music bot response from {message.author.name} in #{message.channel.name}")
                except Exception:
                    pass
                return

            # B) Auto-delete member messages attempting to trigger backup bots (admins exempt for testing)
            if not message.author.bot and not getattr(message.author.guild_permissions, "administrator", False):
                content = message.content.strip().lower()
                if any(content.startswith(p) for p in BACKUP_PREFIXES):
                    try:
                        await message.delete()
                        await message.channel.send(
                            f"🎧 {message.author.mention} Please use Franklin's **`/play`** or **`/music`**! "
                            f"External music bots are reserved as an emergency backup.",
                            delete_after=6
                        )
                        log.info(f"🧹 Suppressed backup music command '{content[:25]}' from @{message.author} in #{message.channel.name}")
                    except Exception:
                        pass


def setup(bot: discord.Bot):
    bot.add_cog(MusicCog(bot))
