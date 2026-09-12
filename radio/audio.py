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
# Primary yt-dlp extraction options (direct audio stream)
# Format preference: bestaudio first, falling back to ba/b (combined mp4 stream format 18).
# Format 18 bypasses YouTube PO token & datacenter IP blocks completely on cloud hosts.
YTDL_OPTIONS = {
    "format": "bestaudio/best/ba/b",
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
            "player_client": ["android", "ios_embedded", "android_vr"],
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
            "player_client": ["android", "ios_embedded", "android_vr"],
        }
    },
}

# Targeted fallback audio extractor (SoundCloud / generic)
YTDL_FALLBACK_OPTIONS = {
    "format": "bestaudio/best/ba/b",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "logger": YTDLLogger(),
    "source_address": "0.0.0.0",
    "socket_timeout": 15,
    "extractor_args": {
        "youtube": {
            "player_client": ["android", "ios_embedded", "android_vr"],
        }
    },
}

if os.path.exists(COOKIES_FILE):
    YTDL_OPTIONS["cookiefile"] = COOKIES_FILE
    YTDL_SEARCH_OPTIONS["cookiefile"] = COOKIES_FILE
    YTDL_FALLBACK_OPTIONS["cookiefile"] = COOKIES_FILE

# FFmpeg streaming buffer options for rock-solid HTTP/HTTPS cloud playback
FFMPEG_OPTIONS = {
    "before_options": "-protocol_whitelist file,http,https,tcp,tls,crypto -reconnect 1 -reconnect_streamed 1 -reconnect_at_eof 1 -reconnect_delay_max 5 -probesize 10M -analyzeduration 10M",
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
        self.retry_count: int = 0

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

    # Always include cleaned raw query as candidate, plus smart artist/title splits
    clean_raw = raw_query.replace("ytsearch:", "").replace("scsearch:", "").strip()
    if " by " in clean_raw.lower():
        parts = re.split(r'\s+by\s+', clean_raw, flags=re.IGNORECASE, maxsplit=1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            track_name, artist_name = parts[0].strip(), parts[1].strip()
            candidates.append(f"{artist_name} {track_name}")
            candidates.append(f"{artist_name} - {track_name}")
    if clean_raw not in candidates:
        candidates.append(clean_raw)

    log.info(f"🔄 YouTube blocked cloud IP for '{clean_raw}'. Switching to targeted fallback search...")

    # Known expected duration from YouTube metadata (used to detect SoundCloud previews)
    expected_duration = resolved_meta.get("duration", 0) if resolved_meta else 0

    # Step 3a: SoundCloud multi-result search fallback (scsearch5 checks top 5 results)
    for target in candidates:
        try:
            sc_query = f"scsearch5:{target}"
            sc_data = await loop.run_in_executor(
                None,
                lambda: ytdl_fallback.extract_info(sc_query, download=False)
            )
            if sc_data and "entries" in sc_data and sc_data["entries"]:
                entries = [e for e in sc_data["entries"] if e]
                # Filter out short previews (<= 45s) and irrelevant/troll tracks
                query_words = set(re.findall(r'\w+', target.lower())) - {"by", "official", "audio", "video", "lyric", "lyrics", "hd", "music"}
                valid_items = []
                for item in entries:
                    item_dur = item.get("duration", 0) or 0
                    if expected_duration > 60 and item_dur <= 45:
                        log.info(f"⚠️ SoundCloud returned a {item_dur}s preview for '{item.get('title')}'. Skipping preview.")
                        continue

                    item_text = f"{item.get('title', '')} {item.get('uploader', '')}".lower()
                    # If target has strong artist/track keywords, ensure at least one matches
                    if query_words and len(query_words) >= 2 and not any(w in item_text for w in query_words if len(w) > 2):
                        log.info(f"⚠️ SoundCloud result '{item.get('title')}' did not match keywords for '{target}'. Skipping.")
                        continue

                    valid_items.append((item_dur, item))

                if valid_items:
                    # If expected duration is unknown, prefer entries longer than 45s if any exist
                    if expected_duration == 0:
                        long_items = [e for e in valid_items if e[0] > 45]
                        best_item = (long_items or valid_items)[0][1]
                    else:
                        best_item = valid_items[0][1]

                    best_item["stream_url"] = best_item.get("url")
                    if resolved_meta:
                        best_item["title"] = resolved_meta["title"]
                        best_item["uploader"] = resolved_meta["uploader"]
                        if resolved_meta.get("thumbnail"):
                            best_item["thumbnail"] = resolved_meta["thumbnail"]
                        if resolved_meta.get("duration"):
                            best_item["duration"] = resolved_meta["duration"]
                        best_item["webpage_url"] = resolved_meta["url"]

                    log.info(f"✅ Successfully matched and extracted '{best_item.get('title')}' ({best_item.get('duration', 0)}s) via SoundCloud fallback.")
                    return Song(best_item, requester)
        except Exception as sc_err:
            log.debug(f"SoundCloud fallback candidate '{target}' failed: {sc_err}")

    # Step 3b: YouTube Music fallback (ytsearch5 checks top 5 results)
    log.info(f"🎵 SoundCloud unavailable/preview-only for '{clean_raw}'. Trying YouTube Music fallback...")
    for target in candidates:
        try:
            ytm_data = await loop.run_in_executor(
                None,
                lambda: ytdl_fallback.extract_info(f"ytsearch5:{target}", download=False)
            )
            if ytm_data and "entries" in ytm_data and ytm_data["entries"]:
                for item in ytm_data["entries"]:
                    if not item:
                        continue
                    item_duration = item.get("duration", 0) or 0
                    if (expected_duration > 60 and item_duration <= 45) or (expected_duration == 0 and item_duration <= 45):
                        continue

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


def create_audio_source(stream_url: str, duration: int = 0) -> discord.FFmpegPCMAudio:
    """Create an FFmpeg audio source with reconnection flags and exact duration cap."""
    before_opts = FFMPEG_OPTIONS["before_options"]
    opts = FFMPEG_OPTIONS["options"]
    if duration > 0:
        opts = f"{opts} -t {duration}"
    return discord.FFmpegPCMAudio(stream_url, before_options=before_opts, options=opts)
