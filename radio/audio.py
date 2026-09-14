# ============================================================
#  THE ARCHITECT BOT — radio/audio.py
#  Clean, reliable audio extraction engine
# ============================================================

import asyncio
import logging
import os
import re
from typing import Any
import discord
import yt_dlp

log = logging.getLogger("architect")

# Cookies setup if provided
COOKIES_FILE = os.getenv("YTDLP_COOKIES_FILE", "cookies.txt")

# Standard yt-dlp audio options
YTDL_OPTIONS: dict[str, Any] = {
    "format": "bestaudio/best/ba/b",
    "restrictfilenames": True,
    "noplaylist": True,
    "nocheckcertificate": True,
    "ignoreerrors": False,
    "logtostderr": False,
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch",
    "source_address": "0.0.0.0",
    "socket_timeout": 15,
    "extractor_args": {
        "youtube": {
            "player_client": ["android", "ios_embedded", "android_vr"],
        }
    },
}

# Fallback options for SoundCloud / generic extraction
YTDL_FALLBACK_OPTIONS: dict[str, Any] = {
    "format": "bestaudio/best/ba/b",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "source_address": "0.0.0.0",
    "socket_timeout": 15,
}

if os.path.exists(COOKIES_FILE):
    YTDL_OPTIONS["cookiefile"] = COOKIES_FILE
    YTDL_FALLBACK_OPTIONS["cookiefile"] = COOKIES_FILE

# Clean FFmpeg streaming options for Discord voice
FFMPEG_OPTIONS: dict[str, str] = {
    "before_options": "-protocol_whitelist file,http,https,tcp,tls,crypto -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}

ytdl = yt_dlp.YoutubeDL(YTDL_OPTIONS)
ytdl_fallback = yt_dlp.YoutubeDL(YTDL_FALLBACK_OPTIONS)


class Song:
    """Represents a song track in the music queue."""

    def __init__(self, data: dict, requester: discord.Member):
        self.title: str = data.get("title", "Unknown Track")
        self.url: str = data.get("webpage_url") or data.get("url", "")
        self.stream_url: str = data.get("stream_url", "")
        raw_dur = data.get("duration", 0)
        try:
            self.duration: int = int(float(raw_dur)) if raw_dur else 0
        except (ValueError, TypeError):
            self.duration: int = 0
        self.thumbnail: str = data.get("thumbnail", "")
        self.uploader: str = data.get("uploader", "Unknown Artist")
        self.requester: discord.Member = requester

    @property
    def duration_str(self) -> str:
        """Format seconds into MM:SS or HH:MM:SS."""
        if not self.duration:
            return "Live Stream 🔴"
        mins, secs = divmod(int(self.duration), 60)
        hours, mins = divmod(mins, 60)
        if hours:
            return f"{int(hours):d}:{int(mins):02d}:{int(secs):02d}"
        return f"{int(mins):02d}:{int(secs):02d}"


def clean_query(query: str) -> str:
    """Strip search prefixes and extra whitespace."""
    return query.replace("ytsearch:", "").replace("scsearch:", "").strip()


async def extract_song(query: str, requester: discord.Member) -> Song | None:
    """
    Extracts audio stream metadata using yt-dlp asynchronously.
    First tries YouTube direct extraction, falling back to SoundCloud if needed.
    """
    raw_query = clean_query(query)
    loop = asyncio.get_event_loop()
    is_direct_url = raw_query.startswith("http://") or raw_query.startswith("https://")

    target_query = raw_query if is_direct_url else f"ytsearch1:{raw_query}"

    # Step 1: Attempt YouTube extraction
    try:
        data = await loop.run_in_executor(
            None,
            lambda: ytdl.extract_info(target_query, download=False)
        )
        if data:
            if "entries" in data and data["entries"]:
                data = data["entries"][0]

            if data and data.get("url"):
                data["stream_url"] = data.get("url")
                return Song(data, requester)
    except Exception as e:
        log.debug(f"YouTube extraction notice for '{raw_query}': {e}")

    # Step 2: Fallback to SoundCloud search if YouTube direct extraction fails
    sc_target = raw_query
    if " by " in raw_query.lower():
        parts = re.split(r'\s+by\s+', raw_query, flags=re.IGNORECASE, maxsplit=1)
        if len(parts) == 2:
            sc_target = f"{parts[1].strip()} {parts[0].strip()}"

    log.info(f"Switching to SoundCloud fallback for query: '{sc_target}'")
    try:
        sc_data = await loop.run_in_executor(
            None,
            lambda: ytdl_fallback.extract_info(f"scsearch1:{sc_target}", download=False)
        )
        if sc_data and "entries" in sc_data and sc_data["entries"]:
            item = sc_data["entries"][0]
            if item and item.get("url"):
                item["stream_url"] = item.get("url")
                return Song(item, requester)
    except Exception as sc_err:
        log.debug(f"SoundCloud fallback notice for '{sc_target}': {sc_err}")

    log.error(f"Failed to extract audio track for '{query}'")
    return None


async def refresh_song_stream(song: Song) -> Song:
    """Ensure song stream_url is populated prior to playback."""
    if not song:
        return song
    if song.stream_url:
        return song
    if song.url:
        fresh = await extract_song(song.url, song.requester)
        if fresh and fresh.stream_url:
            return fresh
    return song


def create_audio_source(stream_url: str) -> discord.FFmpegPCMAudio:
    """Creates a clean FFmpegPCMAudio source for Discord voice."""
    before_opts = FFMPEG_OPTIONS["before_options"]
    opts = FFMPEG_OPTIONS["options"]
    return discord.FFmpegPCMAudio(stream_url, before_options=before_opts, options=opts)
