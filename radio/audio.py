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
import re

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


# Regex patterns to clean YouTube title clutter for high-accuracy fallback matching
TITLE_CLEAN_PATTERNS = [
    r'(?i)\s*[\(\[]\s*(?:official\s+(?:music\s+)?(?:video|audio)|music\s+video|lyrics?|lyric\s+video|visualizer|audio|hd|4k|sped\s+up|slowed|full\s+song|video).*?[\)\]]',
    r'(?i)\bofficial\s+(?:music\s+)?video\b',
    r'(?i)\bofficial\s+audio\b',
    r'[\(\[]\s*[\)\]]',
]

def clean_song_title(title: str) -> str:
    """Clean redundant clutter/metadata tags from video title for high-precision search matching."""
    cleaned = title
    for p in TITLE_CLEAN_PATTERNS:
        cleaned = re.sub(p, '', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(' -|')
    return cleaned or title


# Primary yt-dlp extraction options (direct audio stream)
# player_client order: mweb & ios work on cloud/datacenter IPs without Node.js or PO tokens.
# tv_embedded is a fallback that also bypasses bot-detection on cloud IPs.
# web & android are excluded — they require PO tokens or js_runtimes (Node.js) on Render.
YTDL_OPTIONS = {
    "format": "bestaudio/best",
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
    "socket_timeout": 15,
    "extractor_args": {
        "youtube": {
            "player_client": ["mweb", "ios", "tv_embedded"],
        }
    },
}



# Lightweight flat searcher (extracts YouTube search results without player bot challenges)
YTDL_SEARCH_OPTIONS = {
    "extract_flat": True,
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "logger": YTDLLogger(),
    "source_address": "0.0.0.0",
    "socket_timeout": 10,
    "extractor_args": {
        "youtube": {
            "player_client": ["mweb", "ios", "tv_embedded"],
        }
    },
}

# Targeted fallback audio extractor (SoundCloud / generic)
# Format preference: direct MP3/AAC first (stable CDN URLs), HLS only as last resort.
# SoundCloud HLS (.m3u8) segment URLs expire after ~30 min causing mid-song stops.
YTDL_FALLBACK_OPTIONS = {
    "format": "bestaudio[protocol!=m3u8][protocol!=m3u8_native][protocol!=http_dash_segments]/bestaudio/best",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "logger": YTDLLogger(),
    "source_address": "0.0.0.0",
    "socket_timeout": 15,
    "extractor_args": {
        "youtube": {
            "player_client": ["mweb", "ios", "tv_embedded"],
        }
    },
}

if os.path.exists(COOKIES_FILE):
    YTDL_OPTIONS["cookiefile"] = COOKIES_FILE
    YTDL_SEARCH_OPTIONS["cookiefile"] = COOKIES_FILE
    YTDL_FALLBACK_OPTIONS["cookiefile"] = COOKIES_FILE

# FFmpeg streaming buffer options for rock-solid HTTP/HTTPS cloud playback
# NOTE: -reconnect_at_eof is intentionally OMITTED — for finite tracks it causes FFmpeg
# to loop/stop immediately when it reaches the end of buffered data. Only -reconnect 1
# and -reconnect_streamed 1 are used, which handle transient network drops mid-stream.
FFMPEG_OPTIONS = {
    "before_options": "-protocol_whitelist file,http,https,tcp,tls,crypto -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -probesize 10M -analyzeduration 10M",
    "options": "-vn",
}

ytdl = yt_dlp.YoutubeDL(YTDL_OPTIONS)
ytdl_search = yt_dlp.YoutubeDL(YTDL_SEARCH_OPTIONS)
ytdl_fallback = yt_dlp.YoutubeDL(YTDL_FALLBACK_OPTIONS)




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
    Resolves canonical song metadata from YouTube search, then extracts
    audio stream with smart multi-tier fallback so wrong songs are never played.
    """
    raw_query = query.strip()
    loop = asyncio.get_event_loop()
    is_direct_url = raw_query.startswith("http://") or raw_query.startswith("https://")
    resolved_meta = None

    # Step 1: Pre-resolve canonical YouTube search metadata (flat-search)
    # This retrieves the actual video title, artist/uploader, canonical URL, and duration
    # WITHOUT triggering datacenter IP bot detection (bypasses player check entirely).
    if not is_direct_url:
        try:
            search_res = await loop.run_in_executor(
                None,
                lambda: ytdl_search.extract_info(f"ytsearch1:{raw_query}", download=False)
            )
            if search_res and search_res.get("entries"):
                e = search_res["entries"][0]
                resolved_meta = {
                    "title": e.get("title") or raw_query,
                    "uploader": e.get("uploader") or "Unknown Artist",
                    "url": e.get("url") or f"https://www.youtube.com/watch?v={e.get('id')}",
                    "thumbnail": e.get("thumbnail") or "",
                    "duration": e.get("duration") or 0,
                }
                # Use canonical YouTube URL for direct stream extraction
                query = resolved_meta["url"]
            else:
                query = f"ytsearch:{raw_query}"
        except Exception as e:
            log.debug(f"Pre-search metadata resolution failed for '{raw_query}': {e}")
            query = f"ytsearch:{raw_query}"
    else:
        query = raw_query

    # Step 2: Attempt primary direct YouTube audio stream extraction
    try:
        data = await loop.run_in_executor(
            None,
            lambda: ytdl.extract_info(query, download=False)
        )
        if data:
            if "entries" in data:
                if not data["entries"]:
                    data = None
                else:
                    data = data["entries"][0]

        if data and data.get("url"):
            data["stream_url"] = data.get("url")
            # If we resolved cleaner/more complete metadata from pre-search, apply it
            if resolved_meta:
                if not data.get("title") or data.get("title") == raw_query:
                    data["title"] = resolved_meta["title"]
                if not data.get("uploader") or data.get("uploader") == "Unknown Artist":
                    data["uploader"] = resolved_meta["uploader"]
            return Song(data, requester)
    except Exception as e:
        log.debug(f"Direct YouTube audio extraction blocked or failed for '{query}': {e}")

    # Step 3: YouTube stream blocked on datacenter IP -> Targeted high-accuracy fallback
    # Formulate precise search candidate queries using resolved YouTube song title & artist
    candidates = []
    if resolved_meta:
        c_title = clean_song_title(resolved_meta["title"])
        uploader = resolved_meta["uploader"]
        if uploader and uploader.lower() not in c_title.lower() and uploader != "Unknown Artist":
            candidates.append(f"{uploader} {c_title}")
        candidates.append(c_title)
    elif is_direct_url and ("youtube.com" in raw_query or "youtu.be" in raw_query):
        # Resolve YouTube direct URL title via public oEmbed API
        try:
            import urllib.request, json
            oembed_url = f"https://www.youtube.com/oembed?url={raw_query}&format=json"
            req = urllib.request.Request(oembed_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                oe = json.loads(resp.read().decode("utf-8"))
                oe_title = oe.get("title", "")
                oe_author = oe.get("author_name", "")
                resolved_meta = {
                    "title": oe_title,
                    "uploader": oe_author,
                    "url": raw_query,
                    "thumbnail": oe.get("thumbnail_url", ""),
                    "duration": 0,
                }
                c_title = clean_song_title(oe_title)
                if oe_author and oe_author.lower() not in c_title.lower():
                    candidates.append(f"{oe_author} {c_title}")
                candidates.append(c_title)
                log.info(f"Resolved YouTube URL title via public oEmbed: '{oe_title}' by '{oe_author}'")
        except Exception as oe_err:
            log.debug(f"oEmbed title resolution failed: {oe_err}")

    # Always include cleaned raw query as final candidate
    clean_raw = raw_query.replace("ytsearch:", "").replace("scsearch:", "").strip()
    if clean_raw not in candidates:
        candidates.append(clean_raw)

    log.info(f"🔄 YouTube blocked cloud IP for '{clean_raw}'. Switching to targeted fallback search...")

    # Known expected duration from YouTube metadata (used to detect SoundCloud previews)
    expected_duration = resolved_meta.get("duration", 0) if resolved_meta else 0

    # Step 3a: SoundCloud search fallback
    for target in candidates:
        try:
            sc_query = f"scsearch1:{target}"
            sc_data = await loop.run_in_executor(
                None,
                lambda: ytdl_fallback.extract_info(sc_query, download=False)
            )
            if sc_data and "entries" in sc_data and sc_data["entries"]:
                item = sc_data["entries"][0]

                # Reject SoundCloud 30-second previews: SoundCloud returns exactly 30s
                # for songs behind SoundCloud Go+ paywall. If expected_duration is known
                # and the result is ≤35s, it's a preview — skip to next candidate/tier.
                item_duration = item.get("duration", 0) or 0
                if item_duration <= 35 and expected_duration > 60:
                    log.info(f"⚠️ SoundCloud returned a {item_duration}s preview for '{target}' (expected ~{expected_duration}s). Skipping preview.")
                    continue

                item["stream_url"] = item.get("url")
                # Preserve canonical metadata if resolved from YouTube
                if resolved_meta:
                    item["title"] = resolved_meta["title"]
                    item["uploader"] = resolved_meta["uploader"]
                    if resolved_meta.get("thumbnail"):
                        item["thumbnail"] = resolved_meta["thumbnail"]
                    if resolved_meta.get("duration"):
                        item["duration"] = resolved_meta["duration"]
                    item["webpage_url"] = resolved_meta["url"]

                log.info(f"✅ Successfully matched and extracted '{item.get('title')}' via SoundCloud fallback.")
                return Song(item, requester)
        except Exception as sc_err:
            log.debug(f"SoundCloud fallback candidate '{target}' failed: {sc_err}")

    # Step 3b: YouTube Music fallback — ytm works on cloud IPs differently from YouTube
    log.info(f"🎵 SoundCloud unavailable/preview-only for '{clean_raw}'. Trying YouTube Music fallback...")
    for target in candidates:
        try:
            ytm_query = f"https://music.youtube.com/search?q={target.replace(' ', '+')}"
            ytm_data = await loop.run_in_executor(
                None,
                lambda: ytdl_fallback.extract_info(f"ytsearch1:{target}", download=False)
            )
            if ytm_data and "entries" in ytm_data and ytm_data["entries"]:
                item = ytm_data["entries"][0]
                item_duration = item.get("duration", 0) or 0

                # Skip previews from this tier too
                if item_duration <= 35 and expected_duration > 60:
                    continue

                # Full re-extract to get the actual stream URL
                video_url = item.get("url") or item.get("webpage_url") or f"https://www.youtube.com/watch?v={item.get('id', '')}"
                if not video_url:
                    continue

                full_data = await loop.run_in_executor(
                    None,
                    lambda: ytdl.extract_info(video_url, download=False)
                )
                if full_data and full_data.get("url"):
                    full_data["stream_url"] = full_data["url"]
                    if resolved_meta:
                        full_data["title"] = resolved_meta["title"]
                        full_data["uploader"] = resolved_meta["uploader"]
                        if resolved_meta.get("thumbnail"):
                            full_data["thumbnail"] = resolved_meta["thumbnail"]
                        if resolved_meta.get("duration"):
                            full_data["duration"] = resolved_meta["duration"]
                    log.info(f"✅ Successfully matched '{full_data.get('title')}' via YouTube Music fallback.")
                    return Song(full_data, requester)
        except Exception as ytm_err:
            log.debug(f"YouTube Music fallback candidate '{target}' failed: {ytm_err}")

    log.error(f"Failed to extract song metadata for '{raw_query}' from all sources.")
    return None


async def refresh_song_stream(song: Song) -> Song:
    """Re-extract stream URL right before playback if the URL might be expired or stale."""
    if not song:
        return song
    if song.stream_url:
        return song
    if song.url:
        try:
            fresh = await extract_song(song.url, song.requester)
            if fresh and fresh.stream_url:
                return fresh
        except Exception as e:
            log.debug(f"Stream URL refresh notice for '{song.title}': {e}")
    return song


def create_audio_source(stream_url: str) -> discord.FFmpegPCMAudio:
    """Create an FFmpeg audio source with reconnection flags."""
    return discord.FFmpegPCMAudio(stream_url, **FFMPEG_OPTIONS)
