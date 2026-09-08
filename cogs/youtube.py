# ============================================================
#  THE ARCHITECT BOT — cogs/youtube.py
#  YouTube Notifications for The Spotlight section
# ============================================================

import logging
import asyncio
import aiohttp
import feedparser
from datetime import datetime, timezone
import discord
from config import Channels, Roles, YouTube
from discord.ext import commands, tasks
from utils.checks import is_staff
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
    "Manket":       "Hellooo Guyyzzzz!! 🔥 Check out my channel!",
    "KnownasDK":    "Hellooo Habibies!! 🔥 Check out my channel!",
    "TheOnlyBaddy": "Whatssss Upppp Guyyzzzz!! 🔥 Check out my channel!",
}

# ── Creators ──────────────────────────────────────────────────
# (youtube_channel_id, creator_name, discord_channel_id)
CREATORS = [
    (
        YouTube.CHANNEL_MANKET,
        "Manket",
        YouTube.DISCORD_MANKET,
    ),
    (
        YouTube.CHANNEL_KNOWNASDK,
        "KnownasDK",
        YouTube.DISCORD_KNOWNASDK,
    ),
    (
        YouTube.CHANNEL_THEONLYBADDY,
        "TheOnlyBaddy",
        YouTube.DISCORD_THEONLYBADDY,
    ),
]

RSS_BASE      = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
POLL_INTERVAL = 1  # minutes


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


async def detect_video_type(session: aiohttp.ClientSession, entry: dict, video_id: str) -> str:
    title = entry.get("title", "").lower()
    media = entry.get("media_group", {})
    duration = ""
    if isinstance(media, dict):
        duration = str(media.get("media_content", [{}])[0].get("duration", ""))
    if duration and duration.isdigit() and int(duration) <= 60:
        return "short"

    # HTML check: If watch page contains live indicators, it's a live stream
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
                    
                    # 2. Check if it's a Live Stream
                    if (
                        "isLiveBroadcast" in html
                        or '"isLive":true' in html
                        or '"isLive": true' in html
                        or "hqdefault_live.jpg" in html
                    ):
                        return "live"
        except Exception as e:
            log.warning(f"Error checking watch page for video type detection ({video_id}): {e}")

    # Fallback to specific live keywords in the title (avoiding generic "stream")
    live_keywords = ["🔴", "livestream", "live stream", "is live", "live now"]
    title_words = title.split()
    if "live" in title_words or any(kw in title for kw in live_keywords):
        return "live"
        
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
    thumbnail_url: str,
) -> discord.Embed:
    green_room_id = Channels.STREAM_GREEN_ROOM
    spotlight_id = Channels.SPOTLIGHT
    on_air_id = Channels.ON_AIR_CHAT

    green_room_mention = f"<#{green_room_id}>" if green_room_id else "`⏳ Stream Green Room`"
    spotlight_mention = f"<#{spotlight_id}>" if spotlight_id else "`#📌・spotlight-info`"
    on_air_mention = f"<#{on_air_id}>" if on_air_id else "`#💬・on-air-chat`"

    if video_type == "live":
        embed_title = f"🔴  ON AIR | {creator_name} IS LIVE!"
        description = (
            f"🎬 **{creator_name}** is currently **LIVE STREAMING** on YouTube!\n\n"
            f"📺 **Watch Live:** [{title}]({video_url})\n\n"
            f"🎙️ **WANT TO JOIN THE STREAM CONVERSATION?**\n"
            f"Hop into the {green_room_mention} voice channel! The production team will screen your audio and let you in on stage to join the broadcast!\n\n"
            f"✨ **THE SPOTLIGHT DIRECTORY**\n"
            f"Want to see who else is active? Check out {spotlight_mention} for live stats and all featured creators."
        )
        colour = 0xE74C3C  # Vibrant Live Red
    elif video_type == "short":
        embed_title = f"⚡  NEW SHORT | {creator_name}"
        description = (
            f"⚡ **{creator_name}** just posted a brand new YouTube Short!\n\n"
            f"📱 **Watch Short:** [{title}]({video_url})\n\n"
            f"🎙️ **BROADCAST HOUSE COMMONS**\n"
            f"Connect with the community in {on_air_mention} or hang out in {green_room_mention} for upcoming creator events!\n\n"
            f"✨ **THE SPOTLIGHT DIRECTORY**\n"
            f"Explore all featured creator channels and uploads in {spotlight_mention}."
        )
        colour = 0xC9A84C  # Gold
    else:
        embed_title = f"🎬  NEW BROADCAST | {creator_name}"
        description = (
            f"🔥 **{creator_name}** just published a brand new video!\n\n"
            f"▶️ **Watch Video:** [{title}]({video_url})\n\n"
            f"🎙️ **WANT TO JOIN FUTURE LIVE STREAMS?**\n"
            f"Hang out in {green_room_mention} during active broadcasts and the production crew will let you in on air!\n\n"
            f"✨ **THE SPOTLIGHT DIRECTORY**\n"
            f"Visit {spotlight_mention} to see who is live and explore all partner channels."
        )
        colour = 0xC9A84C  # Gold

    embed = discord.Embed(
        title=embed_title,
        description=description,
        colour=colour,
        timestamp=datetime.now(timezone.utc),
    )
    if thumbnail_url:
        embed.set_image(url=thumbnail_url)
    embed.set_footer(
        text=f"Broadcast House · {creator_name}",
        icon_url=YouTube.ICON_URL
    )
    return embed


class YouTubeCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._last_seen: dict[str, str] = {}
        self._seeded: bool = False
        self._seeding_complete: bool = False

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self._seeded:
            self.bot.loop.create_task(self._seed_feeds())
            self._seeded = True
        if not self.youtube_poll.is_running():
            self.youtube_poll.start()
        if not self.spotlight_updater.is_running():
            self.spotlight_updater.start()

    def cog_unload(self):
        self.youtube_poll.cancel()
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
                        log.info(f"YouTube Data API returned status {resp.status} for {yt_channel_id}; falling back to RSS feed.")
            except (aiohttp.ClientConnectorError, aiohttp.ServerConnectionError, socket.gaierror, asyncio.TimeoutError) as e:
                err_detail = str(e).strip() or type(e).__name__
                log.info(f"YouTube Data API temporary network blip ({err_detail}). Using RSS fallback.")
            except Exception as e:
                err_detail = str(e).strip() or type(e).__name__
                log.info(f"YouTube Data API request notice for {yt_channel_id} ({err_detail}). Using RSS fallback.")
        
        # Fallback to RSS feed
        url = RSS_BASE.format(yt_channel_id)
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=12)) as resp:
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
                    log.warning(f"RSS feed returned status {resp.status} for {yt_channel_id}")
        except (aiohttp.ClientConnectorError, aiohttp.ServerConnectionError, socket.gaierror, asyncio.TimeoutError) as e:
            err_detail = str(e).strip() or type(e).__name__
            log.info(f"RSS feed network notice for {yt_channel_id} ({err_detail}), will retry next cycle.")
            return None
        except Exception as e:
            err_detail = str(e).strip() or type(e).__name__
            log.warning(f"RSS feed notice for {yt_channel_id}: {err_detail}")
            return None
            
        return []

    async def _seed_feeds(self) -> None:
        log.info("Seeding YouTube feeds...")
        SEED_RETRY_DELAYS = [5, 15, 30]  # seconds between retries
        async with aiohttp.ClientSession() as session:
            for yt_id, name, _ in CREATORS:
                entries = []
                for attempt, delay in enumerate([0] + SEED_RETRY_DELAYS, start=1):
                    if delay:
                        log.warning(f"  ⏳  Retrying seed for {name} in {delay}s (attempt {attempt}/{len(SEED_RETRY_DELAYS) + 1})...")
                        await asyncio.sleep(delay)
                    try:
                        entries = await self._fetch_latest_videos(session, yt_id)
                        if entries:
                            break
                    except Exception as e:
                        log.warning(f"  ⚠️  Seed attempt {attempt} failed for {name}: {e}")

                if entries:
                    vid_id = entries[0].get("yt_videoid", "")
                    if vid_id:
                        self._last_seen[yt_id] = vid_id
                        log.info(f"  ✅  Seeded {name}: {vid_id}")
                        
                        # Ensure it is stored in database as published to prevent duplicates on reboot
                        async with await get_session() as db_session:
                            stmt = select(PublishedNews).where(
                                PublishedNews.game == f"yt:{name}",
                                PublishedNews.article_id == vid_id
                            )
                            res = await db_session.execute(stmt)
                            if not res.scalar_one_or_none():
                                news = PublishedNews(game=f"yt:{name}", article_id=vid_id)
                                db_session.add(news)
                                await db_session.commit()
                    else:
                        log.warning(f"  ⚠️   Could not extract video ID for {name}")
                else:
                    log.error(f"  ❌  Seed failed for {name} after {len(SEED_RETRY_DELAYS) + 1} attempts — YouTube may be unreachable")
                await asyncio.sleep(1)

        # Prune YouTube database records older than 30 days to keep Supabase free tier usage tiny
        try:
            from datetime import timedelta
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
                    # Verify it's the directory embed by checking the title of the first embed
                    if msg.embeds[0].title == "⚜️  THE SPOTLIGHT DIRECTORY  ⚜️":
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
                ch_mention = f"<#{discord_ch_id}>" if discord_ch_id else "Not Configured"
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

    def _is_streamer_in_live_stage(self, guild: discord.Guild, creator_name: str) -> bool:
        """Verify if the given creator/streamer is actively in the Live Stage voice channel."""
        stage_id = Channels.VC_LIVE_STAGE
        stage_vc = None

        if stage_id:
            stage_vc = guild.get_channel(stage_id)

        if not stage_vc:
            for vc in guild.voice_channels:
                if "live stage" in vc.name.lower():
                    stage_vc = vc
                    break

        if not stage_vc:
            log.warning("🔴 Live Stage voice channel could not be found in guild.")
            return False

        if not stage_vc.members:
            log.info(f"🔴 Live Stage #{stage_vc.name} is currently empty.")
            return False

        # 1. Check configured Discord User IDs
        creator_user_ids = {
            "Manket": YouTube.USER_MANKET,
            "KnownasDK": YouTube.USER_KNOWNASDK,
            "TheOnlyBaddy": YouTube.USER_THEONLYBADDY,
        }
        target_id = creator_user_ids.get(creator_name)
        if target_id and any(m.id == target_id for m in stage_vc.members):
            log.info(f"✅ Verified {creator_name} (ID: {target_id}) is in #{stage_vc.name}.")
            return True

        # 2. Match by username, global name, nickname, or display name
        c_clean = creator_name.lower().replace(" ", "").replace("_", "").replace("-", "")
        for m in stage_vc.members:
            m_names = [
                m.name.lower(),
                (m.global_name or "").lower(),
                (m.nick or "").lower(),
                m.display_name.lower(),
            ]
            if any(c_clean in n.replace(" ", "").replace("_", "").replace("-", "") for n in m_names):
                log.info(f"✅ Verified {creator_name} is in #{stage_vc.name} (matched {m}).")
                return True

            if creator_name.lower() == "knownasdk":
                if any(x in ("dk", "knownasdk", "mohymin") for x in m_names) or any("dk" in x.split() for x in m_names):
                    log.info(f"✅ Verified KnownasDK is in #{stage_vc.name} (matched {m}).")
                    return True
            elif creator_name.lower() == "theonlybaddy":
                if any("baddy" in x for x in m_names):
                    log.info(f"✅ Verified TheOnlyBaddy is in #{stage_vc.name} (matched {m}).")
                    return True
            elif creator_name.lower() == "manket":
                if any("manket" in x for x in m_names):
                    log.info(f"✅ Verified Manket is in #{stage_vc.name} (matched {m}).")
                    return True

        log.info(
            f"❌ Streamer {creator_name} is NOT in #{stage_vc.name}. "
            f"Active members: {[m.display_name for m in stage_vc.members]}"
        )
        return False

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

        title         = latest.get("title", "New Video")
        video_url     = latest.get("link", f"https://www.youtube.com/watch?v={video_id}")
        thumbnail_url = f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"
        video_type    = await detect_video_type(session, latest, video_id)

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
        role    = discord_channel.guild.get_role(ROLE_CREATOR_NOTIFICATIONS)
        content = role.mention if role else None

        try:
            await discord_channel.send(content=content, embed=embed)
            log.info(f"📢  Posted {video_type} from {name}: {title}")

            # Also dispatch to Broadcast Alerts channel in Broadcast House ONLY for live streams
            if video_type == "live":
                broadcast_ch_id = Channels.BROADCAST_ALERTS
                if broadcast_ch_id:
                    broadcast_ch = self.bot.get_channel(broadcast_ch_id)
                    if broadcast_ch:
                        # Verify the streamer is actively inside the Live Stage voice channel
                        if not self._is_streamer_in_live_stage(broadcast_ch.guild, name):
                            log.info(f"⏭️ Skipping broadcast alert for {name} ({title}): streamer is not in Live Stage voice channel.")
                        else:
                            try:
                                b_embed = build_broadcast_alert_embed(name, video_type, title, video_url, video_id, thumbnail_url)
                                pings = []
                                creator_role_id = getattr(Roles, "CREATOR", None)
                                if creator_role_id:
                                    pings.append(f"<@&{creator_role_id}>")
                                ping_role_id = getattr(Roles, "PING_CREATORS", None)
                                if ping_role_id and ping_role_id != creator_role_id:
                                    pings.append(f"<@&{ping_role_id}>")
                                b_content = " ".join(pings) if pings else None

                                await broadcast_ch.send(content=b_content, embed=b_embed)
                                log.info(f"📡  Live broadcast alert sent for {name} to #{broadcast_ch.name}")
                            except Exception as b_err:
                                log.error(f"Failed to post broadcast alert for {name}: {b_err}")
            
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
            return False
        except discord.HTTPException as e:
            log.error(f"HTTP error posting for {name}: {e}")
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
                    results.append(f"**{name}:** ❌ Error — {str(e)[:50]}")
                await asyncio.sleep(1)

        embed = discord.Embed(
            title="📡  Feed Check Results",
            description="\n".join(results),
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        embed.set_footer(text="The Richmen's · Spotlight")
        await ctx.respond(embed=embed, ephemeral=True)

    # ── /spotlight test ───────────────────────────────────────

    @spotlight_group.command(name="test", description="Force check and post latest YouTube video for a creator. Staff only.")
    @is_staff()
    async def test(
        self,
        ctx: discord.ApplicationContext,
        creator: discord.Option(str, "Creator name", choices=["Manket", "KnownasDK", "TheOnlyBaddy"]),
    ) -> None:
        await ctx.defer(ephemeral=True)
        target = next((c for c in CREATORS if c[1] == creator), None)
        if not target:
            return await ctx.respond(f"❌ Creator **{creator}** not found in registry.", ephemeral=True)
        async with aiohttp.ClientSession() as session:
            posted = await self._check_and_post(session, target[0], target[1], target[2], force=True)
        if posted:
            await ctx.respond(f"✅ Successfully dispatched latest video for **{creator}**!", ephemeral=True)
        else:
            await ctx.respond(f"⚠️ Checked **{creator}** but no new video was posted (check bot logs).", ephemeral=True)

    # ── /spotlight test_broadcast ─────────────────────────────

    @spotlight_group.command(name="test_broadcast", description="Simulate a live broadcast alert. Staff only.")
    @is_staff()
    async def test_broadcast(
        self,
        ctx: discord.ApplicationContext,
        creator: discord.Option(str, "Creator name", choices=["Manket", "KnownasDK", "TheOnlyBaddy"]),
        check_stage: discord.Option(bool, "Enforce streamer in Live Stage check (default True)", default=True),
    ) -> None:
        await ctx.defer(ephemeral=True)
        broadcast_ch_id = Channels.BROADCAST_ALERTS
        if not broadcast_ch_id:
            return await ctx.respond("❌ Broadcast Alerts channel is not configured in environment.", ephemeral=True)
        broadcast_ch = self.bot.get_channel(broadcast_ch_id)
        if not broadcast_ch:
            return await ctx.respond(f"❌ Broadcast Alerts channel (`{broadcast_ch_id}`) not found in guild.", ephemeral=True)

        # Live Stage check
        if check_stage and not self._is_streamer_in_live_stage(ctx.guild, creator):
            stage_id = Channels.VC_LIVE_STAGE
            stage_mention = f"<#{stage_id}>" if stage_id else "`🔴 Live Stage`"
            return await ctx.respond(
                f"⚠️ **Broadcast Alert Suppressed:** Streamer **{creator}** is not currently inside {stage_mention}.\n"
                f"*(Tip: Join {stage_mention} to test live detection, or run `/spotlight test_broadcast check_stage:False` to bypass.)*",
                ephemeral=True,
            )

        embed = build_broadcast_alert_embed(
            creator,
            "live",
            f"🔴 [TEST STREAM] {creator} Live Broadcast",
            "https://youtube.com",
            "test_live_broadcast",
            "https://img.youtube.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
        )
        pings = []
        creator_role_id = getattr(Roles, "CREATOR", None)
        if creator_role_id:
            pings.append(f"<@&{creator_role_id}>")
        ping_role_id = getattr(Roles, "PING_CREATORS", None)
        if ping_role_id and ping_role_id != creator_role_id:
            pings.append(f"<@&{ping_role_id}>")
        b_content = " ".join(pings) if pings else None

        await broadcast_ch.send(content=b_content, embed=embed)
        await ctx.respond(f"✅ Live broadcast alert successfully posted to {broadcast_ch.mention} for **{creator}**!", ephemeral=True)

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
        youtube_channel_id: discord.Option(str, "YouTube channel ID (UCxxxxxxx)", required=True),
        creator_name: discord.Option(str, "Display name", required=True),
        discord_channel: discord.Option(discord.TextChannel, "Discord channel to post in", required=True),
        slogan: discord.Option(str, "Creator's personal notification slogan", required=False, default=""),
    ) -> None:
        await ctx.defer(ephemeral=True)

        for existing_id, _, _ in CREATORS:
            if existing_id == youtube_channel_id:
                await ctx.respond(f"❌ **{creator_name}** is already being tracked.", ephemeral=True)
                return

        CREATORS.append((youtube_channel_id, creator_name, discord_channel.id))
        if slogan:
            CREATOR_SLOGANS[creator_name] = slogan

        try:
            async with aiohttp.ClientSession() as session:
                url  = RSS_BASE.format(youtube_channel_id)
                resp = await session.get(url, timeout=aiohttp.ClientTimeout(total=15))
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
        creator_name: discord.Option(str, "Creator name to remove", required=True),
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