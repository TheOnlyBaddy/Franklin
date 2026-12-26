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
# Prefer native system ffmpeg (e.g. Alpine `apk add ffmpeg`) so we never
# stall downloading static-ffmpeg binaries at startup.
import shutil as _shutil
if _shutil.which("ffmpeg"):
    log.info(f"FFmpeg found on system PATH: {_shutil.which('ffmpeg')}")
else:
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
# How long a speaker must have been silent before TTS announces their name
# again. The name is ALWAYS announced when the speaker changes, so this only
# governs repeats by the same person — which means it wants to be comfortably
# longer than the pause between two messages someone types in a row. The old
# 15s was shorter than it takes to type a sentence, so the name came back on
# nearly every line.
TTS_NAME_BREAK_TIMEOUT = float(os.getenv("TTS_NAME_REPEAT_SECONDS", "90"))


# ── Language regions ─────────────────────────────────────────────────────────
# A Discord select menu holds at most 25 options and there are 34 voices, so the
# Language button asks for a region first and then shows that region's voices.
# Regions are listed explicitly rather than sliced out of TTS_LANGUAGES by
# position, so adding a voice cannot silently reshuffle them; anything not
# listed here still appears, under "Other".
_TTS_REGION_SPEC: dict[str, list[str]] = {
    "🇮🇳 Indian Regional": [
        "🇮🇳 Indian English", "🇮🇳 Hindi", "🇮🇳 Bengali", "🇮🇳 Tamil", "🇮🇳 Telugu",
        "🇮🇳 Kannada", "🇮🇳 Malayalam", "🇮🇳 Marathi", "🇮🇳 Gujarati", "🇮🇳 Urdu",
    ],
    "🌍 English Accents": [
        "🇺🇸 US English", "🇬🇧 British English", "🇦🇺 Australian English",
        "🇨🇦 Canadian English", "🇮🇪 Irish English",
    ],
    "🌏 Asian & Middle Eastern": [
        "🇯🇵 Japanese", "🇰🇷 Korean", "🇨🇳 Chinese (Mandarin)", "🇹🇼 Chinese (Taiwanese)",
        "🇻🇳 Vietnamese", "🇹🇭 Thai", "🇮🇩 Indonesian", "🇦🇪 Arabic", "🇹🇷 Turkish",
    ],
    "🇪🇺 European": [
        "🇫🇷 French", "🇪🇸 Spanish", "🇩🇪 German", "🇮🇹 Italian", "🇷🇺 Russian",
        "🇵🇹 Portuguese", "🇵🇱 Polish", "🇳🇱 Dutch", "🇸🇪 Swedish", "🇬🇷 Greek",
    ],
}


def _build_tts_regions() -> dict[str, list[str]]:
    regions = {
        label: [k for k in keys if k in TTS_LANGUAGES]
        for label, keys in _TTS_REGION_SPEC.items()
    }
    assigned = {k for keys in regions.values() for k in keys}
    leftover = [k for k in TTS_LANGUAGES if k not in assigned]
    if leftover:
        regions["🎙️ Other"] = leftover
    # Drop empty regions and respect the 25-option select cap.
    return {label: keys[:25] for label, keys in regions.items() if keys}


TTS_LANGUAGE_REGIONS: dict[str, list[str]] = _build_tts_regions()


def voice_display_name(voice_code: str) -> str:
    """Human-readable name for a stored voice code."""
    return next((k for k, v in TTS_LANGUAGES.items() if v == voice_code), voice_code)


class _TTSOwnedView(discord.ui.View):
    """Base view that only answers the member who opened it.

    These panels are ephemeral, so in practice nobody else can see the buttons,
    but the check costs nothing and keeps the panel correct if that ever changes.
    """

    def __init__(self, cog, author_id: int, *, timeout: float = 300.0):
        super().__init__(timeout=timeout)
        self.cog = cog
        self.author_id = author_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user and interaction.user.id == self.author_id:
            return True
        await interaction.response.send_message(
            "❌ This TTS panel belongs to someone else. Run `/tts` to get your own.",
            ephemeral=True,
        )
        return False


