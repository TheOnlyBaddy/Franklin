# ============================================================
#  THE ARCHITECT BOT — cogs/youtube.py
#  YouTube Notifications for The Spotlight section
# ============================================================

import logging
import asyncio
import aiohttp
import feedparser
from datetime import datetime, timedelta, timezone
import discord
from utils import error_codes as codes, errors
import config
from config import Channels, Roles, YouTube
from discord.ext import commands, tasks
from utils.checks import is_staff
import json
import os
import re
import socket
from database.db import get_session
from database.models import PublishedNews
from sqlalchemy import select

log = logging.getLogger("architect.youtube")

# ── Load from environment ─────────────────────────────────────
ROLE_CREATOR_NOTIFICATIONS = Roles.PING_CREATORS or 0

# ── Creator Slogans ───────────────────────────────────────────
CREATOR_SLOGANS = {
    "Manket":          "Hellooo Guyyzzzz!! 🔥 Check out my channel!",
    "KnownasDK":       "Hellooo Habibies!! 🔥 Check out my channel!",
    "TheOnlyBaddy":    "Whatssss Upppp Guyyzzzz!! 🔥 Check out my channel!",
    "CheeseBurglar":   "Hellooo Troublemakers!! 🔥 Check out my channel!",
    "ZaCheeseburglar": "Hellooo Troublemakers!! 🔥 Check out my channel!",
}

# ── Spotlight Creator Metadata & Fallbacks ─────────────────────
CREATOR_SPOTLIGHT_CHANNELS = {
    "Manket": 1488192146619105451,
    "KnownasDK": 1488192168744058921,
    "TheOnlyBaddy": 1488192193138135060,
    "CheeseBurglar": 1553767333565173912,
    "ZaCheeseburglar": 1553767333565173912,
}

CREATOR_USER_IDS = {
    "Manket": 677006435560980491,
    "KnownasDK": 910595004492304424,
    "TheOnlyBaddy": 1425770165802504243,
    "CheeseBurglar": 274101734480019458,
    "ZaCheeseburglar": 274101734480019458,
}

def get_creator_spotlight_channel_id(creator_name: str) -> int:
    """Return the Discord spotlight channel ID for a creator."""
    attr = f"DISCORD_{creator_name.upper()}"
    ch_id = getattr(YouTube, attr, 0)
    if ch_id:
        return ch_id
    for key, cid in CREATOR_SPOTLIGHT_CHANNELS.items():
        if key.lower() == creator_name.lower():
            return cid
    return 0

def get_creator_user_id(creator_name: str) -> int:
    """Return the Discord user ID for a creator."""
    attr = f"USER_{creator_name.upper()}"
    uid = getattr(YouTube, attr, 0)
    if uid:
        return uid
    for key, uid_val in CREATOR_USER_IDS.items():
        if key.lower() == creator_name.lower():
            return uid_val
    return 0

def get_creator_from_member(member: discord.Member) -> str | None:
    """Identify which spotlight creator a Discord member corresponds to, if any."""
    m_id = member.id
    for c_name, uid in CREATOR_USER_IDS.items():
        dyn_uid = getattr(YouTube, f"USER_{c_name.upper()}", 0) or uid
        if dyn_uid and m_id == dyn_uid:
            return "CheeseBurglar" if c_name.lower() in ("cheeseburglar", "zacheeseburglar") else c_name

    m_names = [member.name.lower(), (member.global_name or "").lower(), (member.nick or "").lower(), member.display_name.lower()]
    for c_name in ["Manket", "KnownasDK", "TheOnlyBaddy", "CheeseBurglar"]:
        c_clean = c_name.lower()
        if c_clean == "knownasdk" and any("dk" in x.split() or x in ("dk", "knownasdk", "mohymin") for x in m_names):
            return "KnownasDK"
        if c_clean == "theonlybaddy" and any("baddy" in x for x in m_names):
            return "TheOnlyBaddy"
        if c_clean == "cheeseburglar" and any("cheese" in x or "burglar" in x for x in m_names):
            return "CheeseBurglar"
        if c_clean == "manket" and any("manket" in x for x in m_names):
            return "Manket"
    return None

def sync_youtube_creators() -> None:
    """Re-synchronize CREATORS list with dynamic YouTube discord channel IDs resolved at startup."""
    global CREATORS
    CREATORS.clear()
    CREATORS.extend([
        (
            YouTube.CHANNEL_MANKET,
            "Manket",
            getattr(YouTube, "DISCORD_MANKET", 0),
        ),
        (
            YouTube.CHANNEL_KNOWNASDK,
            "KnownasDK",
            getattr(YouTube, "DISCORD_KNOWNASDK", 0),
        ),
        (
            YouTube.CHANNEL_THEONLYBADDY,
            "TheOnlyBaddy",
            getattr(YouTube, "DISCORD_THEONLYBADDY", 0),
        ),
        (
            YouTube.CHANNEL_CHEESEBURGLAR,
            "CheeseBurglar",
            getattr(YouTube, "DISCORD_CHEESEBURGLAR", 0),
        ),
    ])

# ── Creators ──────────────────────────────────────────────────
# (youtube_channel_id, creator_name, discord_channel_id)
CREATORS: list[tuple[str, str, int]] = []
sync_youtube_creators()

RSS_BASE      = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
POLL_INTERVAL = 2  # minutes (preserves quota & prevents edge CDN 404/429 rate limiting)

# How often the VC scanner is allowed to re-ask YouTube whether a tracked stream
# is still live. The scanner itself ticks every 15s for voice-channel presence;
# this throttle keeps the YouTube traffic (and API quota) sane.
LIVE_RECHECK_SECONDS = 120
# Consecutive "not live" answers needed before a broadcast alert is taken down.
NOT_LIVE_STRIKES_TO_END = 2


async def fetch_youtube_channel_stats(session: aiohttp.ClientSession, channel_id: str) -> dict:
    url = f"https://www.youtube.com/channel/{channel_id}"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept-Language': 'en-US,en;q=0.9'
    }
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=12)) as resp:
            if resp.status == 200:
                html = await resp.text(errors='ignore')
                
                # Extract Avatar
                avatar_url = None
                avatar_marker = '<meta property="og:image" content="'
                avatar_start = html.find(avatar_marker)
                if avatar_start != -1:
                    avatar_end = html.find('"', avatar_start + len(avatar_marker))
                    if avatar_end != -1:
                        avatar_url = html[avatar_start + len(avatar_marker):avatar_end]
                
                # Parse ytInitialData using fast string search & slicing
                json_str = None
                for marker in ["window[\"ytInitialData\"] =", "ytInitialData ="]:
                    start_idx = html.find(marker)
                    if start_idx != -1:
                        sub_html = html[start_idx + len(marker):]
                        end_idx = sub_html.find("</script>")
                        if end_idx != -1:
                            script_content = sub_html[:end_idx].strip()
                            if script_content.endswith(";"):
                                json_str = script_content[:-1].strip()
                            else:
                                json_str = script_content
                            break
                
                subscribers = "N/A"
                videos = "N/A"
                
                if json_str:
                    # Subscriber Count
                    sub_matches = re.findall(r'"subscriberCountText":\s*\{\s*"simpleText":\s*"([^"]+)"', json_str)
                    if sub_matches:
                        subscribers = sub_matches[0]
                    else:
                        sub_matches2 = re.findall(r'"label":\s*"([\d.,]+[KMB]?\s+subscribers?)"', json_str)
                        if sub_matches2:
                            subscribers = sub_matches2[0]
                        else:
                            sub_match3 = re.findall(r'"content":"([^"]+subscribers?)"', json_str, re.IGNORECASE)
                            if sub_match3:
                                subscribers = sub_match3[0]
                            else:
                                sub_match4 = re.search(r'"([^"]*subscribers[^"]*)"', json_str, re.IGNORECASE)
                                if sub_match4:
                                    subscribers = sub_match4.group(1)
                                
                    # Video Count
                    video_matches = re.findall(r'"videoCountText":\s*\{\s*"runs":\s*\[\s*\{\s*"text":\s*"([^"]+)"', json_str)
                    if video_matches:
                        videos = video_matches[0] + " videos"
                    else:
                        video_matches2 = re.search(r'"videoCountText":\s*\{\s*"simpleText":\s*"([^"]+)"', json_str)
                        if video_matches2:
                            videos = video_matches2.group(1)
                        else:
                            vid_match3 = re.findall(r'"content":"([^"]+videos?)"', json_str, re.IGNORECASE)
                            if vid_match3:
                                videos = vid_match3[0]
                            else:
                                vid_match4 = re.search(r'"([^"]*\d+\s+videos[^"]*)"', json_str, re.IGNORECASE)
                                if vid_match4:
                                    videos = vid_match4.group(1)
                else:
                    # Fallback plain HTML regex on a sliced portion of HTML to avoid exponential backtracking
                    sliced_html = html[:100000]
                    sub_matches = re.findall(r'([\d.,]+[KMB]?\s+subscribers)', sliced_html, re.IGNORECASE)
                    if sub_matches:
                        subscribers = sub_matches[0]
                    vid_matches = re.findall(r'([\d.,]+\s+videos)', sliced_html, re.IGNORECASE)
                    if vid_matches:
                        videos = vid_matches[0]
                
                # Cleanup subscriber and video text
                if subscribers and "subscribers" in subscribers.lower():
                    parts = subscribers.split()
                    if parts:
                        subscribers = parts[0]
                if videos and "videos" in videos.lower():
                    parts = videos.split()
                    if parts:
                        videos = parts[0]
                        
                return {
                    "avatar": avatar_url,
                    "subscribers": subscribers,
                    "videos": videos
                }
            else:
                log.warning(f"Error fetching stats for channel {channel_id}: HTTP Status {resp.status}")
    except asyncio.TimeoutError:
        log.warning(f"Error fetching stats for channel {channel_id}: Request timed out (YouTube rate-limited or slow connection)")
    except Exception as e:
        log.error(f"Error fetching stats for channel {channel_id}: {e}")
    
    return {
        "avatar": None,
        "subscribers": "N/A",
        "videos": "N/A"
    }


