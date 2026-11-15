# ============================================================
#  THE ARCHITECT BOT — cogs/festivals.py
#  Autonomous Indian Festival & Holiday Auto-Poster
#  Integrates with Google Calendar Indian Holidays feed & Gemini AI
#  Posts celebratory luxury embeds in #announcements every morning.
# ============================================================

import asyncio
import logging
import os
import re
import urllib.request
from datetime import datetime, timezone, timedelta

import aiohttp
import discord
from discord.ext import commands, tasks

import config
from utils.checks import is_staff, check_is_godfather

log = logging.getLogger("architect.festivals")

# Google Calendar official public iCal feed for Indian Holidays
GOOGLE_CALENDAR_INDIAN_HOLIDAYS_URL = (
    "https://calendar.google.com/calendar/ical/en.indian%23holiday%40group.v.calendar.google.com/public/basic.ics"
)

# Curated festival banner artwork (High-res festive GIFs / luxury banners)
FESTIVAL_BANNERS = {
    "diwali": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExMjMwbjF2d2NudnV3OHZ1ZzJrdHBqbjF4cnV4c2Fza3F2M3B1bHRsayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/3ohhwkCWZGA414glZ6/giphy.gif",
    "deepavali": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExMjMwbjF2d2NudnV3OHZ1ZzJrdHBqbjF4cnV4c2Fza3F2M3B1bHRsayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/3ohhwkCWZGA414glZ6/giphy.gif",
    "holi": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExanA2ZnA2eXhvcG9zOHh5eDRsZXl3eWpsaWR1MWNqdnZ1ZmFhYnlxbiZlcD12MV9naWZzX3NlYXJjaCZjdD1n/l2Jhn9LhD138O4vQY/giphy.gif",
    "independence": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExbnZrcG9vdnhwazcxOTlvNWk3dXRka2Y0dm1ocDF5dHpvOG9oZTNnayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/l2SpUepmMtG6dNu48/giphy.gif",
    "republic": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExbnZrcG9vdnhwazcxOTlvNWk3dXRka2Y0dm1ocDF5dHpvOG9oZTNnayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/l2SpUepmMtG6dNu48/giphy.gif",
    "eid": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExczAza3F4djc0MmoxdWh0eGFzZ3Axb2R2Y2tzNDRhOHVqYXN4bGlodyZlcD12MV9naWZzX3NlYXJjaCZjdD1n/3o7TKrEzvLbsVAud8I/giphy.gif",
    "christmas": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExN3kyOGJ0czFjcWZ6Znh3Y2V6MHF1c2l0eDFsOHFjZW41MmVxOHo5biZlcD12MV9naWZzX3NlYXJjaCZjdD1n/gNke2smBS5krYyAVGL/giphy.gif",
    "new year": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExZDV4eHZicGlsd2k1NDJtMG55dTRuOXVmdGF3cW44aXB0eGFtcDdtMyZlcD12MV9naWZzX3NlYXJjaCZjdD1n/mKMGLhoD8L4yc/giphy.gif",
    "navratri": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExMjMwbjF2d2NudnV3OHZ1ZzJrdHBqbjF4cnV4c2Fza3F2M3B1bHRsayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/3ohhwkCWZGA414glZ6/giphy.gif",
    "dussehra": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExMjMwbjF2d2NudnV3OHZ1ZzJrdHBqbjF4cnV4c2Fza3F2M3B1bHRsayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/3ohhwkCWZGA414glZ6/giphy.gif",
    "ganesh": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExMjMwbjF2d2NudnV3OHZ1ZzJrdHBqbjF4cnV4c2Fza3F2M3B1bHRsayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/3ohhwkCWZGA414glZ6/giphy.gif",
    "raksha": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExMjMwbjF2d2NudnV3OHZ1ZzJrdHBqbjF4cnV4c2Fza3F2M3B1bHRsayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/3ohhwkCWZGA414glZ6/giphy.gif",
    "chhath": "assets/festivals/chhath_puja.jpg",
    "chhat": "assets/festivals/chhath_puja.jpg",
    "surya": "assets/festivals/chhath_puja.jpg",
    "default": "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExMjMwbjF2d2NudnV3OHZ1ZzJrdHBqbjF4cnV4c2Fza3F2M3B1bHRsayZlcD12MV9naWZzX3NlYXJjaCZjdD1n/3ohhwkCWZGA414glZ6/giphy.gif",
}


def get_festival_banner(festival_name: str) -> str:
    """Finds the most appropriate banner URL based on keywords in festival name."""
    name_lower = festival_name.lower()
    for key, url in FESTIVAL_BANNERS.items():
        if key in name_lower:
            return url
    return FESTIVAL_BANNERS["default"]


