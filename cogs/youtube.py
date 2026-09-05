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
        icon_url="https://raw.githubusercontent.com/Koolson/Qure/master/IconSet/Color/YouTube.png"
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
    green_room_id = getattr(Channels, "STREAM_GREEN_ROOM", 1488198708842725417)
    spotlight_id = getattr(Channels, "SPOTLIGHT", 1488192121679908915)
    on_air_id = getattr(Channels, "ON_AIR_CHAT", 1488198638642659549)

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
        icon_url="https://raw.githubusercontent.com/Koolson/Qure/master/IconSet/Color/YouTube.png"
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
                        log.warning(f"YouTube Data API returned status {resp.status} for {yt_channel_id}. Falling back to RSS feed.")
            except (aiohttp.ClientConnectorError, aiohttp.ServerConnectionError, socket.gaierror, asyncio.TimeoutError) as e:
                log.warning(f"YouTube Data API network error for {yt_channel_id}: {e}. Falling back to RSS feed.")
            except Exception as e:
                log.warning(f"YouTube Data API request failed for {yt_channel_id}: {e}. Falling back to RSS feed.")
        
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
            log.warning(f"RSS feed network error for {yt_channel_id}: {e}")
        except Exception as e:
            log.warning(f"RSS feed request failed for {yt_channel_id}: {e}")
            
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
                    icon_url="https://raw.githubusercontent.com/Koolson/Qure/master/IconSet/Color/YouTube.png"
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

    async def _check_and_post(
        self,
        session: aiohttp.ClientSession,
        yt_channel_id: str,
        name: str,
        discord_channel_id: int,
        force: bool = False,
    ) -> bool:
        entries = await self._fetch_latest_videos(session, yt_channel_id)
        if not entries:
            log.warning(f"No entries or videos found for {name}")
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
                broadcast_ch_id = getattr(Channels, "BROADCAST_ALERTS", 1545717561122103397)
                if broadcast_ch_id:
                    broadcast_ch = self.bot.get_channel(broadcast_ch_id)
                    if broadcast_ch:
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

    spotlight_group = discord.SlashCommandGroup("spotlight", "Spotlight creator commands.")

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

    # ── /testnotification ─────────────────────────────────────

    @spotlight_group.command(name="test", description="Force post the latest video from a creator. Staff only.")
    @is_staff()
    async def testnotification(
        self,
        ctx: discord.ApplicationContext,
        creator: discord.Option(str, "Creator name", required=True, choices=["Manket", "KnownasDK", "TheOnlyBaddy"]),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = None
        for yt_id, name, discord_ch_id in CREATORS:
            if name == creator:
                target = (yt_id, name, discord_ch_id)
                break

        if not target:
            await ctx.respond("❌ Creator not found.", ephemeral=True)
            return

        yt_id, name, discord_ch_id = target

        async with aiohttp.ClientSession() as session:
            try:
                posted = await self._check_and_post(session, yt_id, name, discord_ch_id, force=True)
                if posted:
                    await ctx.respond(f"✅ Test notification posted for **{name}**.", ephemeral=True)
                else:
                    await ctx.respond(f"❌ Could not post for **{name}** — check terminal for errors.", ephemeral=True)
            except Exception as e:
                await ctx.respond(f"❌ Error: {e}", ephemeral=True)

    # ── /test_broadcast ───────────────────────────────────────

    @spotlight_group.command(name="test_broadcast", description="Simulate a live stream broadcast alert in #📡・broadcast-alerts. Staff only.")
    @is_staff()
    async def test_broadcast(
        self,
        ctx: discord.ApplicationContext,
        creator: discord.Option(str, "Creator name", required=True, choices=["Manket", "KnownasDK", "TheOnlyBaddy"]),
        is_live: discord.Option(bool, "Simulate as Live Stream?", required=False, default=True),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = None
        for yt_id, name, discord_ch_id in CREATORS:
            if name == creator:
                target = (yt_id, name, discord_ch_id)
                break

        if not target:
            await ctx.respond("❌ Creator not found.", ephemeral=True)
            return

        yt_id, name, discord_ch_id = target
        broadcast_ch_id = getattr(Channels, "BROADCAST_ALERTS", 1545717561122103397)
        broadcast_ch = self.bot.get_channel(broadcast_ch_id)
        if not broadcast_ch:
            await ctx.respond(f"❌ Broadcast alerts channel (`{broadcast_ch_id}`) not found.", ephemeral=True)
            return

        async with aiohttp.ClientSession() as session:
            entries = await self._fetch_latest_videos(session, yt_id)
            if not entries:
                await ctx.respond(f"❌ Could not fetch videos for {name}.", ephemeral=True)
                return

            latest = entries[0]
            video_id = latest.get("yt_videoid", "")
            title = latest.get("title", "Live Broadcast Test")
            video_url = latest.get("link", f"https://www.youtube.com/watch?v={video_id}")
            thumbnail_url = f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"
            video_type = "live" if is_live else await detect_video_type(session, latest, video_id)

            b_embed = build_broadcast_alert_embed(name, video_type, title, video_url, video_id, thumbnail_url)
            pings = []
            creator_role_id = getattr(Roles, "CREATOR", None)
            if creator_role_id:
                pings.append(f"<@&{creator_role_id}>")
            ping_role_id = getattr(Roles, "PING_CREATORS", None)
            if ping_role_id and ping_role_id != creator_role_id:
                pings.append(f"<@&{ping_role_id}>")
            b_content = " ".join(pings) if pings else None

            try:
                await broadcast_ch.send(content=b_content, embed=b_embed)
                await ctx.respond(
                    f"✅ Successfully dispatched test broadcast alert for **{name}** ({video_type.upper()}) to {broadcast_ch.mention}!",
                    ephemeral=True
                )
            except Exception as e:
                await ctx.respond(f"❌ Failed to dispatch broadcast alert: {e}", ephemeral=True)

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

    # ── /setup-spotlight ──────────────────────────────────────
    @spotlight_group.command(name="setup", description="Post the formatted creator spotlight directory. Staff only.")
    @is_staff()
    async def setup_spotlight(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: #spotlight-info)", required=False),
    ) -> None:
        await ctx.defer(ephemeral=True)
        import config

        target = channel or self.bot.get_channel(Channels.SPOTLIGHT) or ctx.channel
        
        # 1. Clean up existing bot messages in the channel to keep it pristine
        try:
            await target.purge(limit=50, check=lambda m: m.author == self.bot.user)
        except Exception as e:
            log.warning(f"Failed to purge previous spotlight messages: {e}")

        # 2. Post Top GIF Banner
        if config.SPOTLIGHT_TOP_GIF:
            banner_embed = discord.Embed(colour=0xC9A84C)
            banner_embed.set_image(url=config.SPOTLIGHT_TOP_GIF)
            await target.send(embed=banner_embed)

        # 3. Fetch channel statistics and avatars concurrently
        creator_stats = {}
        async with aiohttp.ClientSession() as session:
            tasks = [fetch_youtube_channel_stats(session, yt_id) for yt_id, _, _ in CREATORS]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for (yt_id, name, _), res in zip(CREATORS, results):
                if isinstance(res, dict):
                    creator_stats[name] = res
                else:
                    log.error(f"Error scraping stats for {name}: {res}")
                    creator_stats[name] = {"avatar": None, "subscribers": "N/A", "videos": "N/A"}

        # 4. Build Dynamic Connected Embeds List
        embeds = []

        # Card A: Spotlight Introduction Header
        dir_embed = discord.Embed(
            title="⚜️  THE SPOTLIGHT DIRECTORY  ⚜️",
            description=(
                "*Welcome to The Richmen's Spotlight. The Estate is proud to feature our premier content "
                "creators, broadcasters, and gaming legends. Below is the official directory of our "
                "resident creators. Step into their worlds, check out their live stats, and show your support!*\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━"
            ),
            colour=0xC9A84C,
        )
        embeds.append(dir_embed)

        # Cards B, C, D: Bespoke Creator Profiles
        for yt_id, name, discord_ch_id in CREATORS:
            ch_mention = f"<#{discord_ch_id}>" if discord_ch_id else "Not Configured"
            yt_url = f"https://www.youtube.com/channel/{yt_id}"
            slogan = CREATOR_SLOGANS.get(name, "A brand new video has landed! Check it out below.")
            
            stats = creator_stats.get(name, {"avatar": None, "subscribers": "N/A", "videos": "N/A"})
            avatar = stats.get("avatar")
            subs = stats.get("subscribers", "N/A")
            vids = stats.get("videos", "N/A")

            creator_embed = discord.Embed(
                title=f"🎥  {name.upper()}",
                description=(
                    f"*{slogan}*\n\n"
                    f"📊  **CHANNEL STATISTICS**\n"
                    f"• **Subscribers:** `{subs}`\n"
                    f"• **Total Uploads:** `{vids}`\n\n"
                    f"🌐  **ESTATE INTERACTION**\n"
                    f"• **Notification Logs:** {ch_mention}\n"
                    f"• **Direct Link:** [YouTube Channel]({yt_url})"
                ),
                colour=0xC9A84C,
            )
            if avatar:
                creator_embed.set_thumbnail(url=avatar)
            creator_embed.set_footer(
                text=f"Featured Creator · {name}",
                icon_url="https://raw.githubusercontent.com/Koolson/Qure/master/IconSet/Color/YouTube.png"
            )
            
            embeds.append(creator_embed)

        # Card E: Closing & Instructions
        closing_embed = discord.Embed(
            description=(
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "🔔  **SUPPORT & ALERTS**\n"
                "• *Don't forget to subscribe to all of our resident channels and press the bell icon so you won't miss any new uploads or live streams!*\n"
                "• *Make sure to un-mute the designated logs channels in this server to receive instant alerts the second they go live!*"
            ),
            colour=0xC9A84C,
            timestamp=datetime.now(timezone.utc),
        )
        closing_embed.set_footer(text="The Richmen's Spotlight")
        embeds.append(closing_embed)

        # 5. Build Link Buttons View
        view = discord.ui.View()
        for yt_id, name, _ in CREATORS:
            yt_url = f"https://www.youtube.com/channel/{yt_id}"
            view.add_item(discord.ui.Button(
                label=f"{name} YouTube",
                url=yt_url,
                style=discord.ButtonStyle.link
            ))

        await target.send(embeds=embeds, view=view)

        await ctx.respond(f"✅ **Spotlight Creator Directory** posted successfully in {target.mention}!", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(YouTubeCog(bot))