# ============================================================
#  THE ARCHITECT BOT — radio/audio.py
#  High-performance audio extractor & streaming source for
#  GTA V Radio Station bots (YouTube, SoundCloud, Spotify metadata, URLs)
# ============================================================

import asyncio
import html
import json
import logging
import aiohttp
import discord
from utils import error_codes as codes
import yt_dlp

log = logging.getLogger("architect.radio.audio")

# Prefer native system ffmpeg (e.g. Alpine `apk add ffmpeg`) to avoid stalling on static-ffmpeg
import shutil as _shutil
if not _shutil.which("ffmpeg"):
    try:
        import static_ffmpeg
        static_ffmpeg.add_paths()
    except Exception:
        pass

import os
import re

# Check for optional cookies.txt in project root for authenticated scraping
# Check for optional cookies in environment or cookies.txt in project root
COOKIES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cookies.txt")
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
# Do not pin player_client or force IPv4 (source_address): YouTube bot-checks the forced
# IPv4 route, and pinned clients go stale and return URLs that 403. yt-dlp's defaults work.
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
    "socket_timeout": 20,
    "retries": 3,
    "extractor_retries": 3,
}



# Lightweight flat searcher (extracts YouTube search results without player bot challenges)
YTDL_SEARCH_OPTIONS = {
    "extract_flat": True,
    "skip_download": True,
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "logger": YTDLLogger(),
    "socket_timeout": 12,
    "retries": 2,
    "extractor_retries": 2,
}

# Targeted fallback audio extractor (SoundCloud / generic)
YTDL_FALLBACK_OPTIONS = {
    "format": "bestaudio/best/ba/b",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "logger": YTDLLogger(),
    "socket_timeout": 20,
    "retries": 3,
    "extractor_retries": 3,
}

if os.path.exists(COOKIES_FILE):
    YTDL_OPTIONS["cookiefile"] = COOKIES_FILE
    YTDL_SEARCH_OPTIONS["cookiefile"] = COOKIES_FILE
    YTDL_FALLBACK_OPTIONS["cookiefile"] = COOKIES_FILE

# FFmpeg streaming buffer options for rock-solid HTTP/HTTPS cloud playback.
#
# -rw_timeout is the important one on a cloud host. FFmpegPCMAudio.read() does a
# BLOCKING read on ffmpeg's stdout, so when ffmpeg can neither pull the stream nor
# fail outright — googlevideo stalling a datacenter IP, a half-open TCP connection —
# it writes nothing and never exits, the player thread blocks forever, and the track
# plays silence until the end of time: no sound, no error, no next song. The timeout
# (microseconds) makes ffmpeg give up on a stalled read so the player can recover.
FFMPEG_OPTIONS = {
    "before_options": (
        "-protocol_whitelist file,http,https,tcp,tls,crypto "
        "-rw_timeout 15000000 "
        "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 "
        "-probesize 10M -analyzeduration 10M"
    ),
    "options": "-vn",
}

ytdl = yt_dlp.YoutubeDL(YTDL_OPTIONS)
ytdl_search = yt_dlp.YoutubeDL(YTDL_SEARCH_OPTIONS)
ytdl_fallback = yt_dlp.YoutubeDL(YTDL_FALLBACK_OPTIONS)

MAX_PLAYLIST_SONGS = 100
ytdl_playlist = yt_dlp.YoutubeDL(
    {**YTDL_SEARCH_OPTIONS, "extract_flat": "in_playlist", "noplaylist": False, "playlistend": MAX_PLAYLIST_SONGS}
)




class Song:
    """Represents a song track in the radio queue."""

    def __init__(self, data: dict, requester: discord.Member):
        self.title: str = data.get("title", "Unknown Track")
        self.url: str = data.get("webpage_url") or data.get("url", "")
        self.stream_url: str = data.get("stream_url", "")
        # Search text for songs whose own link cannot be streamed (Spotify, Apple Music)
        self.query: str = data.get("query", "")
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