async def is_video_actively_live(session: aiohttp.ClientSession, video_id: str) -> bool:
    """Accurately check if a specific YouTube video/stream is ACTUALLY, CURRENTLY live right now.
    Returns False for ended broadcasts, past VODs, regular videos, and shorts.
    """
    if not video_id:
        return False
    url = f"https://www.youtube.com/watch?v={video_id}"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept-Language': 'en-US,en;q=0.9'
    }
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=5)) as resp:
            if resp.status == 200:
                html = await resp.text()

                match = re.search(r'ytInitialPlayerResponse\s*=\s*({.+?});', html)
                if not match:
                    match = re.search(r'var ytInitialPlayerResponse\s*=\s*({.+?});', html)

                if match:
                    try:
                        data = json.loads(match.group(1))
                        mr = data.get("microformat", {}).get("playerMicroformatRenderer", {})
                        lbd = mr.get("liveBroadcastDetails", {})
                        vr = data.get("videoDetails", {})
                        ps = data.get("playabilityStatus", {})

                        # If endTimestamp exists, the stream has DEFINITELY ended!
                        if lbd.get("endTimestamp"):
                            return False

                        # If isLiveNow is explicitly False, it is not live!
                        if lbd.get("isLiveNow") is False:
                            return False

                        if lbd.get("isLiveNow") is True or vr.get("isLive") is True:
                            return True

                        if "liveStreamability" in ps and not lbd.get("endTimestamp"):
                            return True
                        return False
                    except Exception:
                        pass

                # Regex fallback
                if re.search(r'"endTimestamp"\s*:\s*"[^"]+"', html):
                    return False

                if re.search(r'"isLiveNow"\s*:\s*false', html, re.IGNORECASE):
                    return False

                if re.search(r'"isLiveNow"\s*:\s*true', html, re.IGNORECASE):
                    return True

                if re.search(r'"isLive"\s*:\s*true', html, re.IGNORECASE) and not re.search(r'"isLive"\s*:\s*false', html, re.IGNORECASE):
                    return True
    except Exception as e:
        log.debug(f"Error checking is_video_actively_live for {video_id}: {e}")
    return False


# ── Liveness results ─────────────────────────────────────────────
# Three states, not two. UNKNOWN means "could not determine right now" and must
# NEVER be treated as "the stream ended": the VC scanner tears a broadcast alert
# down when it believes a stream is over, so collapsing UNKNOWN into NOT_LIVE
# means one timeout or one bot-check page from YouTube silently deletes a live
# alert. That is exactly how this feature used to fail.
LIVE_YES = "live"
LIVE_NO = "not_live"
LIVE_UNKNOWN = "unknown"


async def api_live_status(session: aiohttp.ClientSession, video_id: str) -> str:
    """Authoritative live check via the YouTube Data API (1 quota unit).

    Preferred over scraping the watch page: the API answers from Google's own
    index, so it does not care that we are calling from a datacenter IP, and it
    cannot be fooled by a consent wall or a bot-check interstitial.
    """
    if not video_id or not YouTube.API_KEY:
        return LIVE_UNKNOWN
    try:
        async with session.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "snippet,liveStreamingDetails", "id": video_id, "key": YouTube.API_KEY},
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status != 200:
                log.debug(f"YouTube API live check returned {resp.status} for {video_id}; status unknown.")
                return LIVE_UNKNOWN
            data = await resp.json()
    except Exception as e:
        log.debug(f"YouTube API live check unavailable for {video_id} ({type(e).__name__}: {e}); status unknown.")
        return LIVE_UNKNOWN

    items = data.get("items") or []
    if not items:
        # The API answered and the video is not there: deleted, private or bad id.
        return LIVE_NO

    item = items[0]
    lsd = item.get("liveStreamingDetails") or {}
    broadcast = (item.get("snippet") or {}).get("liveBroadcastContent") or "none"

    if lsd.get("actualEndTime"):
        return LIVE_NO
    if broadcast == "live":
        return LIVE_YES
    if broadcast == "upcoming":
        return LIVE_NO
    if lsd.get("actualStartTime"):
        return LIVE_YES
    return LIVE_NO


async def resolve_live_status(session: aiohttp.ClientSession, video_id: str) -> str:
    """Live status of a video, API first and watch-page scrape second."""
    status = await api_live_status(session, video_id)
    if status != LIVE_UNKNOWN:
        return status
    # No API key, or the API was unreachable. Fall back to the scraper, but note
    # that it cannot tell "ended" from "could not read the page" — it returns
    # False for both — so a False here only ever means UNKNOWN.
    try:
        if await is_video_actively_live(session, video_id):
            return LIVE_YES
    except Exception as e:
        log.debug(f"Watch-page live fallback failed for {video_id}: {e}")
    return LIVE_UNKNOWN


async def detect_video_type(session: aiohttp.ClientSession, entry: dict, video_id: str) -> str:
    media = entry.get("media_group", {})
    duration = ""
    if isinstance(media, dict):
        duration = str(media.get("media_content", [{}])[0].get("duration", ""))
    if duration and duration.isdigit() and int(duration) <= 60:
        return "short"

    # Ask the Data API first. It is authoritative about live status, so a live
    # broadcast is recognised even when the watch-page scrape below would be
    # served a consent wall and fall through to "video".
    if video_id and YouTube.API_KEY:
        if await api_live_status(session, video_id) == LIVE_YES:
            return "live"

    if video_id:
        url = f"https://www.youtube.com/watch?v={video_id}"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept-Language': 'en-US,en;q=0.9'
        }
        try:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status == 200:
                    html = await resp.text()

                    # 1. Check duration first to see if it's a Short (duration <= 60 seconds)
                    dur_ms_match = re.search(r'"approxDurationMs"\s*:\s*"(\d+)"', html)
                    if dur_ms_match:
                        dur_seconds = int(dur_ms_match.group(1)) / 1000.0
                        if 0 < dur_seconds <= 60:
                            return "short"
                    else:
                        dur_sec_match = re.search(r'"lengthSeconds"\s*:\s*"(\d+)"', html)
                        if dur_sec_match:
                            dur_seconds = int(dur_sec_match.group(1))
                            if 0 < dur_seconds <= 60:
                                return "short"

                    # 2. Check if it is ACTUALLY, CURRENTLY a live broadcast
                    match = re.search(r'ytInitialPlayerResponse\s*=\s*({.+?});', html)
                    if not match:
                        match = re.search(r'var ytInitialPlayerResponse\s*=\s*({.+?});', html)

                    if match:
                        try:
                            data = json.loads(match.group(1))
                            mr = data.get("microformat", {}).get("playerMicroformatRenderer", {})
                            lbd = mr.get("liveBroadcastDetails", {})
                            vr = data.get("videoDetails", {})
                            ps = data.get("playabilityStatus", {})

                            # If endTimestamp exists, the stream has ended -> regular video
                            if lbd.get("endTimestamp"):
                                return "video"

                            # If isLiveNow is explicitly False, it is not live -> regular video
                            if lbd.get("isLiveNow") is False:
                                return "video"

                            # Active live indicators
                            if lbd.get("isLiveNow") is True or vr.get("isLive") is True:
                                return "live"

                            if "liveStreamability" in ps and not lbd.get("endTimestamp"):
                                return "live"
                        except Exception:
                            pass

                    # Regex fallback
                    if re.search(r'"endTimestamp"\s*:\s*"[^"]+"', html):
                        return "video"

                    if re.search(r'"isLiveNow"\s*:\s*false', html, re.IGNORECASE):
                        return "video"

                    if re.search(r'"isLiveNow"\s*:\s*true', html, re.IGNORECASE):
                        return "live"

                    if re.search(r'"isLive"\s*:\s*true', html, re.IGNORECASE) and not re.search(r'"isLive"\s*:\s*false', html, re.IGNORECASE):
                        return "live"
        except Exception as e:
            log.warning(f"Error checking watch page for video type detection ({video_id}): {e}")

    # Never guess "live" from title keywords or past broadcast tags! If not confirmed live by YouTube, it is a video.
    return "video"


