# ============================================================
#  THE ARCHITECT BOT — radio/manager.py
#  Dedicated 24/7 GTA V Radio Station Bot Engine
#  One instance per station, locked to its assigned Voice Channel
# ============================================================

import asyncio
import logging
import os
from collections import deque
import discord
from utils import error_codes as codes, errors
from discord.ext import commands, tasks

import config
from radio.audio import extract_songs, prefetch_next, create_audio_source, refresh_song_stream, Song, describe_voice_transport

log = logging.getLogger("architect")

# Read proxy setting — same env var used by main.py
_DISCORD_PROXY = os.getenv("DISCORD_PROXY", "").strip() or None


async def delete_old_cards(newest: discord.Message) -> None:
    """Delete this bot's earlier player cards and stop notices, so only the newest stays.

    Reads the channel instead of remembering message IDs, so cards from before a restart go too.
    """
    try:
        async for msg in newest.channel.history(limit=30, before=newest):
            if msg.author.id != newest.author.id:
                continue
            buttons = [getattr(c, "custom_id", None) or "" for row in msg.components for c in getattr(row, "children", [])]
            is_player = any(b in ("radio_skip", "fr_skip") for b in buttons)
            if is_player or any("Playback Stopped" in (e.title or "") for e in msg.embeds):
                await msg.delete()
    except discord.HTTPException as e:
        log.warning(f"  📻  Radio Network  : Could not remove old player cards — {e}")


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
            await interaction.response.send_message(errors.report("Radio           : A button was pressed without a voice connection", code=codes.NOT_IN_VOICE).text, ephemeral=True)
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

        if not self.bot.skip():
            await interaction.response.send_message("❌ Nothing is currently playing to skip.", ephemeral=True)
            return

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
        intents.members = True
        intents.voice_states = True
        intents.guilds = True
        intents.message_content = True

        super().__init__(
            intents=intents,
            auto_sync_commands=False,
            proxy=_DISCORD_PROXY,  # Route all Discord REST API + WS through proxy if configured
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
        self._voice_connect_lock = asyncio.Lock()
        # Consecutive ensure_voice_connection() failures. A station that can never
        # reach voice used to log an identical INFO "reconnecting..." line every
        # ~43s forever, which reads like a transient blip and hid a total outage
        # for days. After a few strikes we escalate and say what actually failed.
        self._voice_fail_streak: int = 0

    def is_in_assigned_vc(self, member: discord.Member) -> bool:
        """Check if a member is physically connected to this radio's assigned Voice Channel."""
        return member.voice is not None and member.voice.channel is not None and member.voice.channel.id == self.channel_id

    async def on_ready(self):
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
        """Connect or reconnect to the assigned voice channel 24/7 with concurrency lock."""
        if self.is_closed() or not self.is_ready():
            return

        if self._voice_connect_lock.locked():
            return

        async with self._voice_connect_lock:
            # Resolve voice channel ID if missing or 0
            if not self.channel_id or self.channel_id == 0:
                for st in config.RadioStations.ALL_STATIONS:
                    if st["id"] == self.station_id and st.get("channel_id"):
                        self.channel_id = st["channel_id"]
                        ACTIVE_RADIO_BOTS[self.channel_id] = self
                        break

                if not self.channel_id or self.channel_id == 0:
                    guild = self.get_guild(config.GUILD_ID) or (self.guilds[0] if self.guilds else None)
                    if guild:
                        search_terms = self.station_config.get("vc_search", [self.station_name])
                        for term in search_terms:
                            clean_term = config._clean_name(term)
                            for vc in guild.voice_channels:
                                clean_vc = config._clean_name(vc.name)
                                if clean_term == clean_vc or clean_term in clean_vc or clean_vc in clean_term:
                                    self.channel_id = vc.id
                                    self.station_config["channel_id"] = vc.id
                                    ACTIVE_RADIO_BOTS[vc.id] = self
                                    break
                            if self.channel_id:
                                break

            if not self.channel_id or self.channel_id == 0:
                return

            # Re-check if already connected
            if self.voice_client and self.voice_client.is_connected() and self.voice_client.channel and self.voice_client.channel.id == self.channel_id:
                return

            channel = self.get_channel(self.channel_id)
            if not channel or not isinstance(channel, discord.VoiceChannel):
                try:
                    channel = await self.fetch_channel(self.channel_id)
                except Exception as e:
                    log.warning(f"[{self.station_name}] Could not find Voice Channel {self.channel_id}: {e}")
                    return

            # Check existing voice clients
            for vc in list(self.voice_clients):
                if vc.channel and vc.channel.id == self.channel_id and vc.is_connected():
                    self.voice_client = vc
                    if channel.guild:
                        try:
                            await channel.guild.change_voice_state(channel=channel, self_mute=False, self_deaf=True)
                        except Exception:
                            pass
                    return
                else:
                    # Clean up disconnected or stale client before reconnecting
                    try:
                        await vc.disconnect(force=True)
                    except Exception:
                        pass

            try:
                self.voice_client = await channel.connect(reconnect=True, timeout=20.0)
                # Deafen radio bot in voice channel to save bandwidth and prevent audio capture
                if channel.guild:
                    try:
                        await channel.guild.change_voice_state(channel=channel, self_mute=False, self_deaf=True)
                    except Exception as deaf_err:
                        log.warning(f"  📻  Radio Network  : [{self.station_name}] Could not self-deafen — {deaf_err}")
                log.info(f"  📻  Radio Network  : {self.station_name} joined #{channel.name}")
                self._voice_fail_streak = 0
            except (asyncio.TimeoutError, discord.errors.ConnectionClosed) as e:
                self._voice_fail_streak += 1
                detail = f"{type(e).__name__}: {e}".strip().rstrip(':')
                if self._voice_fail_streak >= 3:
                    log.error(
                        f"  ❌  Radio Network  : [{self.station_name}] CANNOT REACH VOICE — "
                        f"{self._voice_fail_streak} consecutive failures joining #{channel.name} ({detail}). "
                        f"This station has been silent since the last success; it is not a passing blip. "
                        f"Set VOICE_DEBUG=true to log the full handshake.",
                        extra={"code": codes.VOICE_FAILED},
                    )
                else:
                    log.warning(
                        f"  ⚠️  Radio Network  : [{self.station_name}] Voice connect failed "
                        f"(attempt {self._voice_fail_streak}) — {detail}; retrying..."
                    )
            except discord.ClientException as e:
                if "already connected" in str(e).lower():
                    self.voice_client = channel.guild.voice_client
                    if channel.guild:
                        try:
                            await channel.guild.change_voice_state(channel=channel, self_mute=False, self_deaf=True)
                        except Exception:
                            pass
                else:
                    log.warning(f"  📻  Radio Network  : [{self.station_name}] Voice client notice — {e}")
            except Exception as e:
                if self.is_closed():
                    return
                err_str = str(e)
                if any(term in err_str for term in ("closing transport", "1232", "1231", "1236", "11004", "getaddrinfo", "Connection reset")):
                    log.info(f"  📻  Radio Network  : [{self.station_name}] Voice connection paused (network blip); auto-reconnecting...")
                else:
                    log.warning(f"  📻  Radio Network  : [{self.station_name}] Voice connection retry notice — {e}")

    def count_human_listeners(self, leaving_member_id: int | None = None) -> int:
        """Count human (non-bot) members currently inside the radio's assigned Voice Channel."""
        channel = self.get_channel(self.channel_id)
        if not channel:
            return 0
        members = getattr(channel, "members", [])
        count = 0
        for m in members:
            if m.bot:
                continue
            if leaving_member_id and m.id == leaving_member_id:
                continue
            if m.voice is None or (m.voice.channel and m.voice.channel.id == self.channel_id):
                count += 1
        return count

    async def stop_playback(self, reason: str = "empty_vc"):
        """Immediately stop playback and purge queue when no listeners remain."""
        stopped_song = self.current_song
        cleared_count = len(self.queue)
        was_active = bool(stopped_song or cleared_count > 0 or (self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused())))

        self.queue.clear()
        self.current_song = None
        self.loop_mode = False
        if self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused()):
            try:
                self.voice_client.stop()
            except Exception:
                pass

        # If stopped because the voice channel became empty, notify the VC chat
        if was_active and reason == "empty_vc":
            try:
                channel = self.get_channel(self.channel_id) or await self.fetch_channel(self.channel_id)
                embed = discord.Embed(
                    title=f"⏹️  Playback Stopped · {self.station_name}",
                    description=(
                        "**No listeners remaining in voice channel.**\n"
                        "Audio playback was stopped and the queue has been cleared to conserve estate resources.\n\n"
                        f"📻 *Join the channel and use `/play <song>` anytime to start playing music!*"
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
                        value=f"Removed **{cleared_count}** upcoming song(s) from queue.",
                        inline=False
                    )
                embed.set_footer(
                    text=f"The Richmen's Estate · 24/7 Radio Network · {self.freq}",
                    icon_url=config.FRANKLIN_RECORDS_LOGO_URL
                )
                await delete_old_cards(await channel.send(embed=embed))
            except Exception as e:
                log.warning(f"[{self.station_name}] Could not send empty VC notification to chat: {e}")

    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        """Stop playback immediately if all humans leave this radio station's Voice Channel."""
        was_in_ch = before.channel and before.channel.id == self.channel_id
        is_in_ch = after.channel and after.channel.id == self.channel_id

        if not was_in_ch and not is_in_ch:
            return

        if was_in_ch and not is_in_ch:
            humans_left = self.count_human_listeners(leaving_member_id=member.id)
            if humans_left == 0:
                if self.current_song or len(self.queue) > 0 or (self.voice_client and (self.voice_client.is_playing() or self.voice_client.is_paused())):
                    log.info(f"  📻  Radio Network  : [{self.station_name}] VC is empty — stopping playback")
                    await self.stop_playback(reason="empty_vc")

    @tasks.loop(seconds=20)
    async def voice_watchdog(self):
        """24/7 Watchdog: Ensures the bot stays connected and self-deafened in its assigned Voice Channel."""
        ws = getattr(self, "ws", None)
        if self.is_closed() or not self.is_ready() or ws is None or not getattr(ws, "open", False):
            return

        if self._voice_connect_lock.locked():
            return

        needs_reconnect = False
        if not self.voice_client or not self.voice_client.is_connected():
            # Allow Py-cord internal reconnect a brief moment before forcing
            await asyncio.sleep(3)
            if not self.voice_client or not self.voice_client.is_connected():
                needs_reconnect = True
        elif self.voice_client.channel.id != self.channel_id:
            # Move back to assigned channel if somehow moved
            try:
                target_channel = self.get_channel(self.channel_id) or await self.fetch_channel(self.channel_id)
                await self.voice_client.move_to(target_channel)
                if target_channel.guild:
                    await target_channel.guild.change_voice_state(channel=target_channel, self_mute=False, self_deaf=True)
            except Exception:
                needs_reconnect = True

        if needs_reconnect:
            await self.ensure_voice_connection()
        elif self.voice_client and self.voice_client.is_connected() and self.voice_client.channel:
            # Ensure bot remains self-deafened 24/7
            guild = self.voice_client.channel.guild
            if guild and guild.me and guild.me.voice and not guild.me.voice.self_deaf:
                try:
                    await guild.change_voice_state(channel=self.voice_client.channel, self_mute=False, self_deaf=True)
                except Exception:
                    pass

            # Failsafe: If playing but VC is empty of humans, stop playback to conserve resources
            if self.voice_client.is_playing() or self.voice_client.is_paused():
                if self.count_human_listeners() == 0:
                    log.info(f"  📻  Radio Network  : [{self.station_name}] Watchdog detected empty VC while playing — stopping playback")
                    await self.stop_playback()

    async def _player_worker(self):
        """Continuous background worker that streams songs from the queue."""
        await self.wait_until_ready()
        try:
            while not self.is_closed():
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
                    if self.current_song or self.queue:
                        await self.stop_playback()
                    await asyncio.sleep(2)
                    continue

                await self.ensure_voice_connection()
                if not self.voice_client or not self.voice_client.is_connected():
                    if self.current_song is song and not self.loop_mode:
                        self.queue.appendleft(song)
                    await asyncio.sleep(3)
                    continue

                # Pre-stop cleanup: halt any current audio before starting a new track
                if self.voice_client.is_playing() or self.voice_client.is_paused():
                    self.voice_client.stop()

                # Mutable closure to capture errors from the voice thread callback
                playback_error = [None]
                # One event per track: a late callback from an old track must not end the new one.
                finished = asyncio.Event()

                try:
                    song = await refresh_song_stream(song)
                    if self.current_song is not song:
                        continue  # stopped while the stream was loading

                    if not song.stream_url:
                        log.warning(f"  📻  Radio Network  : [{self.station_name}] No stream URL for '{song.title}', skipping")
                        self.current_song = None
                        continue

                    source = create_audio_source(song.stream_url, duration=song.duration)

                    def after_playback(err, _pe=playback_error, _src=source, _title=song.title, _done=finished):
                        if err:
                            _pe[0] = err
                            log.warning(f"  📻  Radio Network  : [{self.station_name}] Playback error: {err}")
                        elif getattr(_src, "frames_sent", 1) == 0:
                            # ffmpeg exited without ever producing audio: the stream was
                            # unreachable. Without this the track just "finishes" and the
                            # station moves on, so a dead source looks exactly like a
                            # played one and the channel is silent for no visible reason.
                            _pe[0] = RuntimeError("stream produced no audio (0 frames)")
                            log.error(
                                f"  📻  Radio Network  : [{self.station_name}] SILENT TRACK — ffmpeg produced "
                                f"0 audio frames for '{_title}'. The stream URL was unreachable from this host.",
                                extra={"code": codes.NO_SOUND},
                            )
                        self.loop.call_soon_threadsafe(_done.set)

                    self.voice_client.play(source, after=after_playback)
                    log.info(f"  🎵  Music          : {self.station_name} plays '{song.title}'")
                    log.info(f"  📻  Radio Network  : [{self.station_name}] {describe_voice_transport(self.voice_client, brief=True)}")
                    await self._broadcast_now_playing(song)
                    prefetch_next(self.queue)

                except Exception as play_err:
                    log.error(f"  📻  Radio Network  : [{self.station_name}] Stream error for '{song.title}' — {play_err}")
                    playback_error[0] = play_err
                    finished.set()

                await finished.wait()

                # Retry logic: re-queue with cleared stream_url for a fresh extraction
                # Skip retry on ClientException (unrecoverable discord voice client errors)
                err = playback_error[0]
                if not err:
                    song.retry_count = 0
                elif self.current_song is song:  # not skipped or stopped
                    if not isinstance(err, discord.ClientException) and song.retry_count < 1:
                        log.info(f"  📻  Radio Network  : [{self.station_name}] Retrying '{song.title}' (attempt {song.retry_count + 1})...")
                        song.stream_url = ""
                        song.retry_count += 1
                        if not self.loop_mode:
                            self.queue.appendleft(song)
                    else:
                        self.current_song = None  # stop loop mode replaying a dead track forever

        except asyncio.CancelledError:
            pass

    async def _broadcast_now_playing(self, song: Song):
        """Send formatted player card with buttons to the assigned VC chat."""
        try:
            channel = self.get_channel(self.channel_id) or await self.fetch_channel(self.channel_id)
            embed = self.get_player_embed(song)
            view = RadioControlView(self)
            await delete_old_cards(await channel.send(embed=embed, view=view))
        except Exception as e:
            log.warning(f"  📻  Radio Network  : [{self.station_name}] Could not send now playing card — {e}")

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
            embed.set_image(url=song.thumbnail)

        embed.set_footer(
            text=f"The Richmen's Estate · 24/7 Radio Network · {self.freq}",
            icon_url=config.FRANKLIN_RECORDS_LOGO_URL
        )
        return embed

    def get_queue_embed(self) -> discord.Embed:
        """Create a queue list embed."""
        embed = discord.Embed(
            title=f"📜  Queue · {self.station_name} ({self.freq})",
            colour=self.colour
        )
        # In the description, not a field: ten linked titles overflow a field's 1024 characters.
        lines = []
        if self.current_song:
            song = self.current_song
            lines.append(f"▶️ **Now Playing**\n**[{song.title[:100]}]({song.url})** ({song.duration_str})\n")

        if not self.queue:
            lines.append("*The queue is empty. Use `/play` to add tracks!*")
        else:
            lines.append("**Up Next**")
            for idx, track in enumerate(list(self.queue)[:10], 1):
                lines.append(f"`{idx}.` **[{track.title[:100]}]({track.url})** — `{track.duration_str}` (via {track.requester.display_name})")
            if len(self.queue) > 10:
                lines.append(f"*... and {len(self.queue) - 10} more track(s)*")
        embed.description = "\n".join(lines)

        embed.set_footer(
            text=f"Total: {len(self.queue)} track(s) in queue · {self.station_name}",
            icon_url=config.FRANKLIN_RECORDS_LOGO_URL
        )
        return embed

    async def handle_play(self, ctx: discord.ApplicationContext, query: str):
        """Called by main bot slash command to play/queue audio on this station."""
        loading_embed = discord.Embed(
            description=f"📻 **Searching & tuning station track:** `{query[:200]}`...",
            colour=self.colour
        )
        await ctx.respond(embed=loading_embed)

        songs, playlist = await extract_songs(query, ctx.author)
        if not songs:
            await ctx.interaction.edit_original_response(content=errors.report("Radio           : A song was not found", code=codes.SONG_NOT_FOUND).text, embed=None)
            return

        song = songs[0]
        if playlist:
            self.queue.extend(songs)
            embed = discord.Embed(
                title=f"📜  Playlist Added · {self.station_name}",
                description=f"**{discord.utils.escape_markdown(playlist)}**\n{len(songs)} songs added to the queue.",
                colour=self.colour,
            )
            await ctx.interaction.edit_original_response(content=None, embed=embed)
            if self.current_song:
                prefetch_next(self.queue)
        elif not self.current_song and not (self.voice_client and self.voice_client.is_playing()):
            self.queue.append(song)
            # The music bot posts the now-playing card itself; a second one here is a duplicate.
            await ctx.interaction.delete_original_response()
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
                embed.set_image(url=song.thumbnail)
            embed.set_footer(
                text=f"Queue size: {len(self.queue)} | {self.freq}",
                icon_url=config.FRANKLIN_RECORDS_LOGO_URL
            )
            await ctx.interaction.edit_original_response(content=None, embed=embed)

    def skip(self) -> bool:
        """Stop the current track, even if paused or looping. False if nothing is playing."""
        vc = self.voice_client
        if not vc or not (vc.is_playing() or vc.is_paused()):
            return False
        self.current_song = None  # otherwise loop mode replays the skipped track
        vc.stop()
        return True

    async def handle_skip(self, ctx: discord.ApplicationContext):
        """Called by main bot slash command to skip current song."""
        if self.skip():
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
        await self.stop_playback(reason="manual_stop")
        await ctx.respond(f"⏹️ Stopped **{self.station_name}** and cleared the queue.")

    async def close(self):
        """Cleanly cancel loops and tasks when stopping."""
        if self.voice_watchdog.is_running():
            self.voice_watchdog.cancel()
        if hasattr(self, "_player_worker_task") and self._player_worker_task and not self._player_worker_task.done():
            self._player_worker_task.cancel()
        if self.voice_client and self.voice_client.is_connected():
            try:
                await self.voice_client.disconnect(force=True)
            except Exception:
                pass
        await super().close()


# Global registry mapping channel_id to the running RadioStationBot instance
ACTIVE_RADIO_BOTS: dict[int, RadioStationBot] = {}
ALL_RADIO_BOTS: list[RadioStationBot] = []


def sync_active_radio_bots():
    """Synchronize ACTIVE_RADIO_BOTS dictionary with current channel_ids from ALL_RADIO_BOTS and config."""
    for bot in ALL_RADIO_BOTS:
        cid = bot.channel_id or bot.station_config.get("channel_id")
        if not cid:
            for st in config.RadioStations.ALL_STATIONS:
                if st["id"] == bot.station_id and st.get("channel_id"):
                    cid = st["channel_id"]
                    bot.channel_id = cid
                    bot.station_config["channel_id"] = cid
                    break
        if cid:
            ACTIVE_RADIO_BOTS[cid] = bot


def get_radio_bot_by_channel(channel_id: int) -> RadioStationBot | None:
    """Retrieve the active RadioStationBot instance assigned to a Voice Channel."""
    if not channel_id:
        return None

    sync_active_radio_bots()

    # 1. Direct dict lookup
    if channel_id in ACTIVE_RADIO_BOTS:
        return ACTIVE_RADIO_BOTS[channel_id]

    # 2. Search ALL_RADIO_BOTS for matching channel ID
    for bot in ALL_RADIO_BOTS:
        target_id = bot.channel_id or bot.station_config.get("channel_id")
        if target_id == channel_id:
            bot.channel_id = channel_id
            bot.station_config["channel_id"] = channel_id
            ACTIVE_RADIO_BOTS[channel_id] = bot
            return bot

    return None


def get_allotted_radio_vcs() -> dict[int, str]:
    """Dynamically build channel_id -> station_name mapping for designated 24/7 radio channels."""
    sync_active_radio_bots()
    mapping = {}
    for st in config.RadioStations.ALL_STATIONS:
        cid = st.get("channel_id")
        if cid:
            mapping[cid] = st.get("name", "Radio Station")
    return mapping


def create_radio_bots() -> list[RadioStationBot]:
    """Instantiate bot objects for all stations that have a token configured."""
    bots = []
    ACTIVE_RADIO_BOTS.clear()
    ALL_RADIO_BOTS.clear()
    for station in config.RadioStations.ALL_STATIONS:
        token = station.get("token")
        if token:
            bot = RadioStationBot(station)
            bots.append(bot)
            ALL_RADIO_BOTS.append(bot)
            if station.get("channel_id"):
                ACTIVE_RADIO_BOTS[station["channel_id"]] = bot
        else:
            log.info(f"Radio station '{station['name']}' has no token configured in .env (skipped).")
    return bots