# Stopwords for keyword relevance matching in SoundCloud fallback
_SC_STOPWORDS = {
    "a", "an", "the", "and", "or", "in", "on", "at", "to", "of", "is",
    "by", "for", "from", "with", "this", "that", "it", "be", "as",
    "ft", "feat", "official", "video", "audio", "lyrics", "lyric",
    "music", "song", "single", "full", "new", "live"
}


def _keywords(text: str) -> set:
    """Extract significant lowercase words from a string for relevance checking."""
    return set(re.findall(r"[a-z0-9]+", text.lower())) - _SC_STOPWORDS


async def extract_song(query: str, requester: discord.Member) -> "Song | None":
    """
    Multi-tier audio extraction pipeline.

    Tier 1 - Flat YouTube pre-search (metadata only, no bot challenge)
    Tier 2 - Direct stream extraction (a pasted link stops here if it fails)
    Tier 3a - SoundCloud scsearch5 fallback (preview filter + keyword guard)
    Tier 3b - ytsearch5 last-resort fallback

    Returns a Song with a valid stream_url, or None on total failure.
    """
    raw_query = query.strip()
    loop = asyncio.get_event_loop()
    is_direct_url = raw_query.startswith("http://") or raw_query.startswith("https://")

    # -------------------------------------------------------
    # Tier 1: Flat pre-search - get canonical YouTube metadata
    #         without triggering player bot detection.
    # -------------------------------------------------------
    yt_title: str = raw_query
    yt_url: str = ""
    yt_duration: int = 0
    yt_thumbnail: str = ""
    yt_uploader: str = "Unknown Artist"

    if not is_direct_url:
        try:
            flat_data = await loop.run_in_executor(
                None,
                lambda: ytdl_search.extract_info(f"ytsearch1:{raw_query}", download=False)
            )
            if flat_data and flat_data.get("entries"):
                entry = flat_data["entries"][0]
                yt_title = entry.get("title") or raw_query
                yt_url = entry.get("url") or entry.get("webpage_url") or ""
                yt_duration = int(float(entry.get("duration") or 0))
                yt_thumbnail = entry.get("thumbnail") or ""
                yt_uploader = entry.get("uploader") or entry.get("channel") or "Unknown Artist"
        except Exception as e:
            log.debug(f"Flat pre-search failed for '{raw_query}': {e}")

    # -------------------------------------------------------
    # Tier 2: Direct full extraction
    # -------------------------------------------------------
    stream_target = raw_query if is_direct_url else (yt_url or f"ytsearch1:{raw_query}")
    stream_url: str = ""

    try:
        yt_data = await loop.run_in_executor(
            None,
            lambda: ytdl.extract_info(stream_target, download=False)
        )
        if yt_data and "entries" in yt_data:
            yt_data = yt_data["entries"][0] if yt_data["entries"] else None
        if yt_data:
            stream_url = yt_data.get("url", "")
            # Enrich metadata from full extraction if flat search did not get it
            if not yt_title or yt_title == raw_query:
                yt_title = yt_data.get("title") or raw_query
            if not yt_url:
                yt_url = yt_data.get("webpage_url") or yt_data.get("url", "")
            if not yt_duration:
                yt_duration = int(float(yt_data.get("duration") or 0))
            if not yt_thumbnail:
                yt_thumbnail = yt_data.get("thumbnail", "")
            if yt_uploader == "Unknown Artist":
                yt_uploader = yt_data.get("uploader") or yt_data.get("channel") or "Unknown Artist"
    except Exception as e:
        log.warning(f"Direct extraction failed for '{raw_query}': {e}")

    if stream_url:
        return Song(
            {
                "title": yt_title,
                "webpage_url": yt_url,
                "stream_url": stream_url,
                "duration": yt_duration,
                "thumbnail": yt_thumbnail,
                "uploader": yt_uploader,
            },
            requester,
        )

    # Searching for the text of a link finds unrelated songs, so a failed link is a failure.
    if is_direct_url:
        return None

    # -------------------------------------------------------
    # Tier 3a: SoundCloud scsearch5 fallback
    # -------------------------------------------------------
    log.info(f"Switching to targeted fallback search for '{raw_query}'...")

    # For SoundCloud fallback, use the cleaned YouTube title if it's Latin-dominant
    # (SoundCloud indexes poorly for Hindi/Japanese/Korean native-script titles → 0 results).
    # If the yt_title is mostly non-Latin, use the original raw_query instead.
    def _is_latin_dominant(text: str) -> bool:
        latin = sum(1 for c in text if ord(c) < 256)
        return (latin / max(len(text), 1)) > 0.6

    if yt_title != raw_query and _is_latin_dominant(yt_title):
        sc_query = clean_song_title(yt_title)
    else:
        sc_query = raw_query
    query_keywords = _keywords(raw_query)

    try:
        sc_flat = await loop.run_in_executor(
            None,
            lambda: ytdl_fallback.extract_info(f"scsearch5:{sc_query}", download=False)
        )
        entries = (sc_flat or {}).get("entries") or []

        for entry in entries:
            sc_title: str = entry.get("title") or ""
            sc_duration: int = int(float(entry.get("duration") or 0))
            sc_url: str = entry.get("url") or entry.get("webpage_url") or ""

            if not sc_url:
                continue

            # Skip previews (SoundCloud Go+ paywall clips <=45s)
            if sc_duration and sc_duration <= 45:
                log.debug(f"SoundCloud preview skipped ({sc_duration}s): '{sc_title}'")
                continue

            # Skip entries with flat-search garbage titles
            if not sc_title or sc_title.lower() in ("videoplayback", "unknown"):
                log.debug(f"SoundCloud flat entry has garbage title '{sc_title}', skipping.")
                continue

            # Skip entries whose URL is already a raw YouTube stream (googlevideo.com)
            # — these appear in SC search results but have no SoundCloud metadata
            if "googlevideo.com" in sc_url:
                log.debug(f"SoundCloud entry is a raw YouTube stream URL, skipping.")
                continue

            # Keyword relevance guard - at least 1 significant keyword must match
            result_keywords = _keywords(sc_title)
            if query_keywords and not (query_keywords & result_keywords):
                log.debug(f"SoundCloud relevance mismatch - skipping: '{sc_title}'")
                continue

            try:
                sc_stream_data = await loop.run_in_executor(
                    None,
                    lambda u=sc_url: ytdl_fallback.extract_info(u, download=False)
                )
                sc_stream_url = (sc_stream_data or {}).get("url", "")

                # Skip if extraction returned a garbage/raw stream title
                sc_extracted_title = (sc_stream_data or {}).get("title") or ""
                if sc_extracted_title.lower() in ("videoplayback", ""):
                    log.debug(f"SoundCloud extraction returned garbage title '{sc_extracted_title}', skipping.")
                    continue

                # Skip if extracted stream is a raw YouTube URL (not a SoundCloud CDN stream)
                if "googlevideo.com" in sc_stream_url:
                    log.debug(f"SoundCloud extracted a raw YouTube stream URL, skipping.")
                    continue

                # Validate extracted stream is not a short preview
                sc_extracted_duration = int(float((sc_stream_data or {}).get("duration") or 0))
                if sc_extracted_duration and sc_extracted_duration <= 45:
                    log.warning(
                        f"SoundCloud returned a {sc_extracted_duration}s preview for '{sc_title}'. Skipping preview."
                    )
                    continue

                if sc_stream_url:
                    # Title priority: YouTube canonical title > SoundCloud flat title > raw query
                    if yt_title and yt_title != raw_query:
                        display_title = yt_title
                    elif sc_title:
                        display_title = sc_title
                    else:
                        display_title = raw_query

                    display_url = yt_url or sc_url
                    display_duration = sc_extracted_duration or yt_duration  # playback is cut at this length
                    display_thumbnail = yt_thumbnail or (sc_stream_data or {}).get("thumbnail", "")
                    display_uploader = (
                        yt_uploader if yt_uploader != "Unknown Artist"
                        else ((sc_stream_data or {}).get("uploader") or "Unknown Artist")
                    )

                    source_label = "targeted fallback" if yt_url else "SoundCloud fallback"
                    log.info(
                        f"Successfully matched and extracted '{display_title}' "
                        f"({display_duration}s) via {source_label}."
                    )
                    return Song(
                        {
                            "title": display_title,
                            "webpage_url": display_url,
                            "stream_url": sc_stream_url,
                            "duration": display_duration,
                            "thumbnail": display_thumbnail,
                            "uploader": display_uploader,
                        },
                        requester,
                    )
            except Exception as sc_err:
                log.debug(f"SoundCloud stream extraction failed for '{sc_title}': {sc_err}")
                continue

    except Exception as e:
        log.debug(f"SoundCloud scsearch5 failed for '{sc_query}': {e}")

    # -------------------------------------------------------
    # Tier 3b: ytsearch5 last-resort fallback
    # -------------------------------------------------------
    log.info(f"SoundCloud unavailable/preview-only for '{raw_query}'. Trying YouTube Music fallback...")

    try:
        yt5_flat = await loop.run_in_executor(
            None,
            lambda: ytdl_fallback.extract_info(f"ytsearch5:{raw_query}", download=False)
        )
        entries = (yt5_flat or {}).get("entries") or []

        for entry in entries:
            # Prefer webpage_url (youtube.com/watch URL) over url which may already
            # be a raw googlevideo.com stream URL giving "videoplayback" on re-extraction
            fb_url = entry.get("webpage_url") or entry.get("url") or ""
            if not fb_url or "googlevideo.com" in fb_url:
                continue
            try:
                fb_data = await loop.run_in_executor(
                    None,
                    lambda u=fb_url: ytdl_fallback.extract_info(u, download=False)
                )
                fb_stream_url = (fb_data or {}).get("url", "")
                if fb_stream_url:
                    fb_title = (fb_data or {}).get("title") or entry.get("title") or raw_query
                    # Skip garbage results
                    if fb_title.lower() == "videoplayback":
                        log.debug(f"Tier 3b garbage result skipped: title={fb_title!r}")
                        continue
                    fb_duration = int(float((fb_data or {}).get("duration") or 0))
                    log.info(f"Last-resort YouTube fallback matched '{fb_title}'.")
                    return Song(
                        {
                            "title": fb_title,
                            "webpage_url": fb_url,
                            "stream_url": fb_stream_url,
                            "duration": fb_duration,
                            "thumbnail": (fb_data or {}).get("thumbnail", ""),
                            "uploader": (fb_data or {}).get("uploader") or "Unknown Artist",
                        },
                        requester,
                    )
            except Exception:
                continue
    except Exception as e:
        log.debug(f"ytsearch5 fallback failed for '{raw_query}': {e}")

    log.error("Failed to extract song metadata from all sources.", extra={"code": codes.SONG_NOT_FOUND})
    return None


