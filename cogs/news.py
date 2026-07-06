# ============================================================
#  THE ARCHITECT BOT — cogs/news.py
#  Automated Character-Masqueraded Game News Network
#  masquerading dynamically as game-themed characters
# ============================================================

import logging
import asyncio
import aiohttp
import feedparser
import re
import json
from datetime import datetime
import email.utils
import discord
from discord.ext import commands, tasks
from utils.checks import is_staff
import config
from database.db import get_session
from database.models import PublishedNews
from sqlalchemy import select

log = logging.getLogger("architect.news")
class NewsCog(commands.Cog):
 
    # Character configurations mapped to choices
    CHARACTERS = {
        "GTA": {
            "username": "Lester Crest",
            "avatar_url": "https://i.imgur.com/L12sTer.png",
            "colour": 0xC9A84C,  # Estate Gold
            "emoji": "🚗",
            "footer": "Lester Crest · Los Santos Networks",
            "webhook_getter": lambda: config.NewsWebhooks.GTA
        },
        "GTA Weekly": {
            "username": "Lester Crest",
            "avatar_url": "https://i.imgur.com/L12sTer.png",
            "colour": 0xC9A84C,  # Estate Gold
            "emoji": "🚗",
            "footer": "Lester Crest · Los Santos Networks (Weekly)",
            "webhook_getter": lambda: config.NewsWebhooks.GTA_WEEKLY
        },
        "Valorant": {
            "username": "Brimstone",
            "avatar_url": "https://i.imgur.com/BriMsTo.png",
            "colour": 0xE74C3C,  # Fire Red
            "emoji": "🎯",
            "footer": "Brimstone · Kingdom Protocol",
            "webhook_getter": lambda: config.NewsWebhooks.VALORANT
        },
        "Minecraft": {
            "username": "Steve",
            "avatar_url": "https://i.imgur.com/SteVe12.png",
            "colour": 0x2ECC71,  # Emerald Green
            "emoji": "⛏️",
            "footer": "Steve · Overworld Chronicles",
            "webhook_getter": lambda: config.NewsWebhooks.MINECRAFT
        }
    }

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._seeded: bool = False

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self._seeded:
            # Seed feeds in background to avoid blocking discord gateway startup
            self.bot.loop.create_task(self._seed_news_feeds())
            self._seeded = True
        
        if not self.news_poll_loop.is_running():
            self.news_poll_loop.start()

    def cog_unload(self) -> None:
        self.news_poll_loop.cancel()

    def _split_message(self, prefix: str, content: str, limit: int = 2000) -> list[str]:
        """Split a long message into chunks under the Discord character limit, line-by-line."""
        if len(prefix) + len(content) <= limit:
            return [prefix + content]
        
        chunks = []
        current_chunk = prefix
        
        # Split by newlines to keep lines intact
        lines = content.split("\n")
        for line in lines:
            # If a single line exceeds the limit itself, break it by characters
            if len(line) + 1 > limit - len(prefix):
                # Flush current chunk if it has content beyond the prefix
                if current_chunk and current_chunk != prefix:
                    chunks.append(current_chunk.rstrip("\n"))
                    current_chunk = ""
                # Chunk the long line
                max_line_len = limit - 50
                for i in range(0, len(line), max_line_len):
                    chunks.append(line[i:i+max_line_len])
                continue
                
            if len(current_chunk) + len(line) + 1 > limit:
                chunks.append(current_chunk.rstrip("\n"))
                current_chunk = line + "\n"
            else:
                current_chunk += line + "\n"
                
        if current_chunk:
            chunks.append(current_chunk.rstrip("\n"))
            
        return chunks

    def _strip_custom_emojis(self, text: str) -> str:
        if not text:
            return ""
        return re.sub(r'<a?:[a-zA-Z0-9_]+:[0-9]+>', '', text)

    def _clean_embed_custom_emojis(self, embed: discord.Embed) -> discord.Embed:
        try:
            embed_dict = embed.to_dict()
            embed_json = json.dumps(embed_dict)
            cleaned_json = re.sub(r'<a?:[a-zA-Z0-9_]+:[0-9]+>', '', embed_json)
            return discord.Embed.from_dict(json.loads(cleaned_json))
        except Exception as e:
            log.error(f"Error cleaning custom emojis from embed: {e}")
            return embed

    def _parse_app_embed_components(self, raw_components: list) -> discord.Embed | None:
        """
        Parses Discord's new application message layout components (types 10, 17, etc.)
        and reconstructs a standard discord.Embed for mirroring.
        """
        texts = []
        thumbnail_url = None
        image_url = None
        
        def walk(items):
            if not items:
                return
            for item in items:
                if isinstance(item, dict):
                    content = item.get("content", "")
                    if content:
                        # Skip role mentions inside embed
                        if re.match(r'^<@&[0-9]+>$', content.strip()) or content.strip() == "@Gamer":
                            pass
                        else:
                            texts.append(content)
                    nested = item.get("components")
                    if nested:
                        walk(nested)
                    accessory = item.get("accessory")
                    if accessory and isinstance(accessory, dict):
                        media = accessory.get("media")
                        if media and isinstance(media, dict):
                            url = media.get("url")
                            if url:
                                thumbnail_url = url
                    items_list = item.get("items")
                    if items_list and isinstance(items_list, list):
                        for subitem in items_list:
                            if isinstance(subitem, dict):
                                media = subitem.get("media")
                                if media and isinstance(media, dict):
                                    url = media.get("url")
                                    if url:
                                        image_url = url
                                        
        walk(raw_components)
        
        if not texts and not thumbnail_url and not image_url:
            return None
            
        title = "News Update"
        description = ""
        url = None
        footer_text = None
        
        if texts:
            combined = "\n\n".join(texts)
            link_match = re.search(r'\[Open in browser [^\]]+\]\((https?://[^\)]+)\)', combined)
            if link_match:
                url = link_match.group(1)
                
            lines = combined.split("\n")
            title_idx = -1
            for i, line in enumerate(lines):
                if line.startswith("### "):
                    title = line.replace("### ", "").strip()
                    title_idx = i
                    break
            
            desc_lines = []
            for i, line in enumerate(lines):
                if i == title_idx:
                    continue
                if "via freestuffbot.xyz" in line or line.startswith("-# via"):
                    footer_text = line.replace("-# ", "").strip()
                    continue
                desc_lines.append(line)
            description = "\n".join(desc_lines).strip()
            
            # Clean custom emojis or zero-width characters in text
            description = self._strip_custom_emojis(description)
            description = description.replace("\ufeff", "").strip()
            
        embed = discord.Embed(
            title=title,
            description=description,
            colour=0x2ECC71  # Emerald Green
        )
        if url:
            embed.url = url
        if thumbnail_url:
            embed.set_thumbnail(url=thumbnail_url)
        if image_url:
            embed.set_image(url=image_url)
        if footer_text:
            embed.set_footer(text=footer_text)
            
        return embed

    def _replace_external_role_mentions(self, text: str, mention_str: str) -> tuple[str, bool]:
        """
        Scans for external role mentions (like @Esports News, @Announcements, @PingGTAOnline, etc.)
        and replaces them with our local mention_str.
        Returns the updated text and a boolean indicating if a replacement occurred.
        """
        if not text or not mention_str:
            return text, False

        # Pattern for known external role names that are sent as plain text or standard Discord role mentions (<@&ID>)
        pattern = r'@(?:Esports\s+News|Announcements|PingGTAOnline|Patch\s+Notes|Game\s+Updates|GTAOnline|GTAV|GTA6|Valorant|GTA)\b|<@&[0-9]+>'
        
        updated_text, count = re.subn(pattern, mention_str, text, flags=re.IGNORECASE)
        return updated_text, count > 0

    # ── Database Helpers ──────────────────────────────────────────

    async def _is_article_published(self, game: str, article_id: str) -> bool:
        """Check if an article has already been published for a specific game."""
        try:
            async with await get_session() as session:
                result = await session.execute(
                    select(PublishedNews).where(
                        PublishedNews.game == game,
                        PublishedNews.article_id == article_id
                    )
                )
                return result.scalar_one_or_none() is not None
        except Exception as e:
            log.error(f"Error checking published status for {game} / {article_id}: {e}")
            # Safe fallback: return True so we don't accidentally double-post during DB issues
            return True

    async def _mark_article_published(self, game: str, article_id: str) -> None:
        """Mark an article as published in the database."""
        try:
            async with await get_session() as session:
                news = PublishedNews(game=game, article_id=article_id)
                session.add(news)
                await session.commit()
                log.debug(f"Saved published article {article_id} for {game} to database.")
        except Exception as e:
            log.error(f"Error marking article published for {game} / {article_id}: {e}")

    async def _is_table_empty_for_game(self, game: str) -> bool:
        """Check if a specific game news feed has never been registered in the DB."""
        try:
            async with await get_session() as session:
                result = await session.execute(
                    select(PublishedNews).where(PublishedNews.game == game).limit(1)
                )
                return result.scalar_one_or_none() is None
        except Exception as e:
            log.error(f"Error checking if table is empty for {game}: {e}")
            return False

    # ── Feed Extractors ───────────────────────────────────────────

    def _make_absolute(self, url: str, base_url: str) -> str:
        """Ensure the URL is a fully qualified absolute URL starting with http/https."""
        if not url:
            return ""
        url = url.strip()
        if url.startswith("//"):
            return f"https:{url}"
        if url.startswith("/"):
            base = base_url.rstrip("/")
            return f"{base}/{url.lstrip('/')}"
        return url

    # GTA and Valorant web scrapers have been deleted as their news is mirrored directly from followed raw server channels.

    async def _fetch_minecraft_news(self, session: aiohttp.ClientSession) -> list[dict]:
        """Fetch the latest Minecraft news from the official launcher news JSON endpoint."""
        url = "https://launchercontent.mojang.com/news.json"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/120.0.0.0'
        }
        articles = []
        try:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=25)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    entries = data.get("entries", [])
                    for entry in entries:
                        if entry.get("tag") == "News":
                            link = entry.get("readMoreLink", "")
                            title = entry.get("title", "New Minecraft Announcement")
                            desc = entry.get("text", "")
                            
                            # Get news page image url, fallback to play page image, fallback to none
                            image_data = entry.get("newsPageImage") or entry.get("playPageImage") or {}
                            image_url = image_data.get("url", "")
                            
                            # Ensure links and images are absolute
                            link = self._make_absolute(link, "https://www.minecraft.net")
                            image = self._make_absolute(image_url, "https://launchercontent.mojang.com") if image_url else None
                            
                            # Parse Date
                            pub_date = None
                            raw_date = entry.get("date")
                            if raw_date:
                                try:
                                    pub_date = datetime.strptime(raw_date, "%Y-%m-%d")
                                except Exception:
                                    pass

                            articles.append({
                                "id": link,
                                "title": title,
                                "link": link,
                                "description": desc or "Check out the latest news from Mojang Studios.",
                                "image": image,
                                "date": pub_date
                            })
                            if len(articles) >= 5:
                                break
                else:
                    log.warning(f"Failed to fetch Minecraft news (status {resp.status})")
        except asyncio.TimeoutError:
            log.warning("Timeout fetching Minecraft news (Mojang API is slow or unresponsive).")
        except aiohttp.ClientError as e:
            log.warning(f"Network error fetching Minecraft news: {e}")
        except Exception as e:
            log.error(f"Failed to fetch Minecraft news: {e}", exc_info=True)

        return articles


    # ── Core Seeding & Polling Loops ──────────────────────────────

    async def _seed_news_feeds(self) -> None:
        """Seed news database table on startup to prevent flood-posting on bot restart."""
        log.info("Seeding Game News feeds database table...")
        async with aiohttp.ClientSession() as session:
            # Seeding is only needed for Minecraft as GTA and Valorant use Discord channel mirroring
            if await self._is_table_empty_for_game("Minecraft"):
                log.info("  Seeding Minecraft news feed...")
                articles = await self._fetch_minecraft_news(session)
                if articles:
                    await self._mark_article_published("Minecraft", articles[0]["id"])
                    log.info(f"  Minecraft news feed seeded with latest ID: {articles[0]['id']}")
        
        log.info("Game News feeds database seeding complete.")

    async def _poll_game_news(self, force_notify_channel: discord.TextChannel | None = None) -> int:
        """Poll Minecraft news feed, post new articles via webhook, and return number of published posts."""
        published_count = 0
        async with aiohttp.ClientSession() as session:
            # Minecraft (GTA and Valorant automated scraping is disabled as they use real-time Discord channel mirroring)
            mc_url = config.NewsWebhooks.MINECRAFT
            if mc_url:
                mc_posts = await self._fetch_minecraft_news(session)
                for post in reversed(mc_posts):
                    if not await self._is_article_published("Minecraft", post["id"]):
                        await self._post_webhook_announcement("Minecraft", post, mc_url, session)
                        await self._mark_article_published("Minecraft", post["id"])
                        published_count += 1
                        await asyncio.sleep(1)
                        
        return published_count

    async def _post_webhook_announcement(self, game: str, post: dict, webhook_url: str, session: aiohttp.ClientSession) -> None:
        """Create a beautiful game-themed embed card and dispatch to Discord Webhook."""
        char = self.CHARACTERS[game]
        
        embed = discord.Embed(
            title=f"{char['emoji']}  {post['title']}",
            description=post["description"],
            url=post["link"],
            colour=char["colour"],
            timestamp=post.get("date") or discord.utils.utcnow()
        )
        if post["image"]:
            embed.set_image(url=post["image"])
            
        embed.set_footer(
            text=f"{char['footer']} · The Richmen's",
            icon_url=char["avatar_url"]
        )
        
        try:
            webhook = discord.Webhook.from_url(webhook_url, session=session)
            
            # Fetch Minecraft role for mention in the webhook
            guild = self.bot.get_guild(config.GUILD_ID)
            mc_role = guild.get_role(config.Roles.MINECRAFT) if guild else None
            mention_str = mc_role.mention if mc_role else "@Minecraft"

            await webhook.send(
                content=mention_str,
                embed=embed,
                username=char["username"],
                avatar_url=char["avatar_url"]
            )
            log.info(f"📢  Automated News broadcasted: '{post['title']}' as {char['username']} ({game})")
        except Exception as e:
            log.error(f"Failed to send webhook update for {game}: {e}")

    @tasks.loop(minutes=30)
    async def news_poll_loop(self) -> None:
        """Core background task loop to check game news feeds every 30 minutes."""
        try:
            await self._poll_game_news()
        except Exception as e:
            log.error(f"Error in automated news poll loop: {e}")

    # ── Slash Commands ────────────────────────────────────────────

    @discord.slash_command(
        name="check-news",
        description="Manually force a scan of the Game News feeds immediately. Staff only."
    )
    @is_staff()
    async def check_news(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)
        try:
            count = await self._poll_game_news()
            embed = discord.Embed(
                title="📰  News Feed Scan Completed",
                description=(
                    f"**Scan Status:** Successful 🟢\n"
                    f"**New Broadcasts Published:** {count} game posts 🚀\n\n"
                    "Feeds checked: RockstarINTEL (GTA), PlayValorant news, Mojang feed (Minecraft)."
                ),
                colour=0xC9A84C  # Gold
            )
            embed.set_footer(text="The Richmen's news Network · Est. 2024")
            await ctx.respond(embed=embed, ephemeral=True)
        except Exception as e:
            log.error(f"Manual news check failed: {e}")
            await ctx.respond(f"❌ News scan failed with error: {e}", ephemeral=True)

    @discord.slash_command(
        name="publish-news-manual",
        description="Manually post a customized game news update via the game's webhook. Staff only."
    )
    @is_staff()
    async def publish_news_manual(
        self,
        ctx: discord.ApplicationContext,
        game: discord.Option(
            str,
            "The game to publish news for",
            choices=["GTA", "Valorant", "Minecraft"],
            required=True
        ),
        title: discord.Option(
            str,
            "The header / title of the news",
            required=True
        ),
        content: discord.Option(
            str,
            "The main body text of the news (use \\n for newlines)",
            required=True
        ),
        image: discord.Option(
            str,
            "Optional decorative image/banner URL",
            required=False,
            default=None
        )
    ) -> None:
        await ctx.defer(ephemeral=True)

        char = self.CHARACTERS.get(game)
        if not char:
            await ctx.respond("❌ Invalid game choice.", ephemeral=True)
            return

        webhook_url = char["webhook_getter"]()
        if not webhook_url:
            await ctx.respond(
                f"❌ Webhook URL for **{game}** is not configured in `.env`.",
                ephemeral=True
            )
            return

        # Fetch the specific game role for mention
        guild = ctx.guild or self.bot.get_guild(config.GUILD_ID)
        if game == "GTA":
            target_role_id = config.Roles.GTA
            default_mention = "@GTA"
        elif game == "Valorant":
            target_role_id = config.Roles.VALORANT
            default_mention = "@Valorant"
        else:  # Minecraft
            target_role_id = config.Roles.MINECRAFT
            default_mention = "@Minecraft"

        role = guild.get_role(target_role_id) if guild else None
        mention_str = role.mention if role else default_mention

        # Build the themed announcement embed
        formatted_content = content.replace("\\n", "\n")
        embed = discord.Embed(
            title=f"{char['emoji']}  {title}",
            description=formatted_content,
            colour=char["colour"],
            timestamp=discord.utils.utcnow()
        )

        if image:
            embed.set_image(url=image.strip())

        embed.set_footer(
            text=f"{char['footer']} · The Richmen's",
            icon_url=char["avatar_url"]
        )

        try:
            async with aiohttp.ClientSession() as session:
                webhook = discord.Webhook.from_url(webhook_url, session=session)
                await webhook.send(
                    content=mention_str,
                    embed=embed,
                    username=char["username"],
                    avatar_url=char["avatar_url"]
                )
        except Exception as e:
            log.error(f"Failed to post manual news via webhook: {e}")
            await ctx.respond(f"❌ Failed to post news: {e}", ephemeral=True)
            return

        # Confirm success
        confirm = discord.Embed(
            title="✨  Manual News Published Successfully!",
            description=f"Your custom announcement has been broadcasted via **{char['username']}** webhook with {mention_str} ping.",
            colour=0x2ECC71  # Success Green
        )
        confirm.set_footer(text="The Richmen's · Est. 2024")

        await ctx.respond(embed=confirm, ephemeral=True)
        log.info(f"{ctx.author} manually published {game} news: '{title}' via webhook")

    @discord.slash_command(
        name="test-news",
        description="Fetch and preview the latest news article/post for a game styled as the character. Staff only."
    )
    @is_staff()
    async def test_news(
        self,
        ctx: discord.ApplicationContext,
        game: discord.Option(
            str,
            "The game/feed to fetch news for",
            choices=["GTA", "GTA Weekly", "Valorant", "Minecraft", "Free Loot"],
            required=True
        )
    ) -> None:
        await ctx.defer(ephemeral=True)

        if game in ["GTA", "GTA Weekly", "Valorant", "Free Loot"]:
            # Route to respective raw channels for mirrored news games
            if game == "GTA":
                channel_id = config.Channels.GTA_NORMAL
                preview_title = "Latest GTA News Mirror Preview"
            elif game == "GTA Weekly":
                channel_id = config.Channels.GTA_WEEKLY
                preview_title = "Latest GTA Weekly Mirror Preview"
            elif game == "Valorant":
                channel_id = config.Channels.VALO_RAW
                preview_title = "Latest Valorant Mirror Preview"
            elif game == "Free Loot":
                channel_id = config.Channels.FREE_LOOT_RAW
                preview_title = "Latest Free Loot Mirror Preview"

            if not channel_id:
                await ctx.respond(f"❌ {game} raw channel ID is not configured in `.env`.", ephemeral=True)
                return

            channel = self.bot.get_channel(channel_id)
            if not channel:
                try:
                    channel = await self.bot.fetch_channel(channel_id)
                except Exception:
                    pass
            if not channel:
                await ctx.respond(f"❌ {game} raw channel (`{channel_id}`) is not found or bot does not have access.", ephemeral=True)
                return
            
            try:
                # Fetch history using the flattened message collection
                messages = await channel.history(limit=1).flatten()
                if not messages:
                    await ctx.respond(f"❌ No recent messages found in the {game} raw channel to test with.", ephemeral=True)
                    return
                
                message = messages[0]
                
                # Format exactly like mirroring (forward files and clone rich embeds)
                files_to_send = []
                for att in message.attachments:
                    try:
                        file = await att.to_file()
                        files_to_send.append(file)
                    except Exception:
                        pass

                embeds_to_send = []
                if message.embeds:
                    for src_embed in message.embeds:
                        if not message.author.bot and src_embed.type in ["article", "link"]:
                            continue
                        cleaned_embed = self._clean_embed_custom_emojis(src_embed)
                        embeds_to_send.append(cleaned_embed)

                # Fallback: if no standard embeds but components exist, reconstruct from components
                if not embeds_to_send:
                    try:
                        raw_msg = await self.bot.http.get_message(message.channel.id, message.id)
                        raw_components = raw_msg.get("components", [])
                        if raw_components:
                            app_embed = self._parse_app_embed_components(raw_components)
                            if app_embed:
                                embeds_to_send.append(app_embed)
                    except Exception as e:
                        log.error(f"Failed to parse app components fallback for {game} test-news: {e}")

                # Fetch the specific game role for mention
                guild = ctx.guild
                mention_str = ""
                if game in ["GTA", "GTA Weekly"]:
                    target_role_id = config.Roles.GTA
                    default_mention = "@GTA"
                    role = guild.get_role(target_role_id) if guild else None
                    mention_str = role.mention if role else default_mention
                elif game == "Valorant":
                    target_role_id = config.Roles.VALORANT
                    default_mention = "@Valorant"
                    role = guild.get_role(target_role_id) if guild else None
                    mention_str = role.mention if role else default_mention
                elif game == "Minecraft":
                    target_role_id = config.Roles.MINECRAFT
                    default_mention = "@Minecraft"
                    role = guild.get_role(target_role_id) if guild else None
                    mention_str = role.mention if role else default_mention
                elif game == "Free Loot":
                    target_role_id = config.Roles.GAMER
                    default_mention = "@Gamer"
                    role = guild.get_role(target_role_id) if guild else None
                    mention_str = role.mention if role else default_mention

                raw_content = self._strip_custom_emojis(message.content or "")
                
                # Replace external role mentions for GTA/Valorant, but not Free Loot
                if game != "Free Loot" and mention_str:
                    raw_content, replaced = self._replace_external_role_mentions(raw_content, mention_str)
                    if replaced:
                        prefix = f"📢 **{preview_title}**:\n\n"
                    else:
                        prefix = f"📢 **{preview_title}**:\n\n{mention_str}\n"
                else:
                    if mention_str:
                        prefix = f"📢 **{preview_title}**:\n\n{mention_str}\n"
                    else:
                        prefix = f"📢 **{preview_title}**:\n\n"
                chunks = self._split_message(prefix, raw_content)

                if len(chunks) > 1:
                    # Respond with the first chunk as plain text
                    await ctx.respond(content=chunks[0], ephemeral=True)
                    # Send middle chunks as plain text followups
                    for chunk in chunks[1:-1]:
                        await ctx.send_followup(content=chunk, ephemeral=True)
                    # Send the last chunk with embeds and files
                    last_kwargs = {
                        "content": chunks[-1],
                        "ephemeral": True
                    }
                    if embeds_to_send:
                        last_kwargs["embeds"] = embeds_to_send
                    if files_to_send:
                        last_kwargs["files"] = files_to_send
                    await ctx.send_followup(**last_kwargs)
                else:
                    # Single chunk - respond with embeds and files
                    kwargs = {
                        "content": chunks[0],
                        "ephemeral": True
                    }
                    if embeds_to_send:
                        kwargs["embeds"] = embeds_to_send
                    if files_to_send:
                        kwargs["files"] = files_to_send
                    await ctx.respond(**kwargs)

                log.info(f"{ctx.author} ran news feed test for {game}.")
            except Exception as e:
                log.error(f"News feed test failed for {game}: {e}", exc_info=True)
                await ctx.respond(f"❌ Failed to fetch {game} message: {e}", ephemeral=True)
            return

        # Minecraft live news feed test (utilizes automated background Mojang API fetching)
        async with aiohttp.ClientSession() as session:
            try:
                posts = await self._fetch_minecraft_news(session)
                if not posts:
                    await ctx.respond("❌ No news articles found from the live Minecraft feed.", ephemeral=True)
                    return

                # Grab the absolute latest article
                post = posts[0]

                # Construct character-branded embed card
                embed = discord.Embed(
                    title=f"⛏️  {post['title']}",
                    description=post["description"],
                    url=post["link"],
                    colour=0x2ECC71,  # Emerald Green
                    timestamp=post.get("date") or discord.utils.utcnow()
                )
                if post["image"]:
                    embed.set_image(url=post["image"])
                    
                embed.set_footer(
                    text="Steve · Overworld Chronicles · The Richmen's",
                    icon_url="https://i.imgur.com/SteVe12.png"
                )

                # Fetch Minecraft role for mention
                guild = ctx.guild
                mc_role = guild.get_role(config.Roles.MINECRAFT) if guild else None
                mention_str = mc_role.mention if mc_role else "@Minecraft"

                await ctx.respond(
                    content=f"📢 **Latest Live Feed Article for Minecraft**:\n{mention_str}",
                    embed=embed,
                    ephemeral=True
                )
                log.info(f"{ctx.author} ran live news feed test for Minecraft showing article '{post['title']}'.")
            except Exception as e:
                log.error(f"Live news feed test failed for Minecraft: {e}", exc_info=True)
                await ctx.respond(f"❌ Failed to fetch live news for Minecraft: {e}", ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        """Listen to weekly updates, normal news, and Valorant channels in the other server and mirror them."""
        # Check channel matches
        is_gta_weekly = message.channel.id == config.Channels.GTA_WEEKLY
        is_gta_normal = message.channel.id == config.Channels.GTA_NORMAL
        is_valo_raw = message.channel.id == config.Channels.VALO_RAW
        is_free_loot = message.channel.id == config.Channels.FREE_LOOT_RAW

        if not (is_gta_weekly or is_gta_normal or is_valo_raw or is_free_loot):
            return

        # Sleep briefly to allow embeds and attachments to fully load, then refetch the message
        await asyncio.sleep(2)
        try:
            message = await message.channel.fetch_message(message.id)
        except Exception as e:
            log.warning(f"Failed to refetch message {message.id} for news mirroring: {e}")

        # Handle direct bot mirroring for public channels
        if is_free_loot:
            target_channel_id = config.Channels.FREE_LOOT_PUBLIC
            feed_name = "Free Loot"

            if not target_channel_id:
                log.warning(f"Target public channel for {feed_name} is not configured.")
                return

            target_channel = self.bot.get_channel(target_channel_id)
            if not target_channel:
                try:
                    target_channel = await self.bot.fetch_channel(target_channel_id)
                except Exception as e:
                    log.error(f"Failed to fetch public channel {target_channel_id} for {feed_name}: {e}")
                    return

            log.info(f"Detected new message in raw channel {message.channel.id} for {feed_name}. Mirroring directly as bot...")
            try:
                # Resolve the Gamer role mention
                guild = message.guild or self.bot.get_guild(config.GUILD_ID)
                role = guild.get_role(config.Roles.GAMER) if guild else None
                mention_str = role.mention if role else "@Gamer"

                raw_content = self._strip_custom_emojis(message.content or "")
                prefix = f"{mention_str}\n"
                chunks = self._split_message(prefix, raw_content)

                # Extract files as discord.File objects to forward them exactly
                files_to_send = []
                for att in message.attachments:
                    try:
                        file = await att.to_file()
                        files_to_send.append(file)
                    except Exception as e:
                        log.error(f"Failed to convert attachment {att.name}: {e}")

                # Clone embeds if they exist (skipping auto-generated link previews)
                embeds_to_send = []
                if message.embeds:
                    for src_embed in message.embeds:
                        if not message.author.bot and src_embed.type in ["article", "link"]:
                            continue
                        cleaned_embed = self._clean_embed_custom_emojis(src_embed)
                        embeds_to_send.append(cleaned_embed)

                # Fallback: if no standard embeds but components exist, reconstruct from components
                if not embeds_to_send:
                    try:
                        raw_msg = await self.bot.http.get_message(message.channel.id, message.id)
                        raw_components = raw_msg.get("components", [])
                        if raw_components:
                            app_embed = self._parse_app_embed_components(raw_components)
                            if app_embed:
                                embeds_to_send.append(app_embed)
                    except Exception as e:
                        log.error(f"Failed to parse app components fallback for {feed_name}: {e}")

                # Check if there is any actual content (text, embeds, or files) to send
                has_substance = bool(embeds_to_send) or bool(files_to_send) or bool(raw_content.strip() and raw_content.strip() != mention_str.strip())
                if not has_substance:
                    log.info(f"Skipping empty or substance-less {feed_name} message.")
                    return

                # Send all chunks except the last one as plain text
                for chunk in chunks[:-1]:
                    await target_channel.send(content=chunk)
                
                # Send the last chunk with embeds and files
                last_kwargs = {
                    "content": chunks[-1] if chunks else ""
                }
                if embeds_to_send:
                    last_kwargs["embeds"] = embeds_to_send
                if files_to_send:
                    last_kwargs["files"] = files_to_send
                    
                await target_channel.send(**last_kwargs)
                log.info(f"Successfully mirrored {feed_name} message to public channel.")
            except Exception as e:
                log.error(f"Failed to mirror {feed_name} message to public channel: {e}")
            return

        # Determine mention role based on channel / game category
        guild = message.guild or self.bot.get_guild(config.GUILD_ID)
        if is_gta_normal or is_gta_weekly:
            target_role_id = config.Roles.GTA
            default_mention = "@GTA"
        else: # is_valo_raw
            target_role_id = config.Roles.VALORANT
            default_mention = "@Valorant"

        role = guild.get_role(target_role_id) if guild else None
        mention_str = role.mention if role else default_mention

        # Construct content with the mention using _split_message
        raw_content = self._strip_custom_emojis(message.content or "")
        
        # Replace external role mentions with our own
        raw_content, replaced = self._replace_external_role_mentions(raw_content, mention_str)
        if replaced:
            prefix = ""
        else:
            prefix = f"{mention_str}\n"
            
        chunks = self._split_message(prefix, raw_content)

        # Extract files as discord.File objects to forward them exactly as in the raw chat
        files_to_send = []
        for att in message.attachments:
            try:
                file = await att.to_file()
                files_to_send.append(file)
            except Exception as e:
                log.error(f"Failed to convert attachment {att.name}: {e}")

        # Clone embeds if they exist (skipping auto-generated link previews)
        embeds_to_send = []
        if message.embeds:
            for src_embed in message.embeds:
                if not message.author.bot and src_embed.type in ["article", "link"]:
                    continue
                cleaned_embed = self._clean_embed_custom_emojis(src_embed)
                embeds_to_send.append(cleaned_embed)

        # Fallback: if no standard embeds but components exist, reconstruct from components
        if not embeds_to_send:
            try:
                raw_msg = await self.bot.http.get_message(message.channel.id, message.id)
                raw_components = raw_msg.get("components", [])
                if raw_components:
                    app_embed = self._parse_app_embed_components(raw_components)
                    if app_embed:
                        embeds_to_send.append(app_embed)
            except Exception as e:
                log.error(f"Failed to parse app components fallback for channel {message.channel.id}: {e}")

        if is_gta_normal:
            webhook_url = config.NewsWebhooks.GTA
            char_key = "GTA"
        elif is_gta_weekly:
            webhook_url = config.NewsWebhooks.GTA_WEEKLY
            char_key = "GTA Weekly"
        else:  # is_valo_raw
            webhook_url = config.NewsWebhooks.VALORANT
            char_key = "Valorant"

        if not webhook_url:
            log.warning(f"Webhook URL for {char_key} is not configured.")
            return

        char = self.CHARACTERS[char_key]

        log.info(f"Detected new {char_key} message in channel {message.channel.id}. Mirroring via webhook as {char['username']}...")
        try:
            async with aiohttp.ClientSession() as session:
                webhook = discord.Webhook.from_url(webhook_url, session=session)
                
                # Send all chunks except the last one as plain text
                for chunk in chunks[:-1]:
                    await webhook.send(
                        content=chunk,
                        username=char["username"],
                        avatar_url=char["avatar_url"]
                    )
                
                # Send the last chunk with embeds and files
                last_kwargs = {
                    "content": chunks[-1],
                    "username": char["username"],
                    "avatar_url": char["avatar_url"]
                }
                if embeds_to_send:
                    last_kwargs["embeds"] = embeds_to_send
                if files_to_send:
                    last_kwargs["files"] = files_to_send
                    
                await webhook.send(**last_kwargs)
            log.info(f"Successfully mirrored {char_key} message via webhook.")
        except Exception as e:
            log.error(f"Failed to mirror {char_key} message via webhook: {e}")


def setup(bot: discord.Bot):
    bot.add_cog(NewsCog(bot))
