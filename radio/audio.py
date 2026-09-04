# ============================================================
#  THE ARCHITECT BOT — radio/audio.py
#  High-performance audio extractor & streaming source for
#  GTA V Radio Station bots (YouTube, SoundCloud, Spotify metadata, URLs)
# ============================================================

import asyncio
import logging
import discord
import yt_dlp

log = logging.getLogger("architect.radio.audio")

# Bootstrap static-ffmpeg for Linux/Render/Cloud environments
try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
except Exception:
    pass

import os

# Check for optional cookies.txt in project root for authenticated scraping
COOKIES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cookies.txt")

# Optimized yt-dlp extraction options
YTDL_OPTIONS = {
    "format": "bestaudio/best",
    "extractaudio": True,
    "audioformat": "opus",
    "outtmpl": "%(extractor)s-%(id)s-%(title)s.%(ext)s",
    "restrictfilenames": True,
    "noplaylist": True,
    "nocheckcertificate": True,
    "ignoreerrors": False,
    "logtostderr": False,
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch",
    "source_address": "0.0.0.0",  # Bind to IPv4
    "extractor_args": {
        "youtube": {
            # Use mobile client endpoints which do not trigger web bot sign-in blocks
            "player_client": ["ios", "android", "web"],
        }
    },
}

if os.path.exists(COOKIES_FILE):
    YTDL_OPTIONS["cookiefile"] = COOKIES_FILE

# FFmpeg streaming buffer options
FFMPEG_OPTIONS = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn -b:a 128k",
}

ytdl = yt_dlp.YoutubeDL(YTDL_OPTIONS)


class Song:
    """Represents a song track in the radio queue."""

    def __init__(self, data: dict, requester: discord.Member):
        self.title: str = data.get("title", "Unknown Track")
        self.url: str = data.get("webpage_url") or data.get("url", "")
        self.stream_url: str = data.get("stream_url", "")
        self.duration: int = data.get("duration", 0)
        self.thumbnail: str = data.get("thumbnail", "")
        self.uploader: str = data.get("uploader", "Unknown Artist")
        self.requester: discord.Member = requester

    @property
    def duration_str(self) -> str:
        """Format seconds into MM:SS or HH:MM:SS."""
        if not self.duration:
            return "Live Stream 🔴"
        mins, secs = divmod(self.duration, 60)
        hours, mins = divmod(mins, 60)
        if hours:
            return f"{hours:d}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"


async def extract_song(query: str, requester: discord.Member) -> Song | None:
    """
    Extracts audio stream metadata using yt-dlp asynchronously.
    Supports YouTube URLs, searches, and SoundCloud.
    """
    # Direct search prefix for non-URLs to bypass the generic extractor
    if not query.startswith("http://") and not query.startswith("https://"):
        query = f"ytsearch:{query}"
    loop = asyncio.get_event_loop()
    try:
        data = await loop.run_in_executor(
            None,
            lambda: ytdl.extract_info(query, download=False)
        )
        if not data:
            return None

        # If search query, take the first entry
        if "entries" in data:
            if not data["entries"]:
                return None
            data = data["entries"][0]

        # Extract direct stream URL
        stream_url = data.get("url")
        data["stream_url"] = stream_url

        return Song(data, requester)
    except Exception as e:
        log.error(f"Failed to extract song metadata for '{query}': {e}")
        return None


def create_audio_source(stream_url: str) -> discord.FFmpegPCMAudio:
    """Create an FFmpeg audio source with reconnection flags."""
    return discord.FFmpegPCMAudio(stream_url, **FFMPEG_OPTIONS)