_SPOTIFY_LINK = re.compile(r"https?://open\.spotify\.com/(?:intl-[\w-]+/)?(playlist|album|artist|track)/(\w+)")
_APPLE_LINK = re.compile(r"https?://music\.apple\.com/\S+")
# A watch link that merely carries &list= is one song: YouTube adds that to ordinary shares.
_PLAYLIST_LINK = re.compile(r"https?://\S+/(?:playlist\?|(?:sets|playlists?|album)/)")


async def _fetch_page(url: str) -> str:
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout, headers={"User-Agent": "Mozilla/5.0"}) as session:
        async with session.get(url) as resp:
            resp.raise_for_status()
            return await resp.text()


def _page_json(page: str, script_id: str) -> dict:
    return json.loads(re.search(rf'<script[^>]*id="{script_id}"[^>]*>(.*?)</script>', page, re.S)[1])


def _parse_spotify(page: str) -> tuple[str, list[dict]]:
    """Playlist name and tracks from Spotify's public embed page (first 100 songs, no login)."""
    entity = _page_json(page, "__NEXT_DATA__")["props"]["pageProps"]["state"]["data"]["entity"]
    if entity["type"] == "track":
        tracks = [(entity["name"], entity["artists"][0]["name"], entity["duration"], entity["uri"])]
    else:
        tracks = [(t["title"], t["subtitle"], t["duration"], t["uri"]) for t in entity["trackList"]]
    return entity["name"], [
        {
            "title": f"{title} - {artist}",
            "query": f"{title} {artist.split(',')[0]}",
            "webpage_url": f"https://open.spotify.com/track/{uri.rsplit(':', 1)[-1]}",
            "duration": (ms or 0) / 1000,
        }
        for title, artist, ms, uri in tracks
    ]


