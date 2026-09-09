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
# Check for optional cookies in environment or cookies.txt in project root
COOKIES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cookies.txt")
raw_cookies = os.getenv("YOUTUBE_COOKIES") or os.getenv("COOKIES_TXT")
if raw_cookies:
    try:
        with open(COOKIES_FILE, "w", encoding="utf-8") as f:
            f.write(raw_cookies)
        log.info("Loaded YouTube cookies from YOUTUBE_COOKIES environment variable.")
    except Exception as e:
        log.warning(f"Could not write cookies file from environment: {e}")

class YTDLLogger:
    """Custom yt-dlp logger that intercepts and handles internal warnings/errors cleanly."""
    def debug(self, msg: str):
        pass

    def warning(self, msg: str):
        pass

    def error(self, msg: str):
        # Silence expected YouTube datacenter IP bot-blocks from stdout/stderr since fallback handles them
        if any(term in msg.lower() for term in ("sign in to confirm", "confirm you’re not a bot", "confirm you're not a bot", "bot")):
            log.debug(f"yt-dlp expected bot-check (handled by fallback): {msg}")
        else:
            log.warning(f"yt-dlp error: {msg}")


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
    "logger": YTDLLogger(),
    "default_search": "ytsearch",
    "source_address": "0.0.0.0",  # Bind to IPv4
    "extractor_args": {
        "youtube": {
            # Use Android & iOS mobile client endpoints to minimize datacenter IP bot detection
            "player_client": ["android", "ios", "mweb"],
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


async def extract_song(query: str, requester: discord.Member) -> Song | None:
    """
    Extracts audio stream metadata using yt-dlp asynchronously.
    Supports YouTube URLs, searches, and SoundCloud with automatic fallback.
    """
    raw_query = query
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
        err_msg = str(e).lower()
        # If YouTube blocks cloud/datacenter IP (Sign in to confirm you're not a bot) or 429:
        # Fall back to SoundCloud search seamlessly so playback never breaks!
        if any(term in err_msg for term in ("sign in", "confirm you’re not a bot", "confirm you're not a bot", "bot detection", "429", "too many requests")):
            clean_search = raw_query.replace("ytsearch:", "").strip()
            title_to_search = clean_search

            # If a direct YouTube URL was blocked, resolve its title via YouTube's public oEmbed API
            if clean_search.startswith("http") and ("youtube.com" in clean_search or "youtu.be" in clean_search):
                try:
                    import urllib.request, json
                    oembed_url = f"https://www.youtube.com/oembed?url={clean_search}&format=json"
                    req = urllib.request.Request(oembed_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        oembed_data = json.loads(resp.read().decode("utf-8"))
                        title_to_search = oembed_data.get("title") or clean_search
                        log.info(f"Resolved YouTube URL title via public oEmbed: '{title_to_search}'")
                except Exception as oe_err:
                    log.debug(f"oEmbed resolution failed: {oe_err}")

            log.info(f"🔄 YouTube blocked cloud IP for '{clean_search}'. Switching to SoundCloud for '{title_to_search}'...")
            try:
                sc_query = f"scsearch:{title_to_search}"
                sc_data = await loop.run_in_executor(
                    None,
                    lambda: ytdl.extract_info(sc_query, download=False)
                )
                if sc_data and "entries" in sc_data and sc_data["entries"]:
                    item = sc_data["entries"][0]
                    item["stream_url"] = item.get("url")
                    log.info(f"✅ Successfully extracted '{title_to_search}' via SoundCloud fallback.")
                    return Song(item, requester)
            except Exception as sc_err:
                log.error(f"SoundCloud fallback also failed for '{title_to_search}': {sc_err}")

        log.error(f"Failed to extract song metadata for '{query}': {e}")
        return None


def create_audio_source(stream_url: str) -> discord.FFmpegPCMAudio:
    """Create an FFmpeg audio source with reconnection flags."""
    return discord.FFmpegPCMAudio(stream_url, **FFMPEG_OPTIONS)