async def generate_festival_message_with_gemini(festival_name: str) -> str:
    """
    Generates a poetic, dignified, luxury English festival announcement via Gemini API.
    Falls back gracefully to a curated estate greeting if Gemini API key is missing or fails.
    """
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    fallback_text = (
        f"On this auspicious occasion of **{festival_name}**, The Richmen's Estate extends our most sincere and warmest wishes "
        f"to all members of our community and their families.\n\n"
        f"May this joyous day bring abundant prosperity, victory, and honorable celebration into your lives. "
        f"Stand tall, celebrate proudly, and cherish the enduring brotherhood and fellowship of our Estate."
    )

    if not api_key:
        log.debug("GEMINI_API_KEY not set; using curated estate festival template.")
        return fallback_text

    prompt = (
        f"Write an inspiring, dignified, and celebratory festival greeting message in English for '{festival_name}' "
        f"on behalf of 'The Richmen's Estate' (an exclusive, high-class gaming and gentlemen's Discord community). "
        f"Tone: Regal, warm, respectful, motivational, and festive. "
        f"Length: Exactly 1 to 2 rich paragraphs. "
        f"Do not include quotes, markdown headers, code blocks, or meta notes. Write only the speech/announcement text directly."
    )

    primary_model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
    models_to_try = []
    for candidate in [primary_model, "gemini-3.8-flash", "gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-4-carbon"]:
        if candidate and candidate not in models_to_try:
            models_to_try.append(candidate)

    for model in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "maxOutputTokens": 350,
            },
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        candidates = data.get("candidates", [])
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            if parts:
                                generated_text = parts[0].get("text", "").strip()
                                if generated_text:
                                    log.debug(f"Successfully generated festival greeting using {model}")
                                    return generated_text
                    else:
                        body = await resp.text()
                        log.debug(f"Gemini model {model} returned status {resp.status}: {body[:100]} — trying next model in chain...")
        except Exception as e:
            log.debug(f"Gemini model {model} request notice: {e} — trying next model in chain...")

    return fallback_text