def _parse_apple(page: str, link: str) -> tuple[str, list[dict]]:
    """Playlist name and tracks from a public Apple Music page."""
    sections = _page_json(page, "serialized-server-data")["data"][0]["data"]["sections"]
    items = [i for s in sections for i in s.get("items") or [] if i.get("artistName") and i.get("title")]
    items = [i for i in items if (i.get("contentDescriptor") or {}).get("kind") == "song"]
    one_song = re.search(r"[?&]i=(\d+)|/song/(?:[^/?]+/)?(\d+)", link)
    if one_song:
        song_id = one_song[1] or one_song[2]
        items = [i for i in items if i["contentDescriptor"]["identifiers"]["storeAdamID"] == song_id][:1]
    name = re.search(r'<meta property="og:title" content="([^"]*)"', page)
    return html.unescape(name[1]).replace("\xa0", " ").removesuffix(" on Apple Music") if name else "Apple Music", [
        {
            "title": f"{i['title']} - {i['artistName']}",
            "query": f"{i['title']} {i['artistName'].split(',')[0]}",
            "webpage_url": i["contentDescriptor"]["url"],
            "duration": (i.get("duration") or 0) / 1000,
        }
        for i in items
    ]


def _parse_flat_playlist(data: dict) -> tuple[str, list[dict]]:
    """Playlist name and tracks from yt-dlp's flat listing (YouTube, YouTube Music, SoundCloud...)."""
    return data.get("title") or "Playlist", [
        {
            # SoundCloud lists links only; the real title arrives when the stream is resolved
            "title": e.get("title") or e["url"].rstrip("/").rsplit("/", 1)[-1].replace("-", " ").title(),
            "webpage_url": e["url"],
            "duration": e.get("duration"),
            "uploader": e.get("uploader") or "Unknown Artist",
        }
        for e in data.get("entries") or []
        if e and e.get("url") and e.get("title") not in ("[Private video]", "[Deleted video]")
    ]


