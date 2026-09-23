# ============================================================
#  THE ARCHITECT BOT — cogs/tts.py
#  Voice Channel Text-to-Speech (TTS) with Active VC Member Filter
# ============================================================

import asyncio
import logging
import os
import re
import tempfile
import time
import uuid
import discord
from discord.ext import commands
import config
from utils.checks import is_staff

log = logging.getLogger("architect.tts")

# ── FFmpeg PATH Bootstrap ──────────────────────────────────────
# On Linux / Cloud containers (e.g. Render), use static-ffmpeg
# On Windows, check common install directories.
try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    log.info("FFmpeg initialized via static-ffmpeg (cloud/container ready).")
except Exception as _ffmpeg_err:
    log.debug(f"static-ffmpeg not loaded, falling back to local PATH: {_ffmpeg_err}")

_FFMPEG_FALLBACK_DIRS = [
    # WinGet full build (Windows)
    r"C:\Users\barnw\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.1-full_build\bin",
    # Chocolatey default
    r"C:\ProgramData\chocolatey\bin",
    # Common manual installs
    r"C:\ffmpeg\bin",
    r"C:\Program Files\FFmpeg\bin",
]
for _d in _FFMPEG_FALLBACK_DIRS:
    if os.path.isdir(_d) and _d not in os.environ.get("PATH", ""):
        os.environ["PATH"] = _d + os.pathsep + os.environ.get("PATH", "")
        log.info(f"FFmpeg PATH injected: {_d}")
        break

# Available Edge TTS Languages (Female Only — Indian Regional & Foreign Languages)
TTS_LANGUAGES = {
    # ── Indian Regional Languages ────────────────────────
    "🇮🇳 Indian English": "en-IN-NeerjaExpressiveNeural",
    "🇮🇳 Hindi": "hi-IN-SwaraNeural",
    "🇮🇳 Bengali": "bn-IN-TanishaaNeural",
    "🇮🇳 Tamil": "ta-IN-PallaviNeural",
    "🇮🇳 Telugu": "te-IN-ShrutiNeural",
    "🇮🇳 Kannada": "kn-IN-SapnaNeural",
    "🇮🇳 Malayalam": "ml-IN-SobhanaNeural",
    "🇮🇳 Marathi": "mr-IN-AarohiNeural",
    "🇮🇳 Gujarati": "gu-IN-DhwaniNeural",
    "🇮🇳 Urdu": "ur-IN-GulNeural",

    # ── English Accents (Global) ──────────────────────────
    "🇺🇸 US English": "en-US-JennyNeural",
    "🇬🇧 British English": "en-GB-SoniaNeural",
    "🇦🇺 Australian English": "en-AU-NatashaNeural",
    "🇨🇦 Canadian English": "en-CA-ClaraNeural",
    "🇮🇪 Irish English": "en-IE-EmilyNeural",

    # ── Asian & Middle Eastern Foreign Languages ──────────
    "🇯🇵 Japanese": "ja-JP-NanamiNeural",
    "🇰🇷 Korean": "ko-KR-SunHiNeural",
    "🇨🇳 Chinese (Mandarin)": "zh-CN-XiaoxiaoNeural",
    "🇹🇼 Chinese (Taiwanese)": "zh-TW-HsiaoChenNeural",
    "🇻🇳 Vietnamese": "vi-VN-HoaiMyNeural",
    "🇹🇭 Thai": "th-TH-PremwadeeNeural",
    "🇮🇩 Indonesian": "id-ID-GadisNeural",
    "🇦🇪 Arabic": "ar-AE-FatimaNeural",
    "🇹🇷 Turkish": "tr-TR-EmelNeural",

    # ── European Foreign Languages ────────────────────────
    "🇫🇷 French": "fr-FR-DeniseNeural",
    "🇪🇸 Spanish": "es-ES-ElviraNeural",
    "🇩🇪 German": "de-DE-KatjaNeural",
    "🇮🇹 Italian": "it-IT-ElsaNeural",
    "🇷🇺 Russian": "ru-RU-SvetlanaNeural",
    "🇵🇹 Portuguese": "pt-BR-FranciscaNeural",
    "🇵🇱 Polish": "pl-PL-ZofiaNeural",
    "🇳🇱 Dutch": "nl-NL-FennaNeural",
    "🇸🇪 Swedish": "sv-SE-SofieNeural",
    "🇬🇷 Greek": "el-GR-AthinaNeural",
}