class TTSLanguageSelect(discord.ui.Select):
    """The voices inside one region."""

    def __init__(self, cog, author_id: int, region_label: str, language_keys: list[str]):
        self.cog = cog
        self.author_id = author_id
        super().__init__(
            placeholder=f"Pick your narrator voice · {region_label}"[:150],
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label=key[:100], value=key[:100])
                for key in language_keys[:25]
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        key = self.values[0]
        voice_code = TTS_LANGUAGES.get(key)
        if not voice_code:
            await interaction.response.send_message(
                f"❌ `{key}` is no longer an available voice.", ephemeral=True
            )
            return

        await self.cog._save_user_voice(interaction.user.id, voice_code)

        embed = discord.Embed(
            title="🌐  Personal TTS Voice Set",
            description=(
                f"Your narrator voice is now **{key}**! 🎙️\n\n"
                f"• Whenever **you** type in this VC chat, everyone hears your words in **{key}**.\n"
                f"• Other members keep their own chosen voices.\n"
                f"• *Your preference is saved across sessions.*"
            ),
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's Estate · Multilingual Per-User TTS")
        await interaction.response.edit_message(
            embed=embed, view=TTSControlView(self.cog, self.author_id)
        )
        log.info(f"✅ [ACTION] TTS voice set to {key} by @{interaction.user}")


class TTSRegionSelect(discord.ui.Select):
    """Region picker, needed because 34 voices do not fit a single select."""

    def __init__(self, cog, author_id: int):
        self.cog = cog
        self.author_id = author_id
        super().__init__(
            placeholder="Choose a language region…",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(
                    label=label[:100],
                    value=label[:100],
                    description=f"{len(keys)} voices",
                )
                for label, keys in TTS_LANGUAGE_REGIONS.items()
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        region = self.values[0]
        embed = discord.Embed(
            title=f"🌐  {region}",
            description="Pick your narrator voice below.",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's Estate · TTS System")
        await interaction.response.edit_message(
            embed=embed,
            view=TTSLanguageView(self.cog, self.author_id, region=region),
        )


class TTSLanguageView(_TTSOwnedView):
    """The region list, or one region's voices, with a way back."""

    def __init__(self, cog, author_id: int, region: str | None = None):
        super().__init__(cog, author_id)
        if region is None:
            self.add_item(TTSRegionSelect(cog, author_id))
        else:
            self.add_item(
                TTSLanguageSelect(cog, author_id, region, TTS_LANGUAGE_REGIONS.get(region, []))
            )

    @discord.ui.button(label="Back", emoji="⬅️", style=discord.ButtonStyle.secondary, row=2)
    async def back_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.edit_message(
            embed=self.cog.tts_panel_embed(interaction.guild, interaction.user),
            view=TTSControlView(self.cog, self.author_id),
        )


class TTSControlView(_TTSOwnedView):
    """What `/tts` hands you: change your voice, or disconnect Franklin."""

    @discord.ui.button(label="Language", emoji="🌐", style=discord.ButtonStyle.primary)
    async def language_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        total = sum(len(v) for v in TTS_LANGUAGE_REGIONS.values())
        embed = discord.Embed(
            title="🌐  Choose Your Narrator Voice",
            description=(
                f"**{total} voices** available, grouped by region.\n\n"
                f"Pick a region to see its voices."
            ),
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's Estate · TTS System")
        await interaction.response.edit_message(
            embed=embed, view=TTSLanguageView(self.cog, self.author_id)
        )

    @discord.ui.button(label="Leave", emoji="👋", style=discord.ButtonStyle.danger)
    async def leave_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        guild_id = interaction.guild.id
        session = self.cog.sessions.get(guild_id)
        if not session:
            await interaction.response.edit_message(
                embed=discord.Embed(
                    title="⚠️  TTS Not Active",
                    description="Franklin is not currently in a Voice Channel.",
                    colour=0xC9A84C,
                ),
                view=None,
            )
            return

        vc_name = (
            session.vc.channel.name
            if (session.vc and session.vc.channel)
            else "Voice Channel"
        )
        await self.cog._stop_session(guild_id)

        embed = discord.Embed(
            title="🛑  TTS System Deactivated",
            description=f"Franklin has disconnected from **{vc_name}**.",
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's Estate · TTS System")
        await interaction.response.edit_message(embed=embed, view=None)
        log.info(f"✅ [ACTION] TTS leave via panel by @{interaction.user} ({vc_name})")


class TTSSession:

    def __init__(self, vc: discord.VoiceClient, channel_id: int, voice: str = DEFAULT_VOICE):
        self.vc: discord.VoiceClient = vc
        self.channel_id: int = channel_id
        self.voice: str = voice
        self.queue: asyncio.Queue = asyncio.Queue()
        self.worker_task: asyncio.Task | None = None
        self.last_speaker_id: int | None = None
        self.last_spoken_time: float = 0.0

    def should_announce_name(self, author_id: int | None, now: float) -> bool:
        """Whether this message should be read out as "<name> says: ...".

        Announce whenever the speaker changes, so listeners always know who is
        talking, and again once a speaker has been quiet long enough that the
        context is stale. Stay quiet while one person types message after
        message: repeating their name on every line is noise.
        """
        if author_id is None:
            # No author to attribute it to; name it so the line is not anonymous.
            return True
        if self.last_speaker_id != author_id:
            return True
        return (now - self.last_spoken_time) >= TTS_NAME_BREAK_TIMEOUT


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
                if session.should_announce_name(author_id, now):
                    full_speech_text = f"{author_name} says: {text}"
                    session.last_speaker_id = author_id
                else:
                    full_speech_text = text

                # Generate temporary MP3 file using the author's chosen language/voice
                temp_filename = os.path.join(tempfile.gettempdir(), f"tts_{uuid.uuid4().hex}.mp3")
                communicate = edge_tts.Communicate(full_speech_text, voice)
                await communicate.save(temp_filename)

                # Play audio via FFmpeg.
                # -loglevel panic used to be set here, which threw away every ffmpeg
                # error and left silent speech indistinguishable from working speech.
                # py-cord already passes -loglevel warning, so errors now surface.
                try:
                    from radio.audio import StreamAudioSource, describe_voice_transport

                    audio_source = StreamAudioSource(temp_filename, options="-vn")
                    session.vc.play(audio_source)
                except Exception as play_err:
                    log.error(f"FFmpeg playback error (is ffmpeg installed and on PATH?): {play_err}")
                    # Still stamp the clock: this speaker did take their turn, and
                    # leaving it stale would re-announce their name on the next line.
                    session.last_spoken_time = time.time()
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

                if getattr(audio_source, "frames_sent", 1) == 0:
                    log.error(
                        "TTS SILENT — ffmpeg produced 0 audio frames from the generated MP3 "
                        f"({temp_filename}). edge-tts output or ffmpeg is the problem, not Discord. "
                        f"{describe_voice_transport(session.vc)}"
                    )
                else:
                    log.info(
                        f"TTS spoke {getattr(audio_source, 'seconds_sent', '?')}s of audio. "
                        f"{describe_voice_transport(session.vc)}"
                    )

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

    # ── Slash Command /tts ─────────────────────────────────────────

    def tts_panel_embed(self, guild: discord.Guild, user) -> discord.Embed:
        """The TTS panel embed. Shared by /tts and the panel's Back button."""
        session = self.sessions.get(guild.id) if guild else None
        vc_name = (
            session.vc.channel.name
            if session and session.vc and session.vc.channel
            else None
        )
        voice_display = voice_display_name(self.user_voices.get(user.id, DEFAULT_VOICE))
        if vc_name:
            title = "🎤  TTS System Active"
            desc = (
                f"Franklin is active in **{vc_name}**! 🔊\n\n"
                f"**Your Voice:** {voice_display} 🎙️\n"
                f"**Member Filter:** Active 🔒 *(only members inside the VC are spoken)*\n\n"
                f"• Type in this VC chat to hear it spoken out loud\n"
                f"• **🌐 Language** — change your narrator voice\n"
                f"• **👋 Leave** — disconnect Franklin"
            )
        else:
            title = "⚠️  TTS Not Active"
            desc = (
                "Franklin is not currently connected.\n\n"
                "Run `/tts` from inside a Voice Channel's built-in chat to summon him."
            )
        embed = discord.Embed(title=title, description=desc, colour=0xC9A84C)
        embed.set_footer(text="The Richmen's Estate · TTS System")
        return embed

    @discord.slash_command(
        name="tts",
        description="Summon Franklin for TTS — then change voice or disconnect from the panel.",
    )
    async def tts(self, ctx: discord.ApplicationContext) -> None:
        """Join the caller's voice channel and hand back a control panel.

        This used to take `action` and `language` options. That meant Discord
        showed an argument picker before the command would run at all, and the
        two things people actually want - change my voice, make it leave - were
        buried behind typing option values. The command now takes nothing: it
        joins, and Leave / Language are buttons on the response.
        """
        await ctx.defer(ephemeral=True)
        await self._tts_join_flow(ctx)

    async def _tts_join_flow(self, ctx: discord.ApplicationContext) -> None:
        guild_id = ctx.guild.id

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

        # Check if bot is already connected to voice in this guild
        vc = ctx.guild.voice_client
        if vc and vc.is_connected() and guild_id in self.sessions:
            if vc.channel.id == target_vc.id:
                await ctx.respond(
                    embed=self.tts_panel_embed(ctx.guild, ctx.author),
                    view=TTSControlView(self, ctx.author.id),
                    ephemeral=True,
                )
                log.info(f"✅ [ACTION] /tts: already active for @{ctx.author} in #{target_vc.name}")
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

        user_voice_display = voice_display_name(self.user_voices.get(ctx.author.id, DEFAULT_VOICE))
        await ctx.respond(
            embed=self.tts_panel_embed(ctx.guild, ctx.author),
            view=TTSControlView(self, ctx.author.id),
            ephemeral=True,
        )
        log.info(f"✅ [ACTION] /tts join joined #{target_vc.name} for @{ctx.author} (Voice: {user_voice_display})")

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