async def extract_songs(query: str, requester: discord.Member) -> "tuple[list[Song], str | None]":
    """
    Resolve a search, song link or playlist link into (songs, playlist name).

    A single song comes back ready to stream, with no playlist name. Playlist songs have
    no stream_url yet: refresh_song_stream() finds it when their turn comes, because
    resolving 100 songs up front takes minutes and the URLs would expire while queued.
    """
    link = query.strip()
    try:
        if spotify := _SPOTIFY_LINK.match(link):
            name, tracks = _parse_spotify(await _fetch_page(f"https://open.spotify.com/embed/{spotify[1]}/{spotify[2]}"))
        elif _APPLE_LINK.match(link):
            name, tracks = _parse_apple(await _fetch_page(link), link)
        elif _PLAYLIST_LINK.match(link):
            data = await asyncio.get_running_loop().run_in_executor(
                None, lambda: ytdl_playlist.extract_info(link, download=False)
            )
            name, tracks = _parse_flat_playlist(data)
        else:
            song = await extract_song(link, requester)
            return ([song] if song else []), None
    except Exception as e:
        log.warning(f"Could not read playlist or link '{link}': {type(e).__name__}: {e}")
        return [], None

    if len(tracks) == 1:
        song = await extract_song(tracks[0].get("query") or tracks[0]["webpage_url"], requester)
        return ([song] if song else []), None
    return [Song(t, requester) for t in tracks[:MAX_PLAYLIST_SONGS]], name