class FestivalsCog(commands.Cog):
    """
    Autonomous Indian Festivals & Holidays Celebration Engine.
    Syncs with Google Calendar's official Indian Holidays feed and broadcasts
    morning festival greetings generated by Gemini AI into #announcements.
    """

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._calendar_cache: list[dict] = []
        self._last_calendar_fetch: datetime | None = None
        self._posted_dates: set[str] = set()
        self.daily_festival_loop.start()

    def cog_unload(self):
        self.daily_festival_loop.cancel()

    async def fetch_indian_holidays(self) -> list[dict]:
        """
        Fetches and caches Google Calendar's official Indian Holidays iCal feed.
        Caches for 24 hours to minimize unnecessary network requests.
        """
        now = datetime.now(timezone.utc)
        if self._calendar_cache and self._last_calendar_fetch and (now - self._last_calendar_fetch).total_seconds() < 86400:
            return self._calendar_cache

        try:
            loop = asyncio.get_running_loop()
            raw_data = await loop.run_in_executor(None, self._sync_fetch_ical)
            events = []
            current = {}
            for line in raw_data.splitlines():
                line = line.strip()
                if line == "BEGIN:VEVENT":
                    current = {}
                elif line == "END:VEVENT":
                    if "date" in current and "summary" in current:
                        events.append(current)
                elif line.startswith("DTSTART"):
                    m = re.search(r"(\d{8})", line)
                    if m:
                        current["date"] = m.group(1)
                elif line.startswith("SUMMARY:"):
                    current["summary"] = line.split("SUMMARY:", 1)[1].strip()

            if events:
                self._calendar_cache = events
                self._last_calendar_fetch = now
                log.info(f"📅 Google Calendar: Synced {len(events)} Indian holidays and festivals.")
                return events
        except Exception as e:
            log.error(f"Failed to fetch Google Calendar Indian holidays: {e}")

        return self._calendar_cache

    def _sync_fetch_ical(self) -> str:
        req = urllib.request.Request(
            GOOGLE_CALENDAR_INDIAN_HOLIDAYS_URL,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        )
        with urllib.request.urlopen(req, timeout=12) as response:
            return response.read().decode("utf-8", errors="replace")

    @tasks.loop(minutes=30)
    async def daily_festival_loop(self):
        """
        Checks every 30 minutes. If current time is morning in India (8:00 AM - 8:30 AM IST),
        checks if today is an Indian holiday in Google Calendar, generates an AI greeting,
        and posts the announcement embed.
        """
        # Indian Standard Time (UTC + 5:30)
        ist_tz = timezone(timedelta(hours=5, minutes=30))
        now_ist = datetime.now(ist_tz)

        # Trigger in morning window (8:00 AM IST to 8:30 AM IST)
        if now_ist.hour != 8:
            return

        today_key = now_ist.strftime("%Y%m%d")
        if today_key in self._posted_dates:
            return  # Already celebrated today

        holidays = await self.fetch_indian_holidays()
        todays_holidays = [h for h in holidays if h.get("date") == today_key]

        if not todays_holidays:
            return  # No festival/holiday today

        # Take primary festival
        primary_holiday = todays_holidays[0].get("summary", "Indian Festival")
        self._posted_dates.add(today_key)

        log.info(f"🎉 Indian Festival detected for today ({today_key}): {primary_holiday}. Posting celebration...")
        await self.broadcast_festival_celebration(primary_holiday)

    async def broadcast_festival_celebration(self, festival_name: str, test_channel=None) -> discord.Message | None:
        """Composes and broadcasts the official festival embed with AI paragraph and banner."""
        # Find announcements channel
        channel = test_channel
        if not channel:
            guild_id = config.GUILD_ID
            guild = self.bot.get_guild(guild_id) if guild_id else None
            if not guild and self.bot.guilds:
                guild = self.bot.guilds[0]

            if guild:
                channel = guild.get_channel(config.Channels.ANNOUNCEMENTS)
                if not channel:
                    for ch in guild.text_channels:
                        if "announcement" in ch.name.lower():
                            channel = ch
                            break

        if not channel:
            log.warning("Cannot post festival announcement: Announcements channel not found.")
            return None

        # 1. Generate festival text with Gemini AI
        festival_text = await generate_festival_message_with_gemini(festival_name)

        # 2. Pick themed festival banner image
        banner_path_or_url = get_festival_banner(festival_name)
        banner_file = None

        # 3. Build luxury announcement embed
        embed = discord.Embed(
            title=f"🏛️  THE RICHMEN'S ESTATE — HAPPY {festival_name.upper()}!",
            description=festival_text,
            colour=0xD4AF37,  # Imperial Gold
            timestamp=datetime.now(timezone.utc),
        )

        if os.path.exists(banner_path_or_url):
            fname = os.path.basename(banner_path_or_url)
            banner_file = discord.File(banner_path_or_url, filename=fname)
            embed.set_image(url=f"attachment://{fname}")
        else:
            embed.set_image(url=banner_path_or_url)

        embed.set_footer(
            text="The Richmen's Estate • Official Festival Celebration",
            icon_url=self.bot.user.display_avatar.url if self.bot.user else None
        )

        # Optional ping role
        ping_role_id = getattr(config.Roles, "PING_ANNOUNCEMENTS", None)
        content = f"<@&{ping_role_id}>" if ping_role_id else None

        try:
            if banner_file:
                msg = await channel.send(content=content, embed=embed, file=banner_file)
            else:
                msg = await channel.send(content=content, embed=embed)
            log.info(f"✅ Festival celebration for '{festival_name}' posted to #{channel.name}.")
            return msg
        except Exception as e:
            log.error(f"Failed to post festival announcement to #{getattr(channel, 'name', 'unknown')}: {e}")
            return None

    @daily_festival_loop.before_loop
    async def before_daily_festival_loop(self):
        await self.bot.wait_until_ready()
        holidays = await self.fetch_indian_holidays()
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        model_name = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
        ai_state = f"Gemini AI ({model_name}) active" if api_key else "Estate templates fallback active (GEMINI_API_KEY unset)"
        log.info(f"  🎉  Festivals & Holidays : Initialized ({len(holidays)} Indian holidays synced · {ai_state})")

    # ── Slash Commands ─────────────────────────────────────────

    @discord.slash_command(
        name="festival_preview",
        description="Preview a Gemini AI-generated Indian festival greeting and embed. Staff only.",
    )
    @is_staff()
    async def festival_preview(
        self,
        ctx: discord.ApplicationContext,
        festival_name: discord.Option(str, "Name of festival (e.g., Diwali, Independence Day, Holi)", required=True),
    ) -> None:
        """Preview an AI-generated festival greeting embed privately."""
        await ctx.defer(ephemeral=True)

        festival_text = await generate_festival_message_with_gemini(festival_name)
        banner_path_or_url = get_festival_banner(festival_name)
        banner_file = None

        embed = discord.Embed(
            title=f"🏛️  THE RICHMEN'S ESTATE — HAPPY {festival_name.upper()}! [PREVIEW]",
            description=festival_text,
            colour=0xD4AF37,
            timestamp=datetime.now(timezone.utc),
        )
        if os.path.exists(banner_path_or_url):
            fname = os.path.basename(banner_path_or_url)
            banner_file = discord.File(banner_path_or_url, filename=fname)
            embed.set_image(url=f"attachment://{fname}")
        else:
            embed.set_image(url=banner_path_or_url)

        embed.set_footer(text="The Richmen's Estate • Preview Mode (Only visible to you)")

        if banner_file:
            await ctx.respond(embed=embed, file=banner_file, ephemeral=True)
        else:
            await ctx.respond(embed=embed, ephemeral=True)

    @discord.slash_command(
        name="celebrate_festival",
        description="Immediately broadcast an official festival celebration to #announcements. Godfather only.",
    )
    async def celebrate_festival(
        self,
        ctx: discord.ApplicationContext,
        festival_name: discord.Option(str, "Name of the festival or holiday to celebrate", required=True),
    ) -> None:
        """Immediately triggers the official festival announcement in #announcements."""
        if not check_is_godfather(ctx.author):
            await ctx.respond("❌ **Access Denied.** Only The Godfather can trigger an official festival broadcast.", ephemeral=True)
            return

        await ctx.defer(ephemeral=True)
        msg = await self.broadcast_festival_celebration(festival_name)
        if msg:
            await ctx.respond(f"🎉 **Celebration Broadcast Sent!** Check {msg.channel.mention}.", ephemeral=True)
        else:
            await ctx.respond("⚠️ Failed to post celebration. Check server logs.", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(FestivalsCog(bot))