from radio.manager import get_allotted_radio_vcs, get_radio_bot_by_channel

DEFAULT_VOICE = "en-IN-NeerjaExpressiveNeural"
# Silence duration (seconds) before repeating the speaker's name on continuous messages
TTS_NAME_BREAK_TIMEOUT = 15.0


class TTSSession:

    def __init__(self, vc: discord.VoiceClient, channel_id: int, voice: str = DEFAULT_VOICE):
        self.vc: discord.VoiceClient = vc
        self.channel_id: int = channel_id
        self.voice: str = voice
        self.queue: asyncio.Queue = asyncio.Queue()
        self.worker_task: asyncio.Task | None = None
        self.last_speaker_id: int | None = None
        self.last_spoken_time: float = 0.0


class TTSCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.sessions: dict[int, TTSSession] = {}
        self.user_voices: dict[int, str] = {}  # user_id -> voice_code

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Load saved per-user TTS voice preferences on bot startup."""
        await self._load_user_voices()

    # ── Database & Persistent Storage ─────────────────────────────

    async def _load_user_voices(self) -> None:
        """Load saved per-user TTS voice preferences from PostgreSQL DB and local JSON backup."""
        # 1. Load from local JSON backup first
        json_path = os.path.join("database", "tts_voices.json")
        if os.path.exists(json_path):
            try:
                import json
                with open(json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for k, v in data.items():
                        self.user_voices[int(k)] = v
                log.info(f"  🗣️   TTS Voice System : Loaded {len(data)} user voice preference(s) from local JSON.")
            except Exception as e:
                log.warning(f"Could not load local TTS voices JSON: {e}")

        # 2. Sync from PostgreSQL database if configured
        try:
            from database.db import get_session
            from database.models import UserTTSVoice
            from sqlalchemy import select

            async with await get_session() as session:
                res = await session.execute(select(UserTTSVoice))
                records = res.scalars().all()
                for r in records:
                    self.user_voices[r.user_id] = r.voice_code
                if records:
                    log.info(f"  🗣️   TTS Voice System : Loaded {len(records)} user voice preference(s) from Database.")
        except Exception as e:
            log.debug(f"Notice loading TTS voices from DB: {e}")

    async def _save_user_voice(self, user_id: int, voice_code: str) -> None:
        """Save a user's chosen TTS voice preference to PostgreSQL DB and local JSON backup."""
        self.user_voices[user_id] = voice_code

        # 1. Save to local JSON file
        try:
            import json
            json_dir = "database"
            os.makedirs(json_dir, exist_ok=True)
            json_path = os.path.join(json_dir, "tts_voices.json")
            data = {}
            if os.path.exists(json_path):
                try:
                    with open(json_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    data = {}
            data[str(user_id)] = voice_code
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            log.warning(f"Could not save TTS voice to local JSON: {e}")

        # 2. Upsert to PostgreSQL database
        try:
            from database.db import get_session
            from database.models import UserTTSVoice

            async with await get_session() as session:
                rec = await session.get(UserTTSVoice, user_id)
                if rec:
                    rec.voice_code = voice_code
                else:
                    rec = UserTTSVoice(user_id=user_id, voice_code=voice_code)
                    session.add(rec)
                await session.commit()
                log.info(f"Persisted TTS voice preference for user {user_id} -> {voice_code}")
        except Exception as e:
            log.debug(f"Notice persisting TTS voice to DB: {e}")

    def _clean_text(self, message: discord.Message) -> str:
        """Clean message content for smooth natural TTS reading."""
        text = message.content or ""

        # Replace user pings <@12345> with display name
        def replace_user(match):
            user_id = int(match.group(1))
            member = message.guild.get_member(user_id) if message.guild else None
            return f"{member.display_name}" if member else "user"

        text = re.sub(r"<@!?(\d+)>", replace_user, text)

        # Replace role pings <@&12345> with role name
        def replace_role(match):
            role_id = int(match.group(1))
            role = message.guild.get_role(role_id) if message.guild else None
            return f"{role.name}" if role else "role"

        text = re.sub(r"<@&(\d+)>", replace_role, text)

        # Replace custom emojis <a:name:id> or <:name:id> with emoji name
        text = re.sub(r"<a?:([a-zA-Z0-9_]+):\d+>", r"\1", text)

        # Replace URLs with "link"
        text = re.sub(r"https?://\S+", "link", text)

        # Remove extra whitespace
        text = re.sub(r"\s+", " ", text).strip()

        # Limit text length to 200 characters to prevent TTS spam
        if len(text) > 200:
            text = text[:200] + "..."

        return text

    async def _queue_worker(self, guild_id: int) -> None:
        """Worker task that processes queued TTS items sequentially."""
        import edge_tts

        while guild_id in self.sessions:
            session = self.sessions[guild_id]
            try:
                # Wait for next item in queue (author_id, author_name, text, per-user voice)
                item = await session.queue.get()
                if len(item) == 4:
                    author_id, author_name, text, voice = item
                elif len(item) == 3:
                    author_id = None
                    author_name, text, voice = item
                else:
                    author_id = None
                    author_name, text = item
                    voice = session.voice

                # Verify voice client is still connected
                if not session.vc or not session.vc.is_connected():
                    session.queue.task_done()
                    break

                now = time.time()
                # Check if this message is continuous from the same speaker
                # (same author and gap since last speech is under TTS_NAME_BREAK_TIMEOUT)
                is_continuous = (
                    author_id is not None
                    and session.last_speaker_id == author_id
                    and (now - session.last_spoken_time) < TTS_NAME_BREAK_TIMEOUT
                )

                if is_continuous:
                    full_speech_text = text
                else:
                    full_speech_text = f"{author_name} says: {text}"
                    session.last_speaker_id = author_id

                # Generate temporary MP3 file using the author's chosen language/voice
                temp_filename = os.path.join(tempfile.gettempdir(), f"tts_{uuid.uuid4().hex}.mp3")
                communicate = edge_tts.Communicate(full_speech_text, voice)
                await communicate.save(temp_filename)

                # Play audio via FFmpeg
                try:
                    audio_source = discord.FFmpegPCMAudio(temp_filename, options="-vn -loglevel panic")
                    session.vc.play(audio_source)
                except Exception as play_err:
                    log.error(f"FFmpeg playback error (is ffmpeg installed and on PATH?): {play_err}")
                    session.queue.task_done()
                    if os.path.exists(temp_filename):
                        try:
                            os.remove(temp_filename)
                        except Exception:
                            pass
                    continue

                # Wait for audio to finish playing
                while session.vc and session.vc.is_connected() and (session.vc.is_playing() or session.vc.is_paused()):
                    await asyncio.sleep(0.3)

                session.last_spoken_time = time.time()
                session.queue.task_done()

                # Cleanup temp file
                if os.path.exists(temp_filename):
                    try:
                        os.remove(temp_filename)
                    except Exception:
                        pass

            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error(f"Error in TTS queue worker for guild {guild_id}: {e}", exc_info=True)
                await asyncio.sleep(1)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        """Listen to incoming messages and queue TTS for active VC members."""
        # Ignore bot messages, DMs, or empty messages
        if message.author.bot or not message.guild or not message.content:
            return

        guild_id = message.guild.id
        if guild_id not in self.sessions:
            return

        session = self.sessions[guild_id]

        # 1. Channel Filter: Must match the bound channel ID or the VC's text channel
        bound_channel_id = session.channel_id
        vc_channel = session.vc.channel
        vc_text_channel_id = getattr(vc_channel, "id", None)

        if message.channel.id not in (bound_channel_id, vc_text_channel_id):
            return

        # 2. Member Filter: Author MUST be inside the active Voice Channel
        vc_member_ids = {m.id for m in vc_channel.members}
        if message.author.id not in vc_member_ids:
            log.debug(f"Skipped TTS: Author {message.author} is not inside VC {vc_channel.name}")
            return

        # Clean text
        clean_text = self._clean_text(message)
        if not clean_text:
            return

        author_name = message.author.display_name
        # Lookup this specific user's chosen language/voice (fallback to session default)
        user_voice = self.user_voices.get(message.author.id, session.voice)
        log.info(f"Queued TTS in VC '{vc_channel.name}' [{user_voice}]: {author_name} says '{clean_text}'")

        # Push to queue with author ID and author's personalized voice
        await session.queue.put((message.author.id, author_name, clean_text, user_voice))

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState) -> None:
        """Auto-leave immediately if no humans remain in the Voice Channel."""
        if member.guild.id not in self.sessions:
            return

        session = self.sessions[member.guild.id]
        if session.vc and session.vc.is_connected() and session.vc.channel:
            was_in = before.channel and before.channel.id == session.vc.channel.id
            is_in = after.channel and after.channel.id == session.vc.channel.id

            if not was_in and not is_in:
                return

            if was_in and not is_in:
                human_count = sum(1 for m in session.vc.channel.members if not m.bot and m.id != member.id)
                if human_count == 0:
                    log.info(f"Auto-leaving empty VC '{session.vc.channel.name}' — no humans left.")
                    if session.vc.is_playing():
                        session.vc.stop()
                    while not session.queue.empty():
                        try:
                            session.queue.get_nowait()
                            session.queue.task_done()
                        except asyncio.QueueEmpty:
                            break
                    await self._stop_session(member.guild.id)

    async def _stop_session(self, guild_id: int) -> None:
        """Cleanly disconnect and destroy TTS session."""
        if guild_id in self.sessions:
            session = self.sessions.pop(guild_id)
            if session.vc and session.vc.is_playing():
                session.vc.stop()
            if session.worker_task and not session.worker_task.done():
                session.worker_task.cancel()
            if session.vc and session.vc.is_connected():
                try:
                    await session.vc.disconnect()
                except Exception as e:
                    log.error(f"Error disconnecting VC: {e}")

    # ── Slash Commands ────────────────────────────────────────────

    async def _language_autocomplete(self, ctx: discord.AutocompleteContext) -> list[str]:
        """Provide autocomplete search for all 35+ Indian and foreign languages."""
        query = ctx.value.lower() if ctx.value else ""
        matches = [name for name in TTS_LANGUAGES.keys() if query in name.lower()]
        return matches[:25]

    async def _change_language_impl(self, ctx: discord.ApplicationContext, language: str) -> None:
        """Change the personal TTS language/voice for the user."""
        await ctx.defer(ephemeral=True)

        voice_code = TTS_LANGUAGES.get(language)
        if not voice_code:
            match = next((v for k, v in TTS_LANGUAGES.items() if language.lower() in k.lower()), None)
            if match:
                voice_code = match
            else:
                await ctx.respond(
                    f"❌ Unknown language `{language}`. Use `/tts language:<name>` and pick from the autocomplete list.",
                    ephemeral=True
                )
                return

        display_name = next((k for k, v in TTS_LANGUAGES.items() if v == voice_code), voice_code)

        # Persist this user's personal voice preference across reboots
        await self._save_user_voice(ctx.author.id, voice_code)

        embed = discord.Embed(
            title="🌐  Personal TTS Voice Set",
            description=(
                f"Your narrator voice is now set to **{display_name}**! 🎙️\n\n"
                f"• Whenever **you** type in VC chat, everyone will hear your words spoken in **{display_name}**.\n"
                f"• Other members will continue speaking in their own chosen languages.\n"
                f"• *Your preference is permanently saved across sessions.*"
            ),
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's Estate · Multilingual Per-User TTS")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── Universal Leave Command ────────────────────────────────────

    @discord.slash_command(
        name="leave",
        description="Disconnect Franklin from your Voice Channel (TTS, Music, or Radio).",
    )
    async def leave_cmd(self, ctx: discord.ApplicationContext) -> None:
        """Universal leave command to disconnect Franklin from Voice Channels."""
        await ctx.defer(ephemeral=True)
        guild_id = ctx.guild.id
        disconnected = False

        # 1. Check & disconnect TTS session
        if guild_id in self.sessions:
            vc_name = self.sessions[guild_id].vc.channel.name if (self.sessions[guild_id].vc and self.sessions[guild_id].vc.channel) else "Voice Channel"
            await self._stop_session(guild_id)
            disconnected = True
            await ctx.respond(f"👋 Franklin has disconnected from **{vc_name}** (TTS deactivated).", ephemeral=True)
            log.info(f"✅ [ACTION] /leave (TTS) by @{ctx.author} in guild {ctx.guild.name}")
            return

        # 2. Check & disconnect Music Player
        music_cog = self.bot.get_cog("MusicCog")
        if music_cog:
            try:
                player = music_cog._get_franklin_player()
                if player and player.is_connected(guild_id):
                    await player.handle_leave(ctx)
                    disconnected = True
                    return
            except Exception as e:
                log.warning(f"Error checking music player leave: {e}")

        # 3. Check & disconnect generic Guild Voice Client
        if ctx.guild.voice_client and ctx.guild.voice_client.is_connected():
            vc_name = ctx.guild.voice_client.channel.name if ctx.guild.voice_client.channel else "Voice Channel"
            try:
                await ctx.guild.voice_client.disconnect(force=True)
            except Exception as e:
                log.warning(f"Error disconnecting voice client: {e}")
            disconnected = True
            await ctx.respond(f"👋 Franklin has disconnected from **{vc_name}**.", ephemeral=True)
            log.info(f"✅ [ACTION] /leave by @{ctx.author} in guild {ctx.guild.name}")
            return

        await ctx.respond("⚠️ Franklin is not currently active in any Voice Channel in this server.", ephemeral=True)

    # ── Slash Command /tts ─────────────────────────────────────────

    @discord.slash_command(
        name="tts",
        description="Summon Franklin to join Voice Channel for TTS, change language, or disconnect.",
    )
    async def tts(
        self,
        ctx: discord.ApplicationContext,
        action: discord.Option(
            str,
            "Action to perform (defaults to join)",
            choices=["join", "leave"],
            required=False,
            default="join",
        ) = "join",
        language: discord.Option(
            str,
            "Select narrator voice/language (e.g. Hindi, Japanese, French, Indian English)",
            autocomplete=_language_autocomplete,
            required=False,
            default=None,
        ) = None,
    ) -> None:
        await ctx.defer(ephemeral=True)

        guild_id = ctx.guild.id

        # ── 1. LEAVE Flow ───────────────────────────────────────────
        if action == "leave" or (language and language.strip().lower() in ("leave", "exit", "disconnect", "stop")):
            if guild_id not in self.sessions:
                await ctx.respond("⚠️ Franklin is not currently active in any Voice Channel.", ephemeral=True)
                return

            vc_name = self.sessions[guild_id].vc.channel.name if (self.sessions[guild_id].vc and self.sessions[guild_id].vc.channel) else "Voice Channel"
            await self._stop_session(guild_id)

            embed = discord.Embed(
                title="🛑  TTS System Deactivated",
                description=f"Franklin has disconnected from **{vc_name}**.",
                colour=0xC9A84C,
            )
            embed.set_footer(text="The Richmen's Estate · TTS System")
            await ctx.respond("👋 Franklin has left the Voice Channel and TTS is deactivated.", ephemeral=True)
            log.info(f"✅ [ACTION] /tts (leave) by @{ctx.author} in guild {ctx.guild.name}")
            return

        # ── 2. DEFAULT JOIN & VOICE CONFIGURATION Flow ─────────────
        if not ctx.author.voice or not ctx.author.voice.channel:
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /tts by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Must be connected to a voice channel")
            await ctx.respond("❌ You must be connected to a Voice Channel to use `/tts`.", ephemeral=True)
            return

        target_vc = ctx.author.voice.channel

        # Enforce that /tts can ONLY be run from inside the Voice Channel's built-in text chat
        if ctx.channel.id != target_vc.id:
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /tts by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Must be executed inside #{target_vc.name}'s VC chat")
            await ctx.respond(
                f"❌ `/tts` must be executed inside **{target_vc.name}**'s built-in text chat, not in regular text channels!\n"
                f"*(Click the speech bubble icon on **{target_vc.name}** to open its chat)*",
                ephemeral=True,
            )
            return

        # Check if allotted 24/7 GTA V radio channel
        allotted_vcs = get_allotted_radio_vcs()
        if ctx.channel.id in allotted_vcs or get_radio_bot_by_channel(ctx.channel.id) is not None:
            station_name = allotted_vcs.get(ctx.channel.id, "GTA V Radio")
            ctx.action_denied = True
            log.warning(f"🚫 [DENIED] /tts by @{ctx.author} in #{getattr(ctx.channel, 'name', 'DM')} — Reserved radio channel ({station_name})")
            await ctx.respond(
                f"❌ **Reserved Radio Channel!**\n"
                f"Franklin TTS cannot join this Voice Channel because it is permanently reserved for **{station_name}**.\n"
                f"• Use `/tts` in any other Voice Channel's built-in text chat!",
                ephemeral=True,
            )
            return

        # If user passed a language, persist personal preference
        voice_desc = None
        if language:
            voice_code = TTS_LANGUAGES.get(language)
            if not voice_code:
                match = next((v for k, v in TTS_LANGUAGES.items() if language.lower() in k.lower()), None)
                if match:
                    voice_code = match
            if voice_code:
                await self._save_user_voice(ctx.author.id, voice_code)
                voice_desc = next((k for k, v in TTS_LANGUAGES.items() if v == voice_code), voice_code)

        # Check if bot is already connected to voice in this guild
        vc = ctx.guild.voice_client
        if vc and vc.is_connected() and guild_id in self.sessions:
            if vc.channel.id == target_vc.id:
                desc = f"Franklin is already active in **{target_vc.name}**! 🔊\n\n"
                desc += f"**Bound Text Chat:** <#{target_vc.id}> *(Built-in VC Chat)*\n"
                if voice_desc:
                    desc += f"**Your Voice Updated:** {voice_desc} 🎙️\n"
                else:
                    curr_voice = next((k for k, v in TTS_LANGUAGES.items() if v == self.user_voices.get(ctx.author.id, DEFAULT_VOICE)), "🇮🇳 Indian English")
                    desc += f"**Your Voice:** {curr_voice} 🎙️\n"
                desc += (
                    "**Member Filter:** Active 🔒 *(Only messages sent in this VC chat by members currently in the VC will be spoken)*\n\n"
                    "• Send messages in this chat to hear them spoken\n"
                    "• Change your voice with `/tts language:<name>`\n"
                    "• Disconnect Franklin anytime with `/leave`"
                )
                embed = discord.Embed(
                    title="🎤  TTS System Active",
                    description=desc,
                    colour=0xC9A84C,
                )
                embed.set_footer(text="The Richmen's Estate · TTS System")
                await ctx.respond(embed=embed, ephemeral=True)
                log.info(f"✅ [ACTION] /tts updated voice/preferences for @{ctx.author} in #{target_vc.name}")
                return
            else:
                try:
                    await vc.move_to(target_vc)
                except Exception as e:
                    log.warning(f"Failed to move voice client, reconnecting: {e}")
                    try:
                        await vc.disconnect(force=True)
                    except Exception:
                        pass
                    await asyncio.sleep(1.0)
                    vc = None

        if not vc or not vc.is_connected():
            try:
                vc = await target_vc.connect(timeout=15.0, reconnect=True)
            except Exception as e:
                ctx.action_denied = True
                log.error(f"❌ [FAILED] /tts to connect to VC '{target_vc.name}': {e}")
                await ctx.respond(f"❌ Failed to join Voice Channel: {e}", ephemeral=True)
                return

        # Attempt to self-deafen
        try:
            await ctx.guild.change_voice_state(channel=target_vc, self_deaf=True)
        except Exception as e:
            log.warning(f"Could not self-deafen: {e}")

        # Create session strictly bound to the Voice Channel's own ID
        session = TTSSession(vc=vc, channel_id=target_vc.id, voice=DEFAULT_VOICE)
        session.worker_task = asyncio.create_task(self._queue_worker(guild_id))
        self.sessions[guild_id] = session

        user_voice_display = voice_desc or next((k for k, v in TTS_LANGUAGES.items() if v == self.user_voices.get(ctx.author.id, DEFAULT_VOICE)), "🇮🇳 Indian English")
        embed = discord.Embed(
            title="🎤  TTS System Active",
            description=(
                f"Franklin has joined **{target_vc.name}**! 🔊\n\n"
                f"**Bound Text Chat:** <#{target_vc.id}> *(Built-in VC Chat Only)*\n"
                f"**Your Voice:** {user_voice_display} 🎙️\n"
                f"**Member Filter:** Active 🔒 *(Only messages sent in this VC chat by members currently in **{target_vc.name}** will be spoken)*\n\n"
                f"• Type in this chat to speak out loud\n"
                f"• Change your voice anytime with `/tts language:<name>`\n"
                f"• Disconnect Franklin anytime with `/leave`"
            ),
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's Estate · TTS System")
        await ctx.respond(embed=embed, ephemeral=True)
        log.info(f"✅ [ACTION] /tts joined #{target_vc.name} for @{ctx.author} (Voice: {user_voice_display})")

    # ── Programmatic TTS Control ──────────────────────────────────

    async def start_tts_session(
        self,
        target_vc: discord.VoiceChannel,
        author_id: int | None = None,
        language: str | None = None
    ) -> bool:
        """Programmatically connect Franklin to a voice channel and begin TTS reading."""
        guild_id = target_vc.guild.id

        if language:
            voice_code = TTS_LANGUAGES.get(language)
            if not voice_code:
                match = next((v for k, v in TTS_LANGUAGES.items() if language.lower() in k.lower()), None)
                if match:
                    voice_code = match
            if voice_code and author_id:
                await self._save_user_voice(author_id, voice_code)

        vc = target_vc.guild.voice_client
        if vc and vc.is_connected() and guild_id in self.sessions:
            if vc.channel.id != target_vc.id:
                try:
                    await vc.move_to(target_vc)
                except Exception as e:
                    log.warning(f"Failed to move voice client: {e}")
                    try:
                        await vc.disconnect(force=True)
                    except Exception:
                        pass
                    await asyncio.sleep(1.0)
                    vc = None

        if not vc or not vc.is_connected():
            try:
                vc = await target_vc.connect(timeout=15.0, reconnect=True)
            except Exception as e:
                log.error(f"Failed to connect to VC '{target_vc.name}': {e}")
                return False

        try:
            await target_vc.guild.change_voice_state(channel=target_vc, self_deaf=True)
        except Exception as e:
            log.warning(f"Could not self-deafen: {e}")

        session = TTSSession(vc=vc, channel_id=target_vc.id, voice=DEFAULT_VOICE)
        session.worker_task = asyncio.create_task(self._queue_worker(guild_id))
        self.sessions[guild_id] = session
        log.info(f"Started TTS session in VC '{target_vc.name}' ({target_vc.id})")
        return True

    async def stop_tts_session(self, guild_id: int) -> bool:
        """Programmatically disconnect Franklin from VC and terminate TTS session."""
        if guild_id not in self.sessions:
            return False
        await self._stop_session(guild_id)
        log.info(f"Terminated TTS session in guild {guild_id}")
        return True



def setup(bot: discord.Bot) -> None:
    bot.add_cog(TTSCog(bot))