def extract_greeting(creator_name: str) -> str:
    slogan = CREATOR_SLOGANS.get(creator_name, "")
    if not slogan:
        return "Hello!"
    if "🔥" in slogan:
        return slogan.split("🔥")[0].strip()
    match = re.split(r'([!.?])', slogan)
    if len(match) >= 2:
        return (match[0] + match[1]).strip()
    return slogan


def build_embed(
    creator_name: str,
    video_type: str,
    title: str,
    video_url: str,
    video_id: str,
    thumbnail_url: str,
) -> discord.Embed:
    greeting = extract_greeting(creator_name)
    
    if video_type == "short":
        description = (
            f"{greeting} ⚡ Just posted a new Short go watch it at **{creator_name}**\n\n"
            f"[{title}]({video_url})"
        )
    elif video_type == "live":
        description = (
            f"{greeting} 🔴 is LIVE NOW go watch it at **{creator_name}**\n\n"
            f"[{title}]({video_url})"
        )
    else:
        description = (
            f"{greeting} 🔥 Just posted a new video go watch it at **{creator_name}**\n\n"
            f"[{title}]({video_url})"
        )

    embed = discord.Embed(
        description=description,
        colour=0xFF0000,
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_image(url=thumbnail_url)
    embed.set_footer(
        text="Published",
        icon_url=YouTube.ICON_URL
    )
    return embed


def build_broadcast_alert_embed(
    creator_name: str,
    video_type: str,
    title: str,
    video_url: str,
    video_id: str,
    thumbnail_url: str = "",
    vc_channel: discord.VoiceChannel | None = None,
    vc_members: list[discord.Member] | None = None,
    active_live_streams: dict[str, dict] | None = None,
    is_offline: bool = False,
) -> discord.Embed:
    spotlight_id = Channels.SPOTLIGHT or 1488192121679908915
    spotlight_mention = f"<#{spotlight_id}>"

    green_room_id = Channels.STREAM_GREEN_ROOM or 1488198708842725417
    green_room_mention = f"<#{green_room_id}>"

    yt_logo = getattr(YouTube, "ICON_URL", "") or getattr(config, "YOUTUBE_ICON_URL", "") or "https://raw.githubusercontent.com/Koolson/Qure/master/IconSet/Color/YouTube.png"

    host_id = get_creator_user_id(creator_name)
    host_mention = f"<@{host_id}>" if host_id else f"**{creator_name}**"

    host_spotlight_ch_id = get_creator_spotlight_channel_id(creator_name)
    host_spotlight_mention = f"<#{host_spotlight_ch_id}>" if host_spotlight_ch_id else f"`#{creator_name.lower()}`"

    if is_offline:
        colour = 0x747F8D  # Muted Discord Grey
        header = f"⚪  STREAM OFFLINE · BROADCAST CONCLUDED"
    elif video_type == "live":
        colour = 0xE74C3C  # Vibrant Red
        header = f"🔴  ON AIR | {creator_name.upper()} IS LIVE"
    elif video_type == "short":
        colour = 0xC9A84C  # Gold
        header = f"⚡  NEW SHORT | {creator_name.upper()}"
    else:
        colour = 0xC9A84C  # Gold
        header = f"🎬  NEW BROADCAST | {creator_name.upper()}"

    embed = discord.Embed(
        colour=colour,
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_author(name=header, icon_url=yt_logo)

    # Main stream title hyperlinked
    embed.description = f"### [{title}]({video_url})\n"
    if is_offline:
        embed.description += "*This broadcast has concluded or the streamer has stepped off stage.*"

    # Watch link and host status
    if is_offline:
        watch_link = f"▶️ **[Watch Stream Replay on YouTube]({video_url})**"
        host_status = "*(Offline ⚪)*"
    elif video_type == "live":
        watch_link = f"▶️ **[Watch Stream Live on YouTube]({video_url})**"
        host_status = "*(Online 🔴)*"
    elif video_type == "short":
        watch_link = f"📱 **[Watch Short on YouTube]({video_url})**"
        host_status = "*(Online 🔴)*"
    else:
        watch_link = f"▶️ **[Watch Video on YouTube]({video_url})**"
        host_status = "*(Online 🔴)*"

    # Field 1: Broadcast Details
    details_lines = [
        f"• **Streamer:** {host_mention} {host_status}",
        f"• **Spotlight Channel:** {host_spotlight_mention}",
        f"• **Broadcast Link:** {watch_link}",
    ]
    embed.add_field(name="📺  Broadcast Details", value="\n".join(details_lines), inline=False)

    # Field 2: On-Air Voice Suite
    if is_offline:
        embed.add_field(
            name="🎙️  On-Air Voice Suite (Offline)",
            value="• **Status:** ⚪ Stream concluded · Voice stage offline",
            inline=False,
        )
    else:
        if vc_channel:
            vc_mention = vc_channel.mention
            members_list = vc_members if vc_members is not None else vc_channel.members
        else:
            vc_mention = "`🎙️ Broadcast Voice Suite`"
            members_list = []

        formatted_members = []
        if members_list:
            for m in members_list:
                c_name = get_creator_from_member(m)
                is_host = (
                    (m.id and host_id and m.id == host_id)
                    or (c_name and c_name.lower() == creator_name.lower())
                )
                if is_host:
                    formatted_members.append(
                        f"🔴 {m.mention} *(Host · Online 🔴)* · {host_spotlight_mention} · [Watch Stream]({video_url})"
                    )
                elif c_name:
                    other_ch_id = get_creator_spotlight_channel_id(c_name)
                    other_ch_mention = f"<#{other_ch_id}>" if other_ch_id else f"`#{c_name.lower()}`"
                    other_stream = active_live_streams.get(c_name) if active_live_streams else None
                    if other_stream and other_stream.get("video_url"):
                        formatted_members.append(
                            f"🎙️ {m.mention} *(Spotlight · Also Live! 🔴)* · {other_ch_mention} · [Watch Stream]({other_stream['video_url']})"
                        )
                    else:
                        formatted_members.append(
                            f"🎙️ {m.mention} *(Spotlight)* · {other_ch_mention}"
                        )
                else:
                    formatted_members.append(f"🎧 {m.mention}")

        if formatted_members:
            vc_val = f"• **Suite:** {vc_mention}\n" + "\n".join(f"• {m_str}" for m_str in formatted_members)
        else:
            vc_val = f"• **Suite:** {vc_mention}\n• *No active members on stage currently*"

        embed.add_field(
            name=f"🎙️  On-Air Voice Suite ({len(members_list)})",
            value=vc_val,
            inline=False,
        )

    # Field 3: Join The Stream Waiting Room
    if is_offline:
        join_msg = (
            f"The broadcast stage is currently offline. Wait in {green_room_mention} "
            f"(`Stream Green Room`) for the next live broadcast!"
        )
    else:
        join_msg = (
            f"Want to join the stream voice channel? Wait in {green_room_mention} "
            f"(`Stream Green Room`) for an invite from the hosts!"
        )
    embed.add_field(name="🚪  Join The Stream", value=join_msg, inline=False)

    # Field 4: The Spotlight Directory
    embed.add_field(
        name="✨  The Spotlight Directory",
        value=f"Visit {spotlight_mention} for live stats & partner channels.",
        inline=False,
    )

    # Footer
    footer_mode = "Broadcast Concluded" if is_offline else "Broadcast House"
    embed.set_footer(
        text=f"The Richmen's Estate · {footer_mode} · {creator_name}",
        icon_url=yt_logo,
    )

    return embed


class YouTubeCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._last_seen: dict[str, str] = {}
        self._seeded: bool = False
        self._seeding_complete: bool = False
        self._active_live_alerts: dict[str, dict] = {}
        self._active_live_streams: dict[str, dict] = {}
        # Why each creator's broadcast alert is currently not being dispatched.
        # Used to log a blocked dispatch once instead of every 15s tick.
        self._dispatch_block_reasons: dict[str, str] = {}

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self._seeded:
            self.bot.loop.create_task(self._seed_feeds())
            self.bot.loop.create_task(self._cleanup_stale_broadcast_alerts())
            self._seeded = True
        if not self.youtube_poll.is_running():
            self.youtube_poll.start()
        if not self.broadcast_vc_scanner.is_running():
            self.broadcast_vc_scanner.start()
        if not self.spotlight_updater.is_running():
            self.spotlight_updater.start()

    def cog_unload(self):
        self.youtube_poll.cancel()
        self.broadcast_vc_scanner.cancel()
        self.spotlight_updater.cancel()

    async def _fetch_latest_videos(self, session: aiohttp.ClientSession, yt_channel_id: str) -> list[dict]:
        """Fetch the latest videos for a YouTube channel using Data API v3 if key exists, otherwise fallback to RSS."""
        api_key = YouTube.API_KEY
        if api_key:
            # Map channel ID (UC...) to Uploads Playlist ID (UU...)
            playlist_id = yt_channel_id
            if len(yt_channel_id) > 2 and yt_channel_id.startswith("UC"):
                playlist_id = "UU" + yt_channel_id[2:]
            
            url = "https://www.googleapis.com/youtube/v3/playlistItems"
            params = {
                "part": "snippet,contentDetails",
                "maxResults": 5,
                "playlistId": playlist_id,
                "key": api_key
            }
            try:
                async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        items = data.get("items", [])
                        videos = []
                        for item in items:
                            snippet = item.get("snippet", {})
                            content_details = item.get("contentDetails", {})
                            video_id = content_details.get("videoId")
                            title = snippet.get("title", "New Video")
                            if video_id:
                                videos.append({
                                    "yt_videoid": video_id,
                                    "title": title,
                                    "link": f"https://www.youtube.com/watch?v={video_id}",
                                    "media_group": {} # API doesn't return duration, so we use fallback watch page parsing
                                })
                        if videos:
                            return videos
                    else:
                        log.debug(f"YouTube Data API returned status {resp.status} for {yt_channel_id}; falling back to RSS feed.")
            except (aiohttp.ClientConnectorError, aiohttp.ServerConnectionError, socket.gaierror, asyncio.TimeoutError) as e:
                err_detail = str(e).strip() or type(e).__name__
                log.debug(f"YouTube Data API temporary network blip ({err_detail}). Using RSS fallback.")
            except Exception as e:
                err_detail = str(e).strip() or type(e).__name__
                log.debug(f"YouTube Data API request notice for {yt_channel_id} ({err_detail}). Using RSS fallback.")
        
        # Fallback to RSS feed
        url = RSS_BASE.format(yt_channel_id)
        rss_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept': 'application/rss+xml, application/xml, text/xml, */*'
        }
        try:
            async with session.get(url, headers=rss_headers, timeout=aiohttp.ClientTimeout(total=12)) as resp:
                if resp.status == 200:
                    text = await resp.text()
                    feed = feedparser.parse(text)
                    videos = []
                    for entry in feed.entries:
                        video_id = entry.get("yt_videoid", "")
                        title = entry.get("title", "New Video")
                        if video_id:
                            videos.append({
                                "yt_videoid": video_id,
                                "title": title,
                                "link": entry.get("link", f"https://www.youtube.com/watch?v={video_id}"),
                                "media_group": entry.get("media_group", {})
                            })
                    return videos
                else:
                    log.debug(f"RSS feed returned status {resp.status} for {yt_channel_id}")
        except (aiohttp.ClientConnectorError, aiohttp.ServerConnectionError, socket.gaierror, asyncio.TimeoutError) as e:
            err_detail = str(e).strip() or type(e).__name__
            log.debug(f"RSS feed network notice for {yt_channel_id} ({err_detail}), will retry next cycle.")
            return None
        except Exception as e:
            err_detail = str(e).strip() or type(e).__name__
            log.debug(f"RSS feed notice for {yt_channel_id}: {err_detail}")
            return None
            
        return []

    async def _seed_feeds(self) -> None:
        log.info("Seeding YouTube feeds...")
        SEED_RETRY_DELAYS = [5, 15, 30]  # seconds between retries
        async with aiohttp.ClientSession() as session:
            for yt_id, name, _ in CREATORS:
                entries = None
                for attempt, delay in enumerate([0] + SEED_RETRY_DELAYS, start=1):
                    if delay:
                        log.warning(f"  ⏳  Retrying seed for {name} in {delay}s (attempt {attempt}/{len(SEED_RETRY_DELAYS) + 1})...")
                        await asyncio.sleep(delay)
                    try:
                        entries = await self._fetch_latest_videos(session, yt_id)
                        if entries is not None:
                            break
                    except Exception as e:
                        log.warning(f"  ⚠️  Seed attempt {attempt} failed for {name}: {e}")

                if entries is not None:
                    if entries:
                        vid_id = entries[0].get("yt_videoid", "")
                        if vid_id:
                            async with await get_session() as db_session:
                                known = set((await db_session.scalars(
                                    select(PublishedNews.article_id).where(PublishedNews.game == f"yt:{name}")
                                )).all())
                                published = entries[0].get("published_parsed")
                                age = datetime.now(timezone.utc) - datetime(*published[:6], tzinfo=timezone.utc) if published else None
                                if known and vid_id not in known and age is not None and age < timedelta(days=7):
                                    self._last_seen[yt_id] = ""  # published while Franklin was off: the next check announces it
                                    log.info(f"  ✅  Seeded {name}: {vid_id} is new")
                                    continue

                                self._last_seen[yt_id] = vid_id
                                log.info(f"  ✅  Seeded {name}: {vid_id}")
                                # Ensure it is stored in database as published to prevent duplicates on reboot
                                if vid_id not in known:
                                    news = PublishedNews(game=f"yt:{name}", article_id=vid_id)
                                    db_session.add(news)
                                    await db_session.commit()
                        else:
                            log.warning(f"  ⚠️   Could not extract video ID for {name}")
                    else:
                        self._last_seen[yt_id] = ""
                        log.info(f"  ✅  Seeded {name}: Channel active (0 uploads currently)")
                else:
                    log.error(f"  ❌  Seed failed for {name} after {len(SEED_RETRY_DELAYS) + 1} attempts — YouTube may be unreachable", extra={"code": codes.NETWORK_DOWN})
                await asyncio.sleep(1)

        # Prune YouTube database records older than 30 days to keep Supabase free tier usage tiny
        try:
            from sqlalchemy import delete
            cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)
            async with await get_session() as db_session:
                stmt = delete(PublishedNews).where(
                    PublishedNews.game.like("yt:%"),
                    PublishedNews.published_at < cutoff
                )
                await db_session.execute(stmt)
                await db_session.commit()
                log.info("Pruned YouTube database records older than 30 days.")
        except Exception as prune_err:
            log.warning(f"Failed to prune old YouTube database records: {prune_err}")

        self._seeding_complete = True
        log.info("YouTube feeds seeded.")

    async def _cleanup_stale_broadcast_alerts(self) -> None:
        """Purge any stale, ended, empty (0 members), or foreign server broadcast alert messages from #broadcast-alerts."""
        try:
            await self.bot.wait_until_ready()
            await asyncio.sleep(5)
            broadcast_ch_id = Channels.BROADCAST_ALERTS
            if not broadcast_ch_id:
                return
            broadcast_ch = self.bot.get_channel(broadcast_ch_id)
            if not broadcast_ch:
                return

            estate_guild = self.bot.get_guild(config.GUILD_ID) or (broadcast_ch.guild if broadcast_ch.guild.id == config.GUILD_ID else None)
            if not estate_guild:
                return

            estate_vc_ids = {vc.id for vc in estate_guild.voice_channels}

            async with aiohttp.ClientSession() as session:
                async for msg in broadcast_ch.history(limit=25):
                    if msg.author.id != self.bot.user.id or not msg.embeds:
                        continue
                    embed = msg.embeds[0]
                    # If this message was already properly converted to an offline notice, preserve it
                    if embed.author and "STREAM OFFLINE" in (embed.author.name or ""):
                        continue
                    should_delete = False
                    reason = ""

                    for field in embed.fields:
                        if "On-Air Voice Suite" in field.name:
                            # 1. Stale alert with 0 members
                            if "(0)" in field.name or "No active members on stage currently" in (field.value or ""):
                                should_delete = True
                                reason = "0 active members on stage"
                                break

                            # 2. Foreign server voice channel
                            mentioned_ids = [int(cid) for cid in re.findall(r"<#(\d+)>", field.value or "")]
                            if mentioned_ids and not any(cid in estate_vc_ids for cid in mentioned_ids):
                                should_delete = True
                                reason = f"foreign server VC (IDs: {mentioned_ids})"
                                break
                            elif "M.&.G" in (field.value or ""):
                                should_delete = True
                                reason = "foreign category M.&.G"
                                break

                    # 3. Check if stream has ended on YouTube
                    if not should_delete and embed.author and "LIVE" in (embed.author.name or ""):
                        vid_matches = re.findall(r'watch\?v=([a-zA-Z0-9_-]{11})', embed.description or "")
                        if not vid_matches:
                            for field in embed.fields:
                                vid_matches = re.findall(r'watch\?v=([a-zA-Z0-9_-]{11})', field.value or "")
                                if vid_matches:
                                    break
                        if vid_matches:
                            vid = vid_matches[0]
                            is_live = await is_video_actively_live(session, vid)
                            if not is_live:
                                should_delete = True
                                reason = f"YouTube stream ({vid}) is no longer live"

                    if should_delete:
                        log.warning(f"Purging stale/ended broadcast alert message {msg.id}: {reason}")
                        try:
                            await msg.delete()
                        except Exception as e:
                            log.warning(f"Failed to delete stale alert message {msg.id}: {e}")
        except Exception as err:
            log.warning(f"Error checking stale broadcast alerts: {err}")

    async def _mark_stream_offline(self, creator_name: str, reason: str = "Stream concluded") -> None:
        """Mark an active live broadcast alert in #broadcast-alerts as offline."""
        alert_info = self._active_live_alerts.pop(creator_name, None)
        if not alert_info:
            return

        msg: discord.Message = alert_info.get("message")
        if not msg:
            return

        try:
            offline_embed = build_broadcast_alert_embed(
                creator_name=alert_info["creator_name"],
                video_type=alert_info.get("video_type", "live"),
                title=alert_info.get("title", ""),
                video_url=alert_info.get("video_url", ""),
                video_id=alert_info.get("video_id", ""),
                thumbnail_url=alert_info.get("thumbnail_url", ""),
                vc_channel=None,
                vc_members=[],
                active_live_streams=self._active_live_streams,
                is_offline=True,
            )
            await msg.edit(content=None, embed=offline_embed)
            log.info(f"⚪ Marked broadcast alert as offline for {creator_name} ({reason}).")
        except discord.NotFound:
            pass
        except Exception as err:
            log.warning(f"Failed to update broadcast alert to offline for {creator_name}: {err}")

    async def _end_live_stream(self, creator_name: str) -> None:
        """Clean up ended live stream and transition broadcast alert message to offline status."""
        log.info(f"🎬 Live stream ended for {creator_name}.")
        self._active_live_streams.pop(creator_name, None)
        await self._mark_stream_offline(creator_name, reason="Live stream ended")

    @tasks.loop(minutes=POLL_INTERVAL)
    async def youtube_poll(self) -> None:
        if not self._seeding_complete:
            return
        async with aiohttp.ClientSession() as session:
            for yt_id, name, discord_ch_id in CREATORS:
                try:
                    await self._check_and_post(session, yt_id, name, discord_ch_id)
                except Exception as e:
                    log.error(f"Poll error for {name}: {e}")
                await asyncio.sleep(1)

    @tasks.loop(minutes=30)
    async def spotlight_updater(self) -> None:
        try:
            target_channel = self.bot.get_channel(Channels.SPOTLIGHT)
            if not target_channel:
                return

            # Find the bot's directory message
            directory_msg = None
            async for msg in target_channel.history(limit=50):
                if msg.author == self.bot.user and len(msg.embeds) >= 3:
                    if msg.embeds[0].title and ("SPOTLIGHT" in msg.embeds[0].title or "DIRECTORY" in msg.embeds[0].title):
                        directory_msg = msg
                        break

            if not directory_msg:
                return

            log.info("Refreshing Spotlight Directory live statistics in background...")
            
            # Fetch fresh statistics
            creator_stats = {}
            async with aiohttp.ClientSession() as session:
                tasks = [fetch_youtube_channel_stats(session, yt_id) for yt_id, _, _ in CREATORS]
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for (yt_id, name, _), res in zip(CREATORS, results):
                    if isinstance(res, dict):
                        creator_stats[name] = res
                    else:
                        creator_stats[name] = {"avatar": None, "subscribers": "N/A", "videos": "N/A"}

            # Build new embeds list based on the existing message embeds structure to preserve descriptions but update stats
            new_embeds = []
            
            # 1. First embed is unchanged
            new_embeds.append(directory_msg.embeds[0])

            # 2. Update creator embeds
            idx = 1
            for yt_id, name, discord_ch_id in CREATORS:
                if idx >= len(directory_msg.embeds) - 1:
                    break
                
                old_embed = directory_msg.embeds[idx]
                stats = creator_stats.get(name, {"avatar": None, "subscribers": "N/A", "videos": "N/A"})
                avatar = stats.get("avatar") or (old_embed.thumbnail.url if old_embed.thumbnail else None)
                subs = stats.get("subscribers", "N/A")
                vids = stats.get("videos", "N/A")
                ch_id = discord_ch_id or getattr(YouTube, f"DISCORD_{name.upper()}", 0)
                if not ch_id and target_channel and target_channel.guild:
                    g = target_channel.guild
                    ch_match = discord.utils.get(g.text_channels, name=name.lower()) or discord.utils.get(g.text_channels, name=f"🔴・{name.lower()}") or discord.utils.get(g.channels, name=name.lower())
                    if ch_match:
                        ch_id = ch_match.id
                ch_mention = f"<#{ch_id}>" if ch_id else "Not Configured"
                yt_url = f"https://www.youtube.com/channel/{yt_id}"
                slogan = CREATOR_SLOGANS.get(name, "A brand new video has landed! Check it out below.")

                # Rebuild description with new stats
                new_desc = (
                    f"*{slogan}*\n\n"
                    f"📊  **CHANNEL STATISTICS**\n"
                    f"• **Subscribers:** `{subs}`\n"
                    f"• **Total Uploads:** `{vids}`\n\n"
                    f"🌐  **ESTATE INTERACTION**\n"
                    f"• **Notification Logs:** {ch_mention}\n"
                    f"• **Direct Link:** [YouTube Channel]({yt_url})"
                )

                new_embed = discord.Embed(
                    title=old_embed.title,
                    description=new_desc,
                    colour=old_embed.colour,
                )
                if avatar:
                    new_embed.set_thumbnail(url=avatar)
                new_embed.set_footer(
                    text=f"Featured Creator · {name}",
                    icon_url=YouTube.ICON_URL
                )
                
                new_embeds.append(new_embed)
                idx += 1

            # 3. Add closing embed
            new_embeds.append(directory_msg.embeds[-1])

            # Edit the message
            await directory_msg.edit(embeds=new_embeds)
            log.info("Spotlight Directory statistics successfully updated in background.")

        except Exception as e:
            log.error(f"Error in spotlight live stats updater loop: {e}")

    def _get_streamer_vc(self, guild: discord.Guild, creator_name: str) -> discord.VoiceChannel | None:
        """Find the active Voice Channel where the streamer is currently connected in The Richmen's Estate."""
        if not guild:
            return None

        # Strictly restrict to The Richmen's Estate guild only
        if getattr(config, "GUILD_ID", None) and guild.id != config.GUILD_ID:
            return None

        creator_user_ids = {
            "Manket": YouTube.USER_MANKET,
            "KnownasDK": YouTube.USER_KNOWNASDK,
            "TheOnlyBaddy": YouTube.USER_THEONLYBADDY,
            "CheeseBurglar": YouTube.USER_CHEESEBURGLAR,
            "ZaCheeseburglar": YouTube.USER_CHEESEBURGLAR,
        }
        target_id = creator_user_ids.get(creator_name)

        c_clean = creator_name.lower().replace(" ", "").replace("_", "").replace("-", "")

        for vc in guild.voice_channels:
            if not vc.members:
                continue

            # 1. Match by Discord User ID
            if target_id and any(m.id == target_id for m in vc.members):
                return vc

            # 2. Match by Member names / nicknames / creator aliases
            for m in vc.members:
                m_names = [
                    m.name.lower(),
                    (m.global_name or "").lower(),
                    (m.nick or "").lower(),
                    m.display_name.lower(),
                ]
                if any(c_clean in n.replace(" ", "").replace("_", "").replace("-", "") for n in m_names):
                    return vc
                if creator_name.lower() in ("zacheeseburglar", "cheeseburglar") and any(
                    "cheeseburglar" in x or "zacheese" in x for x in m_names
                ):
                    return vc
                if creator_name.lower() == "knownasdk" and any("dk" in x.split() or x in ("dk", "knownasdk", "mohymin") for x in m_names):
                    return vc
                if creator_name.lower() == "theonlybaddy" and any("baddy" in x for x in m_names):
                    return vc
                if creator_name.lower() == "manket" and any("manket" in x for x in m_names):
                    return vc

        return None

    def _is_streamer_in_live_stage(self, guild: discord.Guild, creator_name: str) -> bool:
        """Verify if the given creator/streamer is actively in a broadcast voice channel in The Richmen's Estate."""
        vc = self._get_streamer_vc(guild, creator_name)
        return vc is not None and len(vc.members) > 0

    def _dispatch_blocked(self, creator_name: str, reason: str) -> bool:
        """Record and return the reason a broadcast alert was not dispatched.

        Every one of these conditions used to be a bare `return False`. The VC
        scanner calls the dispatcher every 15 seconds, so a feature that stopped
        at any of them produced no log output whatsoever and looked like it
        simply did not exist. Logged once per reason-change so a stream waiting
        for its host to join voice does not write four lines a minute.
        """
        if self._dispatch_block_reasons.get(creator_name) != reason:
            self._dispatch_block_reasons[creator_name] = reason
            log.info(f"📡 Broadcast alert for {creator_name} not sent — {reason}")
        return False

    async def _dispatch_broadcast_alert(self, creator_name: str, guild: discord.Guild | None = None) -> bool:
        """Check if a live creator is in a VC in The Richmen's Estate and dispatch the Broadcast Alert to #broadcast-alerts."""
        stream_info = self._active_live_streams.get(creator_name)
        if not stream_info:
            return self._dispatch_blocked(creator_name, "no live stream is being tracked for this creator")

        if stream_info.get("posted_broadcast"):
            return False  # already on air; not a failure, nothing to report

        broadcast_ch_id = Channels.BROADCAST_ALERTS
        if not broadcast_ch_id:
            return self._dispatch_blocked(
                creator_name,
                "Channels.BROADCAST_ALERTS is not set — create a #broadcast-alerts "
                "channel or set CHANNEL_BROADCAST_ALERTS in the environment",
            )

        broadcast_ch = self.bot.get_channel(broadcast_ch_id)
        if not broadcast_ch:
            return self._dispatch_blocked(
                creator_name,
                f"the alerts channel {broadcast_ch_id} is not in the bot's cache "
                f"(wrong id, or the bot cannot see that channel)",
            )

        # Strictly enforce The Richmen's Estate guild only
        estate_guild = self.bot.get_guild(config.GUILD_ID) or (
            broadcast_ch.guild if broadcast_ch.guild.id == config.GUILD_ID else None
        )
        if not estate_guild:
            return self._dispatch_blocked(
                creator_name, f"the Estate guild {config.GUILD_ID} is not in the bot's cache"
            )

        streamer_vc = self._get_streamer_vc(estate_guild, creator_name)
        if not streamer_vc:
            return self._dispatch_blocked(
                creator_name,
                "the streamer is live on YouTube but is not in any Estate voice "
                "channel yet — the alert will fire as soon as they join",
            )

        try:
            b_embed = build_broadcast_alert_embed(
                creator_name=creator_name,
                video_type="live",
                title=stream_info["title"],
                video_url=stream_info["video_url"],
                video_id=stream_info["video_id"],
                thumbnail_url=stream_info.get("thumbnail_url", ""),
                vc_channel=streamer_vc,
                vc_members=streamer_vc.members,
                active_live_streams=self._active_live_streams,
                is_offline=False,
            )
            pings = []
            ping_role_id = getattr(Roles, "PING_CREATORS", None) or getattr(Roles, "CREATOR", None)
            if ping_role_id:
                pings.append(f"<@&{ping_role_id}>")
            b_content = " ".join(pings) if pings else None

            b_msg = await broadcast_ch.send(
                content=b_content,
                embed=b_embed,
                allowed_mentions=discord.AllowedMentions(roles=True, users=True),
            )
            stream_info["posted_broadcast"] = True
            self._active_live_alerts[creator_name] = {
                "message": b_msg,
                "creator_name": creator_name,
                "video_type": "live",
                "title": stream_info["title"],
                "video_url": stream_info["video_url"],
                "video_id": stream_info["video_id"],
                "thumbnail_url": stream_info.get("thumbnail_url", ""),
                "vc_channel_id": streamer_vc.id,
            }
            self._dispatch_block_reasons.pop(creator_name, None)
            log.info(f"📡  Live broadcast alert dispatched for {creator_name} in #{streamer_vc.name} to #{broadcast_ch.name}")
            return True
        except Exception as b_err:
            log.error(f"Failed to post broadcast alert for {creator_name}: {b_err}")
            return False

    @tasks.loop(seconds=15)
    async def broadcast_vc_scanner(self) -> None:
        """Actively scan voice channels in The Richmen's Estate every 15s for live creators."""
        if not self._active_live_streams:
            return
        estate_guild = self.bot.get_guild(config.GUILD_ID)
        now = datetime.now(timezone.utc)
        async with aiohttp.ClientSession() as session:
            for creator_name, stream_info in list(self._active_live_streams.items()):
                # 1. Re-verify the stream is still live on YouTube — but throttled.
                #    This loop runs every 15s because VC presence has to be picked
                #    up quickly, and that check is free (it reads the local member
                #    cache). Asking YouTube is not free: at 15s it burns ~5.7k API
                #    quota units a day per live creator and, when falling back to
                #    the scraper, looks enough like a bot to get served a captcha.
                video_id = stream_info.get("video_id")
                last_check = stream_info.get("last_live_check")
                due = last_check is None or (now - last_check).total_seconds() >= LIVE_RECHECK_SECONDS
                if due:
                    stream_info["last_live_check"] = now
                    status = await resolve_live_status(session, video_id)
                    if status == LIVE_NO:
                        # Require consecutive confirmations before tearing the alert
                        # down, so one bad answer cannot delete a live broadcast.
                        strikes = stream_info.get("not_live_strikes", 0) + 1
                        stream_info["not_live_strikes"] = strikes
                        if strikes >= NOT_LIVE_STRIKES_TO_END:
                            await self._end_live_stream(creator_name)
                            continue
                        log.info(
                            f"📡 {creator_name} reported not-live "
                            f"({strikes}/{NOT_LIVE_STRIKES_TO_END}) — holding the alert until confirmed."
                        )
                    elif status == LIVE_YES:
                        stream_info["not_live_strikes"] = 0
                    else:
                        log.debug(
                            f"Live status for {creator_name} ({video_id}) is UNKNOWN — "
                            f"keeping the broadcast alert up."
                        )

                # 2. If already posted, check if streamer is still in VC
                if stream_info.get("posted_broadcast"):
                    streamer_vc = self._get_streamer_vc(estate_guild, creator_name) if estate_guild else None
                    if not streamer_vc:
                        # Streamer left VC while streaming -> transition on-air alert to offline
                        await self._mark_stream_offline(creator_name, reason="Streamer stepped off stage")
                        stream_info["posted_broadcast"] = False
                    continue

                # 3. If live and not posted yet, check if streamer joined VC and dispatch
                await self._dispatch_broadcast_alert(creator_name, estate_guild)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ) -> None:
        """Dynamically monitor voice states to dispatch queued live stream alerts and update active embeds.
        Strictly restricted to The Richmen's Estate guild.
        """
        # Strictly ignore any voice state changes from other guilds/servers
        if not member.guild or (getattr(config, "GUILD_ID", None) and member.guild.id != config.GUILD_ID):
            return

        # 1. Check if any live stream is waiting for the streamer to join a VC in The Richmen's Estate
        for creator_name, stream_info in list(self._active_live_streams.items()):
            if not stream_info.get("posted_broadcast"):
                await self._dispatch_broadcast_alert(creator_name, member.guild)

        # 2. Update existing active broadcast embeds when members join or leave the stream VC
        if not self._active_live_alerts:
            return

        if before.channel == after.channel:
            return

        affected_vc_ids = set()
        if before.channel:
            affected_vc_ids.add(before.channel.id)
        if after.channel:
            affected_vc_ids.add(after.channel.id)

        for creator_name, alert_info in list(self._active_live_alerts.items()):
            vc_id = alert_info.get("vc_channel_id")
            if vc_id in affected_vc_ids:
                msg: discord.Message = alert_info.get("message")
                if not msg:
                    continue

                vc_channel = member.guild.get_channel(vc_id)
                if isinstance(vc_channel, discord.VoiceChannel):
                    # Check if the host/streamer is still present in the voice channel!
                    host_still_present = any(
                        (m.id and m.id == getattr(YouTube, f"USER_{creator_name.upper()}", 0))
                        or any(creator_name.lower() in n for n in [m.name.lower(), (m.global_name or "").lower(), (m.nick or "").lower()])
                        for m in vc_channel.members
                    )
                    # Also check if the host moved to a different VC in The Richmen's Estate
                    if not host_still_present:
                        new_vc = self._get_streamer_vc(member.guild, creator_name)
                        if new_vc:
                            vc_channel = new_vc
                            alert_info["vc_channel_id"] = new_vc.id
                            host_still_present = True

                    if not host_still_present or len(vc_channel.members) == 0:
                        # The streamer left voice channels in The Richmen's Estate!
                        await self._mark_stream_offline(creator_name, reason="Streamer left VC")
                        if creator_name in self._active_live_streams:
                            self._active_live_streams[creator_name]["posted_broadcast"] = False
                        continue

                    try:
                        updated_embed = build_broadcast_alert_embed(
                            creator_name=alert_info["creator_name"],
                            video_type=alert_info["video_type"],
                            title=alert_info["title"],
                            video_url=alert_info["video_url"],
                            video_id=alert_info["video_id"],
                            thumbnail_url=alert_info.get("thumbnail_url", ""),
                            vc_channel=vc_channel,
                            vc_members=vc_channel.members,
                            active_live_streams=self._active_live_streams,
                            is_offline=False,
                        )
                        await msg.edit(embed=updated_embed)
                        log.info(f"🔄 Updated live broadcast alert embed for {creator_name} in #{vc_channel.name} ({len(vc_channel.members)} members in VC)")
                    except discord.NotFound:
                        log.info(f"Live broadcast alert message for {creator_name} was deleted; clearing tracker.")
                        self._active_live_alerts.pop(creator_name, None)
                    except Exception as err:
                        log.warning(f"Could not update live broadcast alert for {creator_name}: {err}")

    async def _check_and_post(
        self,
        session: aiohttp.ClientSession,
        yt_channel_id: str,
        name: str,
        discord_channel_id: int,
        force: bool = False,
    ) -> bool:
        entries = await self._fetch_latest_videos(session, yt_channel_id)
        if entries is None:
            # Network blip encountered; quietly skip this cycle
            return False
        if not entries:
            log.debug(f"No entries or videos found for {name}")
            return False

        latest   = entries[0]
        video_id = latest.get("yt_videoid", "")

        if not video_id:
            log.warning(f"Could not extract video ID for {name}")
            return False

        title         = latest.get("title", "New Video")
        video_url     = latest.get("link", f"https://www.youtube.com/watch?v={video_id}")
        thumbnail_url = f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"
        video_type    = await detect_video_type(session, latest, video_id)

        # ── Handle Active Live Stream State ──────────────────────────
        if video_type == "live":
            if name not in self._active_live_streams or self._active_live_streams[name].get("video_id") != video_id:
                self._active_live_streams[name] = {
                    "creator_name": name,
                    "video_id": video_id,
                    "title": title,
                    "video_url": video_url,
                    "thumbnail_url": thumbnail_url,
                    "video_type": "live",
                    "posted_broadcast": False,
                    "last_checked_live": datetime.now(timezone.utc),
                }
                log.info(f"🔴 Active live stream tracked for {name}: '{title}' (ID: {video_id})")

            # Try to dispatch broadcast alert if streamer is in VC right now
            if not self._active_live_streams[name].get("posted_broadcast"):
                posted = await self._dispatch_broadcast_alert(name)
                if not posted:
                    log.info(f"⏳ Broadcast alert queued for {name} ({title}) — actively scanning VCs for streamer arrival.")
        else:
            # If creator was previously tracked as live, but stream ended, clean up and delete broadcast alert message
            if name in self._active_live_streams:
                await self._end_live_stream(name)

        # ── Post To Creator's Personal Channel (e.g. #cheeseburglar) ──
        last_seen = self._last_seen.get(yt_channel_id)

        if not force and video_id == last_seen:
            return False

        if not force:
            async with await get_session() as db_session:
                stmt = select(PublishedNews).where(
                    PublishedNews.game == f"yt:{name}",
                    PublishedNews.article_id == video_id
                )
                res = await db_session.execute(stmt)
                existing = res.scalar_one_or_none()
                if existing:
                    # Sync memory tracker to avoid redundant database checks
                    self._last_seen[yt_channel_id] = video_id
                    return False

        self._last_seen[yt_channel_id] = video_id

        discord_channel = None
        for guild in self.bot.guilds:
            ch = guild.get_channel(discord_channel_id)
            if ch:
                discord_channel = ch
                break

        if not discord_channel:
            log.warning(f"Discord channel {discord_channel_id} not found for {name}")
            return False

        embed   = build_embed(name, video_type, title, video_url, video_id, thumbnail_url)
        creator_ping_id = getattr(Roles, "PING_CREATORS", 0)
        role    = discord_channel.guild.get_role(creator_ping_id) if (discord_channel.guild and creator_ping_id) else None
        content = role.mention if role else (f"<@&{creator_ping_id}>" if creator_ping_id else None)

        try:
            await discord_channel.send(
                content=content,
                embed=embed,
                allowed_mentions=discord.AllowedMentions(roles=True, users=True)
            )
            log.info(f"📢  Posted {video_type} from {name}: {title}")

            # Save to database
            try:
                async with await get_session() as db_session:
                    stmt = select(PublishedNews).where(
                        PublishedNews.game == f"yt:{name}",
                        PublishedNews.article_id == video_id
                    )
                    res = await db_session.execute(stmt)
                    if not res.scalar_one_or_none():
                        news = PublishedNews(game=f"yt:{name}", article_id=video_id)
                        db_session.add(news)
                        await db_session.commit()
            except Exception as db_err:
                log.warning(f"Database insertion skipped or failed (possibly already saved): {db_err}")
                
            return True
        except discord.Forbidden:
            log.error(f"Cannot post to channel {discord_channel_id} — missing permissions")
            self._last_seen[yt_channel_id] = last_seen  # not posted, so the next check tries again
            return False
        except Exception as e:
            log.error(f"Could not post the video of {name}: {e}")
            self._last_seen[yt_channel_id] = last_seen
            return False

    spotlight_group = discord.SlashCommandGroup(
        "spotlight",
        "Spotlight creator commands.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )

    # ── /checkfeed ────────────────────────────────────────────

    @spotlight_group.command(name="check", description="Manually check YouTube feeds now. Staff only.")
    @is_staff()
    async def checkfeed(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        results = []
        async with aiohttp.ClientSession() as session:
            for yt_id, name, discord_ch_id in CREATORS:
                try:
                    posted = await self._check_and_post(session, yt_id, name, discord_ch_id)
                    status = "✅ New video posted" if posted else "⏭️ No new video"
                    results.append(f"**{name}:** {status}")
                except Exception as e:
                    problem = errors.report(f"Spotlight       : Could not check {name}", e)
                    results.append(f"**{name}:** ❌ {problem.short}")
                await asyncio.sleep(1)

        embed = discord.Embed(
            title="📡  Feed Check Results",
            description="\n".join(results),
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        embed.set_footer(text="The Richmen's · Spotlight")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── /spotlight broadcast ──────────────────────────────────

    @spotlight_group.command(
        name="broadcast",
        description="Diagnose the live broadcast alert pipeline. Staff only.",
    )
    @is_staff()
    async def broadcast_diag(self, ctx: discord.ApplicationContext) -> None:
        """Walk every gate a broadcast alert has to pass and report which one blocks.

        A broadcast alert needs a creator to be live on YouTube *and* sitting in
        an Estate voice channel at the same time, so there is no way to sit and
        watch it work. This reports the state of each precondition instead.
        """
        await ctx.defer(ephemeral=True)

        checks: list[str] = []

        ch_id = Channels.BROADCAST_ALERTS
        checks.append(
            f"{'✅' if ch_id else '❌'} **Alerts channel** — "
            + (f"<#{ch_id}>" if ch_id else "not resolved; create `#broadcast-alerts` or set `CHANNEL_BROADCAST_ALERTS`")
        )

        broadcast_ch = self.bot.get_channel(ch_id) if ch_id else None
        if ch_id:
            checks.append(
                f"{'✅' if broadcast_ch else '❌'} **Channel visible to the bot** — "
                + (f"`#{broadcast_ch.name}`" if broadcast_ch else "not in cache")
            )
        if broadcast_ch is not None and getattr(broadcast_ch, "guild", None) is not None:
            me = broadcast_ch.guild.me
            perms = broadcast_ch.permissions_for(me) if me else None
            if perms is not None:
                can_post = perms.send_messages and perms.embed_links
                checks.append(
                    f"{'✅' if can_post else '❌'} **Can post there** — "
                    f"send_messages={perms.send_messages}, embed_links={perms.embed_links}"
                )

        estate_guild = self.bot.get_guild(config.GUILD_ID)
        checks.append(
            f"{'✅' if estate_guild else '❌'} **Estate guild cached** — "
            + (estate_guild.name if estate_guild else str(config.GUILD_ID))
        )
        checks.append(
            f"{'✅' if YouTube.API_KEY else '⚠️'} **YouTube Data API key** — "
            + ("present (authoritative live checks)" if YouTube.API_KEY
               else "missing; falls back to scraping the watch page, which is unreliable from a datacenter IP")
        )
        checks.append(
            f"{'✅' if self._seeding_complete else '⏳'} **Feed seeding complete**"
        )
        checks.append(
            f"{'✅' if self.broadcast_vc_scanner.is_running() else '❌'} **VC scanner loop running** "
            f"(every 15s)"
        )
        checks.append(
            f"{'✅' if self.youtube_poll.is_running() else '❌'} **Feed poll loop running** "
            f"(every {POLL_INTERVAL}m)"
        )

        creator_lines: list[str] = []
        async with aiohttp.ClientSession() as session:
            for yt_id, name, _ in CREATORS:
                try:
                    entries = await self._fetch_latest_videos(session, yt_id)
                except Exception as e:
                    problem = errors.report(f"Spotlight       : Could not read the feed of {name}", e)
                    creator_lines.append(f"• **{name}** — ❌ {problem.short}")
                    continue
                if not entries:
                    creator_lines.append(f"• **{name}** — feed returned nothing")
                    continue

                vid = entries[0].get("yt_videoid", "")
                status = await resolve_live_status(session, vid)
                badge = {LIVE_YES: "🔴 LIVE", LIVE_NO: "⚪ not live", LIVE_UNKNOWN: "❔ unknown"}[status]

                vc = self._get_streamer_vc(estate_guild, name) if estate_guild else None
                tracked = name in self._active_live_streams
                posted = bool((self._active_live_streams.get(name) or {}).get("posted_broadcast"))

                creator_lines.append(
                    f"• **{name}** — {badge} · in voice: "
                    + (vc.mention if vc else "no")
                    + f" · tracked: {'yes' if tracked else 'no'}"
                    + (" · **on air**" if posted else "")
                )
                blocked = self._dispatch_block_reasons.get(name)
                if blocked and not posted:
                    creator_lines.append(f"  ↳ blocked: {blocked}")
                await asyncio.sleep(0.2)

        embed = discord.Embed(
            title="📡  Broadcast Alert Diagnostics",
            description="\n".join(checks),
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        detail = "\n".join(creator_lines) or "No creators configured."
        embed.add_field(name="🎬  Creators", value=detail[:1024], inline=False)
        embed.add_field(
            name="ℹ️  How an alert fires",
            value=(
                "A creator must be **live on YouTube** *and* **inside an Estate "
                "voice channel** at the same time. When both are true the alert "
                f"posts to {f'<#{ch_id}>' if ch_id else 'the alerts channel'} "
                "within 15 seconds."
            ),
            inline=False,
        )
        embed.set_footer(text="The Richmen's · Spotlight")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── /creators ─────────────────────────────────────────────

    @spotlight_group.command(name="list", description="View all featured creators in The Spotlight.")
    async def creators(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=False)

        embed = discord.Embed(
            title="🎬  The Spotlight — Featured Creators",
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        for yt_id, name, discord_ch_id in CREATORS:
            ch       = ctx.guild.get_channel(discord_ch_id)
            ch_text  = ch.mention if ch else f"`{discord_ch_id}`"
            yt_url   = f"https://www.youtube.com/channel/{yt_id}"
            slogan   = CREATOR_SLOGANS.get(name, "")
            embed.add_field(
                name=f"🎥  {name}",
                value=f"[YouTube]({yt_url}) · {ch_text}\n*{slogan[:60]}*",
                inline=False,
            )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed)

    # ── /addcreator ───────────────────────────────────────────

    @spotlight_group.command(name="add", description="Add a YouTube creator to The Spotlight. Staff only.")
    @is_staff()
    async def addcreator(
        self,
        ctx: discord.ApplicationContext,
        youtube_channel_id: discord.Option(str, "YouTube channel ID (UCxxxxxxx)", required=True, max_length=64),
        creator_name: discord.Option(str, "Display name", required=True, max_length=100),
        discord_channel: discord.Option(discord.TextChannel, "Discord channel to post in", required=True),
        slogan: discord.Option(str, "Creator's personal notification slogan", required=False, default="", max_length=300),
    ) -> None:
        await ctx.defer(ephemeral=True)

        for existing_id, _, _ in CREATORS:
            if existing_id == youtube_channel_id:
                await ctx.respond(f"❌ **{creator_name}** is already being tracked.", ephemeral=True)
                return

        ch_id = getattr(discord_channel, "id", discord_channel)
        CREATORS.append((youtube_channel_id, creator_name, ch_id))
        if slogan:
            CREATOR_SLOGANS[creator_name] = slogan

        try:
            async with aiohttp.ClientSession() as session:
                url  = RSS_BASE.format(youtube_channel_id)
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Accept': 'application/rss+xml, application/xml, text/xml, */*'
                }
                resp = await session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=15))
                text = await resp.text()
                feed = feedparser.parse(text)
                if feed.entries:
                    vid_id = feed.entries[0].get("yt_videoid", "")
                    if vid_id:
                        self._last_seen[youtube_channel_id] = vid_id
                        async with await get_session() as db_session:
                            stmt = select(PublishedNews).where(
                                PublishedNews.game == f"yt:{creator_name}",
                                PublishedNews.article_id == vid_id
                            )
                            res = await db_session.execute(stmt)
                            if not res.scalar_one_or_none():
                                news = PublishedNews(game=f"yt:{creator_name}", article_id=vid_id)
                                db_session.add(news)
                                await db_session.commit()
        except Exception as e:
            log.error(f"Could not seed feed for {creator_name}: {e}")

        await ctx.respond(
            f"✅ **{creator_name}** added to The Spotlight.\n"
            f"New uploads will post to {discord_channel.mention}.",
            ephemeral=True,
        )

    # ── /removecreator ────────────────────────────────────────

    @spotlight_group.command(name="remove", description="Remove a creator from The Spotlight. Staff only.")
    @is_staff()
    async def removecreator(
        self,
        ctx: discord.ApplicationContext,
        creator_name: discord.Option(str, "Creator name to remove", required=True, max_length=100),
    ) -> None:
        await ctx.defer(ephemeral=True)

        for i, (yt_id, name, _) in enumerate(CREATORS):
            if name.lower() == creator_name.lower():
                CREATORS.pop(i)
                self._last_seen.pop(yt_id, None)
                await ctx.respond(f"✅ **{name}** removed from The Spotlight.", ephemeral=True)
                return

        await ctx.respond(f"❌ Creator **{creator_name}** not found.", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(YouTubeCog(bot))