_prefetch_tasks: set[asyncio.Task] = set()


def prefetch_next(queue) -> None:
    """Find the next song's stream while the current one plays, so there is no gap between them."""
    if queue and not queue[0].stream_url:
        task = asyncio.create_task(refresh_song_stream(queue[0]))
        _prefetch_tasks.add(task)  # asyncio keeps only weak references to tasks
        task.add_done_callback(_prefetch_tasks.discard)


async def refresh_song_stream(song: "Song") -> "Song":
    """
    Re-extract a fresh stream URL if the current one is stale or empty.
    If stream_url is already populated, returns immediately without re-extracting.
    """
    if not song:
        return song
    if song.stream_url:
        return song
    if song.url:
        fresh = await extract_song(song.query or song.url, song.requester) or await extract_song(song.title, song.requester)
        if fresh and fresh.stream_url:
            for field in ("title", "url", "stream_url", "duration", "thumbnail", "uploader"):
                setattr(song, field, getattr(fresh, field))
            return song
    return song


class StreamAudioSource(discord.FFmpegPCMAudio):
    """FFmpegPCMAudio that records how much audio it actually handed to Discord.

    "Now playing" only means play() was accepted; it says nothing about whether a
    single PCM frame ever came out of ffmpeg. Without this counter a dead stream and
    a healthy one look identical in the logs, which is exactly how silent playback
    went unnoticed. frames_sent == 0 at the end of a track means ffmpeg never
    produced audio — the stream was unreachable, not merely quiet.
    """

    def __init__(self, source: str, **kwargs) -> None:
        super().__init__(source, **kwargs)
        self.frames_sent: int = 0
        self._first_frame: bytes | None = None

    def prebuffer(self) -> None:
        """Block until audio is ready; run in a thread before play().

        py-cord's player starts its clock before the first read, then rushes out frames
        to make up any wait. Discord drops that burst, so the opening words go missing.
        """
        self._first_frame = super().read()

    def read(self) -> bytes:
        data, self._first_frame = self._first_frame, None
        if data is None:
            data = super().read()
        if data:
            self.frames_sent += 1
        return data

    @property
    def seconds_sent(self) -> float:
        # py-cord delivers one 20ms frame per read
        return round(self.frames_sent * 0.02, 1)


def create_audio_source(stream_url: str, duration: int = 0) -> StreamAudioSource:
    """Create an FFmpeg audio source for voice playback."""
    before_opts = FFMPEG_OPTIONS["before_options"]
    opts = FFMPEG_OPTIONS["options"]
    if duration > 0:
        opts = f"{opts} -t {duration}"
    return StreamAudioSource(stream_url, before_options=before_opts, options=opts)


def describe_voice_transport(voice_client, brief: bool = False) -> str:
    """One-line summary of how this voice connection is actually encrypted.

    brief=True says just "voice connection OK" when encryption is active, for routine
    log lines. Anything unhealthy is always described in full.

    DAVE (Discord's end-to-end voice encryption) is negotiated per connection and
    is invisible at runtime: if the key exchange misbehaves, we encrypt frames that
    no client can decrypt and everything else still looks perfectly healthy.
    """
    try:
        conn = getattr(voice_client, "_connection", None)
        if conn is None:
            return "transport=unknown"
        dave_ver = getattr(conn, "dave_protocol_version", 0)
        has_session = getattr(conn, "dave_session", None) is not None
        mode = getattr(conn, "mode", "?")
        endpoint = getattr(conn, "endpoint", "?")
        if brief and dave_ver and has_session:
            return "voice connection OK"
        return (
            f"transport: mode={mode} endpoint={endpoint} "
            f"dave_protocol={dave_ver}{' (session active)' if has_session else ''}"
        )
    except Exception as exc:
        return f"transport=probe-failed ({exc})"

