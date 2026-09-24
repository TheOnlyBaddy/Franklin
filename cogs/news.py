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
from dataclasses import dataclass, field
from datetime import datetime, timezone
import email.utils
import discord
from discord.ext import commands, tasks
from utils.checks import is_staff
import config
from database.db import get_session
from database.models import PublishedNews
from sqlalchemy import select

log = logging.getLogger("architect.news")


def is_bot_role(role: discord.Role) -> bool:
    return role.is_bot_managed() or role.is_integration() or role.name == "@everyone"


@dataclass
class EstateNewsConfig:
    """Centralized configuration state model for estate news creation session."""
    title: str = "Unspecified Title"
    content: str | None = None
    image_url: str | None = None
    image_file: discord.Attachment | None = None
    target_channel: discord.TextChannel | None = None
    extra_roles: list[discord.Role] = field(default_factory=list)
    ping_input_str: str = ""
    author: discord.Member | None = None


def get_estate_news_ping_str(guild: discord.Guild | None, config_data: EstateNewsConfig) -> str | None:
    """Resolve role mentions for news announcement from role picker or text input."""
    if config_data.extra_roles:
        return ", ".join(r.mention for r in config_data.extra_roles)
    
    ping_input = config_data.ping_input_str.strip().lower() if config_data.ping_input_str else ""
    if not ping_input:
        return None

    if ping_input in ["everyone", "@everyone"]:
        return "@everyone"
    elif ping_input in ["here", "@here"]:
        return "@here"
    elif "gentlemen" in ping_input and guild:
        role_id = getattr(config.Roles, "GENTLEMEN", 0)
        role = guild.get_role(role_id) if role_id else discord.utils.get(guild.roles, name="Gentlemen")
        return role.mention if role else "@Gentlemen"
    elif "stranger" in ping_input and guild:
        role_id = getattr(config.Roles, "STRANGERS", 0)
        role = guild.get_role(role_id) if role_id else discord.utils.get(guild.roles, name="Strangers")
        return role.mention if role else "@Strangers"
    elif guild:
        role = discord.utils.get(guild.roles, name=ping_input)
        return role.mention if role else f"**@{ping_input}**"
    
    return f"**@{ping_input}**"


def build_estate_news_preview_embed(config_data: EstateNewsConfig, guild: discord.Guild | None) -> discord.Embed:
    """Build the official preview embed for estate news announcements."""
    title_text = config_data.title if config_data.title else "Unspecified Title"
    desc_text = config_data.content if config_data.content else "*No content set yet. Click '🚀 Publish Announcement' below to enter announcement text.*"

    embed = discord.Embed(
        title=f"📣  {title_text}",
        description=desc_text,
        colour=0xC9A84C,  # Executive Gold
        timestamp=datetime.now(timezone.utc),
    )

    author_name = config_data.author.display_name if config_data.author else "Staff"
    author_icon = config_data.author.display_avatar.url if (config_data.author and config_data.author.display_avatar) else None
    embed.set_footer(
        text=f"Announced by {author_name} · The Richmen's",
        icon_url=author_icon,
    )

    if config_data.image_file:
        embed.set_image(url=f"attachment://{config_data.image_file.filename}")
    elif config_data.image_url:
        embed.set_image(url=config_data.image_url)

    return embed


def validate_estate_news_config(config_data: EstateNewsConfig, guild: discord.Guild | None) -> tuple[bool, str]:
    """Validate estate news config before executing publish."""
    if not config_data.title or config_data.title.strip() == "" or config_data.title == "Unspecified Title":
        return False, "Title is required"
    if not config_data.content or config_data.content.strip() == "":
        return False, "Content text is required"
    if len(config_data.content) > 4000:
        return False, "Content exceeds 4000 characters limit"
    if config_data.image_url and not (config_data.image_url.startswith("http://") or config_data.image_url.startswith("https://")):
        return False, "Banner image URL must start with http:// or https://"
    target = config_data.target_channel
    if not target:
        return False, "No valid target channel selected"
    if guild and guild.me:
        perms = target.permissions_for(guild.me)
        if not perms.send_messages or not perms.embed_links:
            return False, f"Bot lacks permissions to post in #{target.name}"
    return True, "Ready"


class CreateEstateNewsModal(discord.ui.Modal):
    """Form modal for filling mandatory Headline & News Story, optional Banner URL & Ping Role."""
    def __init__(self, setup_view: "EstateNewsSetupView"):
        super().__init__(title="📰 Publish Official Estate News")
        self.setup_view = setup_view
        current_data = setup_view.config_data

        self.title_input = discord.ui.InputText(
            label="Headline / News Title *",
            placeholder="e.g. Executive Announcement — Estate Upgrade v2.5",
            style=discord.InputTextStyle.short,
            value="" if current_data.title == "Unspecified Title" else current_data.title,
            required=True,
            max_length=120,
        )
        self.add_item(self.title_input)

        self.message_input = discord.ui.InputText(
            label="News Story / Body *",
            placeholder="Enter the official estate news announcement content...",
            style=discord.InputTextStyle.paragraph,
            value=current_data.content or "",
            required=True,
            max_length=4000,
        )
        self.add_item(self.message_input)

        self.image_url_input = discord.ui.InputText(
            label="Banner / Image URL (Optional)",
            placeholder="https://i.imgur.com/example.png",
            style=discord.InputTextStyle.short,
            value=current_data.image_url or "",
            required=False,
            max_length=500,
        )
        self.add_item(self.image_url_input)

        self.ping_role_input = discord.ui.InputText(
            label="Ping Role (Optional)",
            placeholder="Type 'everyone', 'gentlemen', 'strangers', or leave blank",
            style=discord.InputTextStyle.short,
            value=current_data.ping_input_str or "",
            required=False,
            max_length=100,
        )
        self.add_item(self.ping_role_input)

    async def callback(self, interaction: discord.Interaction):
        self.setup_view.config_data.title = self.title_input.value.strip()
        self.setup_view.config_data.content = self.message_input.value.strip()
        self.setup_view.config_data.image_url = self.image_url_input.value.strip() if self.image_url_input.value else None
        if self.ping_role_input.value and self.ping_role_input.value.strip():
            self.setup_view.config_data.ping_input_str = self.ping_role_input.value.strip()

        await interaction.response.defer(ephemeral=True)
        await self.setup_view.execute_publish(interaction)


class EstateNewsRoleSelect(discord.ui.Select):
    def __init__(self, config_data: EstateNewsConfig):
        self.config_data = config_data
        super().__init__(
            select_type=discord.ComponentType.role_select,
            placeholder="🏷️ Select Notification Ping Roles",
            min_values=0,
            max_values=5,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild and self.values:
            roles = []
            for item in self.values:
                r_obj = None
                if isinstance(item, discord.Role):
                    r_obj = item
                elif hasattr(item, "id") and interaction.guild:
                    r_obj = interaction.guild.get_role(item.id)
                elif isinstance(item, str) and item.isdigit() and interaction.guild:
                    r_obj = interaction.guild.get_role(int(item))

                if r_obj and not is_bot_role(r_obj):
                    roles.append(r_obj)
            self.config_data.extra_roles = roles
        else:
            self.config_data.extra_roles = []
        await self.view.update_view(interaction)


class EstateNewsSetupView(discord.ui.View):
    """Interactive control center view for creating and publishing server announcements and estate news."""
    def __init__(self, config_data: EstateNewsConfig, author: discord.Member, ctx_channel: discord.TextChannel | None = None):
        super().__init__(timeout=900)
        self.config_data = config_data
        self.author = author
        self.message: discord.InteractionMessage | None = None

        target_ch_id = getattr(config.Channels, "ESTATE_NEWS", 0) or getattr(config.Channels, "ANNOUNCEMENTS", 0)
        default_ch = config_data.target_channel or (author.guild.get_channel(target_ch_id) if (author.guild and target_ch_id) else None) or ctx_channel
        self.config_data.target_channel = default_ch if isinstance(default_ch, discord.TextChannel) else None

        self.role_select = EstateNewsRoleSelect(config_data)
        self.add_item(self.role_select)

        self.btn_cancel = discord.ui.Button(label="Cancel", emoji="❌", style=discord.ButtonStyle.secondary, row=1)
        self.btn_cancel.callback = self._on_btn_cancel
        self.add_item(self.btn_cancel)

        self.btn_publish = discord.ui.Button(
            label="Publish Announcement",
            emoji="🚀",
            style=discord.ButtonStyle.success,
            custom_id="news_publish_btn",
            row=1,
        )
        self.btn_publish.callback = self._on_btn_publish
        self.add_item(self.btn_publish)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(
                "❌ Only the command author can control this Announcement Control Center session.",
                ephemeral=True
            )
            return False
        return True

    async def _on_btn_cancel(self, interaction: discord.Interaction):
        self.disable_all_items()
        content = "❌ **Announcement setup session cancelled.**"
        await interaction.response.edit_message(content=content, embed=None, view=self)
        self.stop()

    async def _on_btn_publish(self, interaction: discord.Interaction):
        modal = CreateEstateNewsModal(setup_view=self)
        await interaction.response.send_modal(modal)

    async def update_view(self, interaction: discord.Interaction):
        embed = build_estate_news_preview_embed(self.config_data, interaction.guild)

        target_ch_str = self.config_data.target_channel.mention if self.config_data.target_channel else "#announcements"
        pings_str = get_estate_news_ping_str(interaction.guild, self.config_data) or "@Announcements"
        status_indicator = "🟢 **READY TO LAUNCH**" if (self.config_data.title and self.config_data.title != "Unspecified Title" and self.config_data.content) else "⚠️ **INCOMPLETE** — Title & Content required"

        header_text = (
            "📢 **ANNOUNCEMENT CONTROL CENTER**\n"
            "*Review your server announcement before publishing*\n\n"
            f"**Status:** {status_indicator}\n"
            f"**Target Channel:** {target_ch_str}\n"
            f"**Target Pings:** {pings_str}"
        )

        if interaction.response.is_done():
            await interaction.followup.edit_message(message_id=interaction.message.id, content=header_text, embed=embed, view=self)
        else:
            await interaction.response.edit_message(content=header_text, embed=embed, view=self)

    async def execute_publish(self, interaction: discord.Interaction):
        target = self.config_data.target_channel or interaction.channel
        if not target or not isinstance(target, discord.TextChannel):
            await interaction.followup.send("❌ Target channel invalid or inaccessible.", ephemeral=True)
            return

        embed = build_estate_news_preview_embed(self.config_data, interaction.guild)

        file = None
        if self.config_data.image_file:
            try:
                file = await self.config_data.image_file.to_file()
                embed.set_image(url=f"attachment://{file.filename}")
            except Exception as e:
                log.warning(f"  ⚠️  Staff Action    : Could not convert news image attachment — {e}")
        elif self.config_data.image_url:
            embed.set_image(url=self.config_data.image_url)

        ping_str = get_estate_news_ping_str(interaction.guild, self.config_data)
        content_msg = f"📢 {ping_str}" if ping_str else None

        try:
            kwargs = {
                "content": content_msg,
                "embed": embed,
                "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=True),
            }
            if file:
                kwargs["file"] = file

            pub_msg = await target.send(**kwargs)
            await interaction.followup.send(f"✅ Estate News **'{self.config_data.title}'** posted successfully to {target.mention}!", ephemeral=True)
            log.info(f"  📰  Estate News     : @{interaction.user.name} posted news to #{target.name}: '{self.config_data.title}'")

            # Save AnnouncementRecord to DB
            try:
                from database.db import get_session
                from database.models import AnnouncementRecord

                async with get_session() as session:
                    ann_rec = AnnouncementRecord(
                        guild_id=interaction.guild.id if interaction.guild else 0,
                        channel_id=target.id,
                        message_id=pub_msg.id,
                        author_id=interaction.user.id,
                        category="ESTATE_NEWS",
                        title=self.config_data.title,
                        content=self.config_data.content or "",
                        image_url=self.config_data.image_url,
                        pings=ping_str,
                    )
                    session.add(ann_rec)
                    await session.commit()
                    log.info(f"  📰  News DB       : Saved Estate News announcement '{self.config_data.title}' to DB")
            except Exception as e:
                log.warning(f"  ⚠️  News DB       : Could not save announcement record to DB — {e}")

            # Post incident log
            try:
                from cogs.logging import post_incident, server_log
                log_embed = server_log(
                    "Estate News Published",
                    f"**By:** {interaction.user.mention}\n**Channel:** {target.mention}\n**Title:** {self.config_data.title}",
                    0x2ECC71,
                )
                await post_incident(interaction.guild, log_embed)
            except Exception:
                pass

            # Disable controls on main setup view
            self.disable_all_items()
            published_content = (
                "📢 **ANNOUNCEMENT CONTROL CENTER**\n"
                f"🎉 **ANNOUNCEMENT PUBLISHED** by {interaction.user.mention} in {target.mention}!\n\n"
                f"**Title:** {self.config_data.title}\n"
                f"**Target Channel:** {target.mention}\n"
                f"**Target Pings:** {ping_str or 'None'}"
            )
            try:
                if self.message:
                    await self.message.edit(content=published_content, embed=embed, view=self)
            except Exception:
                pass
            self.stop()
        except discord.Forbidden:
            log.error(f"  ❌  Command Failed  : /news by @{interaction.user.name} — Bot lacks permission to post in #{target.name}")
            await interaction.followup.send("❌ Missing permissions to post in target channel.", ephemeral=True)
        except Exception as e:
            log.error(f"  ❌  Command Failed  : /news by @{interaction.user.name} — {e}")
            await interaction.followup.send(f"❌ Failed to post news: {e}", ephemeral=True)


class NewsCog(commands.Cog):
 
    # Character configurations mapped to choices (avatar_url set to None so Discord uses the webhook's custom profile picture)
    CHARACTERS = {
        "GTA": {
            "username": "Lester Crest",
            "avatar_url": None,
            "colour": 0xC9A84C,  # Estate Gold
            "emoji": "🚗",
            "footer": "Lester Crest · Los Santos Networks",
            "webhook_getter": lambda: config.NewsWebhooks.GTA
        },
        "GTA Weekly": {
            "username": "Lester Crest",
            "avatar_url": None,
            "colour": 0xC9A84C,  # Estate Gold
            "emoji": "🚗",
            "footer": "Lester Crest · Los Santos Networks (Weekly)",
            "webhook_getter": lambda: config.NewsWebhooks.GTA_WEEKLY
        },
        "Valorant": {
            "username": "Brimstone",
            "avatar_url": None,
            "colour": 0xE74C3C,  # Fire Red
            "emoji": "🎯",
            "footer": "Brimstone · Kingdom Protocol",
            "webhook_getter": lambda: config.NewsWebhooks.VALORANT
        },
        "Minecraft": {
            "username": "Steve",
            "avatar_url": None,
            "colour": 0x2ECC71,  # Emerald Green
            "emoji": "⛏️",
            "footer": "Steve · Overworld Chronicles",
            "webhook_getter": lambda: config.NewsWebhooks.MINECRAFT
        }
    }

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._seeded: bool = False
        self._processing_messages: set[int] = set()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self._seeded:
            # Seed feeds and run raw news channel catchup in background
            self.bot.loop.create_task(self._seed_news_feeds())
            self.bot.loop.create_task(self._catchup_all_raw_channels())
            self._seeded = True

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
        Ensures mention_str is ALWAYS present at the top of the mirrored message.
        """
        if not mention_str:
            return text or "", False

        text = text or ""

        # 1. Strip any double/stray @ before existing role tags like @@<@&123> or @ <@&123>
        text = re.sub(r'@+[\s\u200b]*(<@&[0-9]+>)', r'\1', text)

        # Unit matching any role mention or known notification text pings
        unit = (
            r'(?:<@&[0-9]+>|@everyone\b|@here\b|@+[\s\u200b]*(?:[^\w\s<@&]+[\s\u200b]*)?(?:'
            r'Esports\s+News|Valorant\s+News|Valorant\s+Updates|Valorant\s+Patch\s+Notes|Valorant\s+Announcements|Valorant|Valo|'
            r'GTA\s+Online|GTAOnline|GTAV|GTA6|GTA\s+News|GTA\s+Updates|GTA\s+Weekly|GTA|'
            r'Minecraft\s+News|Minecraft\s+Updates|Minecraft|'
            r'Free\s+Stuff|Free\s+Loot|Free\s+Games|Deal\s+Alerts|New\s+Releases|Gaming\s+Headlines|'
            r'Patch\s+Notes|Game\s+Updates|PingGTAOnline|Announcements|News|Updates'
            r')\b)'
        )

        cluster = rf'{unit}(?:\s*(?:{unit}|\bNews\b|\bUpdates\b))*'

        replaced = False
        def cluster_repl(m):
            nonlocal replaced
            if not replaced:
                replaced = True
                return mention_str
            return ""

        cleaned = re.sub(cluster, cluster_repl, text, flags=re.IGNORECASE)

        # Strip any other role IDs that are NOT our target mention_str
        def strip_other_roles(m):
            if m.group(0) == mention_str:
                return m.group(0)
            return ""
        cleaned = re.sub(r'<@&[0-9]+>', strip_other_roles, cleaned)
        cleaned = re.sub(r'@everyone\b|@here\b', '', cleaned, flags=re.IGNORECASE)

        # Ensure mention_str appears EXACTLY once at the start
        if mention_str not in cleaned:
            cleaned = f"{mention_str}\n{cleaned}".strip()
        else:
            parts = [p.strip() for p in cleaned.split(mention_str) if p.strip()]
            cleaned = mention_str + ("\n" + "\n".join(parts) if parts else "")

        # Clean up excess spaces, extra @ symbols, and empty lines
        lines = []
        for line in cleaned.split('\n'):
            line_clean = re.sub(r' +', ' ', line).strip()
            if line_clean:
                lines.append(line_clean)
        cleaned = '\n'.join(lines)

        return cleaned, True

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
            return False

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
                    log.warning(f"  📰  News Feed       : Failed to fetch Minecraft news (status {resp.status})")
        except asyncio.TimeoutError:
            log.warning("  📰  News Feed       : Timeout fetching Minecraft news (Mojang API slow/unresponsive)")
        except aiohttp.ClientError as e:
            log.warning(f"  📰  News Feed       : Network error fetching Minecraft news — {e}")
        except Exception as e:
            log.error(f"  ❌  News Feed       : Failed to fetch Minecraft news — {e}", exc_info=True)

        return articles


    # ── Core Seeding & Polling Loops ──────────────────────────────

    async def _seed_news_feeds(self) -> None:
        """Seed news database table on startup to prevent flood-posting on bot restart."""
        log.info("  📰  News Feed       : Seeding Game News feeds database table...")
        async with aiohttp.ClientSession() as session:
            # Seeding is only needed for Minecraft as GTA and Valorant use Discord channel mirroring
            if await self._is_table_empty_for_game("Minecraft"):
                log.info("  📰  News Feed       : Seeding Minecraft news feed...")
                articles = await self._fetch_minecraft_news(session)
                if articles:
                    await self._mark_article_published("Minecraft", articles[0]["id"])
                    log.info(f"  📰  News Feed       : Minecraft news feed seeded with latest ID: {articles[0]['id']}")
        
        log.info("  📰  News Feed       : Game News feeds database seeding complete")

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
            mc_role = guild.get_role(config.Roles.MINECRAFT) if (guild and config.Roles.MINECRAFT) else None
            if not mc_role and guild:
                mc_role = discord.utils.get(guild.roles, name="⛏️ Minecraft") or discord.utils.get(guild.roles, name="Minecraft")
            mention_str = mc_role.mention if mc_role else (f"<@&{config.Roles.MINECRAFT}>" if config.Roles.MINECRAFT else "@Minecraft")

            send_kwargs = {
                "content": mention_str,
                "embed": embed,
                "username": char["username"],
                "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=False),
            }
            if char.get("avatar_url"):
                send_kwargs["avatar_url"] = char["avatar_url"]
            await webhook.send(**send_kwargs)
            log.info(f"  📰  News Feed       : Broadcasted '{post['title']}' as {char['username']} ({game})")
        except Exception as e:
            log.error(f"  ❌  News Feed       : Failed to send webhook update for {game} — {e}")

    @tasks.loop(minutes=30)
    async def news_poll_loop(self) -> None:
        """Core background task loop to check game news feeds every 30 minutes."""
        try:
            await self._poll_game_news()
        except Exception as e:
            log.error(f"  ❌  News Feed       : Error in automated news poll loop — {e}")

    # ── Slash Commands ────────────────────────────────────────────

    @discord.slash_command(
        name="news",
        description="Launch Announcement Control Center to compose and post official news. Staff only.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )
    @is_staff()
    async def news_cmd(
        self,
        ctx: discord.ApplicationContext,
        image: discord.Option(discord.Attachment, "Image or banner attachment (optional)", required=False, default=None),
    ) -> None:
        target_ch_id = getattr(config.Channels, "ESTATE_NEWS", 0) or getattr(config.Channels, "ANNOUNCEMENTS", 0)
        target_ch = (ctx.guild.get_channel(target_ch_id) if (ctx.guild and target_ch_id) else None) or (ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None)

        config_data = EstateNewsConfig(
            author=ctx.author if isinstance(ctx.author, discord.Member) else None,
            image_file=image,
            target_channel=target_ch,
        )
        setup_view = EstateNewsSetupView(config_data=config_data, author=ctx.author, ctx_channel=target_ch)
        embed = build_estate_news_preview_embed(config_data, ctx.guild)

        target_ch_str = config_data.target_channel.mention if config_data.target_channel else "#announcements"
        pings_str = get_estate_news_ping_str(ctx.guild, config_data) or "@Announcements"
        status_indicator = "⚠️ **INCOMPLETE** — Click '🚀 Publish Announcement' below to enter details"

        header_text = (
            "📢 **ANNOUNCEMENT CONTROL CENTER**\n"
            "*Review your server announcement before publishing*\n\n"
            f"**Status:** {status_indicator}\n"
            f"**Target Channel:** {target_ch_str}\n"
            f"**Target Pings:** {pings_str}"
        )

        response = await ctx.respond(content=header_text, embed=embed, view=setup_view, ephemeral=True)
        if isinstance(response, discord.Interaction):
            msg = await response.original_response()
            setup_view.message = msg

    # ── News Channel Mirroring & Catchup System ───────────────────

    async def _process_mirror_message(self, message: discord.Message, force: bool = False) -> bool:
        """Process and mirror a message from any configured raw news channel."""
        # 1. Game News Channels
        is_gta_weekly = message.channel.id == config.Channels.GTA_WEEKLY
        is_gta_normal = message.channel.id == config.Channels.GTA_NORMAL
        is_valo_raw = message.channel.id == config.Channels.VALO_RAW
        is_minecraft_raw = message.channel.id == config.Channels.MINECRAFT_RAW

        # 2. Gamer Feeds
        is_free_loot = message.channel.id == config.Channels.FREE_LOOT_RAW
        is_deal_alerts = message.channel.id == config.Channels.DEAL_ALERTS_RAW
        is_new_releases = message.channel.id == config.Channels.NEW_RELEASES_RAW
        is_gaming_headlines = message.channel.id == config.Channels.GAMING_HEADLINES_RAW

        is_gamer_feed = is_free_loot or is_deal_alerts or is_new_releases or is_gaming_headlines
        is_game_feed = is_gta_weekly or is_gta_normal or is_valo_raw or is_minecraft_raw

        if not (is_gamer_feed or is_game_feed):
            return False

        # Deduplication check: skip if message ID was already processed in memory or database (unless forced)
        msg_id_key = f"mirror_msg_{message.id}"
        if not force:
            if message.id in self._processing_messages or await self._is_article_published("mirroring", msg_id_key):
                log.info(f"Skipping already mirrored raw news message {message.id}.")
                return False

        self._processing_messages.add(message.id)
        await self._mark_article_published("mirroring", msg_id_key)

        # Sleep briefly to allow embeds and attachments to fully load, then refetch the message
        await asyncio.sleep(2)
        try:
            message = await message.channel.fetch_message(message.id)
        except Exception as e:
            log.warning(f"Failed to refetch message {message.id} for news mirroring: {e}")

        # Extract files as discord.File objects to forward them exactly
        files_to_send = []
        for att in message.attachments:
            try:
                file = await att.to_file()
                files_to_send.append(file)
            except Exception as e:
                log.error(f"Failed to convert attachment {att.name}: {e}")

        # Clone embeds if they exist (skipping auto-generated link/video previews so Discord renders native media players)
        embeds_to_send = []
        if message.embeds:
            for src_embed in message.embeds:
                # Skip auto-generated link/video previews (YouTube, Twitter/X, Twitch, standard articles/videos)
                if src_embed.type in ["video", "article", "link", "gifv"]:
                    continue
                if src_embed.provider and getattr(src_embed.provider, "name", "") in ["YouTube", "Twitter", "X", "Twitch", "TikTok", "Spotify"]:
                    continue
                if src_embed.url and src_embed.url in (message.content or ""):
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

        guild = message.guild or self.bot.get_guild(config.GUILD_ID)

        # Handle Gamer Feeds (Free Loot, Deal Alerts, New Releases, Gaming Headlines)
        if is_gamer_feed:
            if is_free_loot:
                target_channel_id = config.Channels.FREE_LOOT_PUBLIC
                feed_name = "Free Loot"
            elif is_deal_alerts:
                target_channel_id = config.Channels.DEAL_ALERTS_PUBLIC
                feed_name = "Deal Alerts"
            elif is_new_releases:
                target_channel_id = config.Channels.NEW_RELEASES_PUBLIC
                feed_name = "New Releases"
            else:
                target_channel_id = config.Channels.GAMING_HEADLINES_PUBLIC
                feed_name = "Gaming Headlines"

            if not target_channel_id:
                log.warning(f"Target public channel for {feed_name} is not configured.")
                return False

            target_channel = self.bot.get_channel(target_channel_id)
            if not target_channel:
                try:
                    target_channel = await self.bot.fetch_channel(target_channel_id)
                except Exception as e:
                    log.error(f"Failed to fetch public channel {target_channel_id} for {feed_name}: {e}")
                    return False

            log.info(f"  📰  News Feed       : Mirroring {feed_name} update from #{message.channel.name}...")
            try:
                role = guild.get_role(config.Roles.GAMER) if (guild and config.Roles.GAMER) else None
                if not role and guild:
                    role = discord.utils.get(guild.roles, name="🎮 Gamer") or discord.utils.get(guild.roles, name="Gamer")
                mention_str = role.mention if role else (f"<@&{config.Roles.GAMER}>" if config.Roles.GAMER else "@Gamer")

                raw_content = self._strip_custom_emojis(message.content or "")
                raw_content, _ = self._replace_external_role_mentions(raw_content, mention_str)
                chunks = self._split_message("", raw_content)

                has_substance = bool(embeds_to_send) or bool(files_to_send) or bool(raw_content.strip() and raw_content.strip() != mention_str.strip())
                if not has_substance:
                    log.info(f"  📰  News Feed       : Skipping empty {feed_name} message.")
                    return False

                for chunk in chunks[:-1]:
                    await target_channel.send(
                        content=chunk,
                        allowed_mentions=discord.AllowedMentions(roles=True, users=True, everyone=False)
                    )

                last_kwargs = {
                    "content": chunks[-1] if chunks else "",
                    "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=False)
                }
                if embeds_to_send:
                    last_kwargs["embeds"] = embeds_to_send
                if files_to_send:
                    last_kwargs["files"] = files_to_send

                await target_channel.send(**last_kwargs)
                log.info(f"  ✅  News Feed       : Broadcasted {feed_name} update to #{target_channel.name}")
                return True
            except Exception as e:
                log.error(f"  ❌  News Feed       : Failed to mirror {feed_name} message: {e}")
                return False

        # Handle Game-Themed Feeds (GTA Normal, GTA Weekly, Valorant, Minecraft)
        if is_gta_normal:
            target_role_id = config.Roles.GTA
            fallback_names = ["🚗 Grand Theft Auto", "Grand Theft Auto", "GTA"]
            webhook_url = config.NewsWebhooks.GTA
            fallback_ch_id = config.Channels.GTA_NEWS
            char_key = "GTA"
        elif is_gta_weekly:
            target_role_id = config.Roles.GTA
            fallback_names = ["🚗 Grand Theft Auto", "Grand Theft Auto", "GTA"]
            webhook_url = config.NewsWebhooks.GTA_WEEKLY
            fallback_ch_id = config.Channels.GTA_WEEKLY_UPDATE
            char_key = "GTA Weekly"
        elif is_minecraft_raw:
            target_role_id = config.Roles.MINECRAFT
            fallback_names = ["⛏️ Minecraft", "Minecraft"]
            webhook_url = config.NewsWebhooks.MINECRAFT
            fallback_ch_id = config.Channels.MINECRAFT_PUBLIC
            char_key = "Minecraft"
        else:  # is_valo_raw
            target_role_id = config.Roles.VALORANT
            fallback_names = ["🎯 Valorant", "Valorant"]
            webhook_url = config.NewsWebhooks.VALORANT
            fallback_ch_id = config.Channels.VALORANT_NEWS
            char_key = "Valorant"

        role = guild.get_role(target_role_id) if (guild and target_role_id) else None
        if not role and guild:
            for fname in fallback_names:
                role = discord.utils.get(guild.roles, name=fname)
                if role:
                    break

        if role:
            mention_str = role.mention
        elif target_role_id:
            mention_str = f"<@&{target_role_id}>"
        else:
            mention_str = f"@{fallback_names[0]}"

        raw_content = self._strip_custom_emojis(message.content or "")
        raw_content, _ = self._replace_external_role_mentions(raw_content, mention_str)
        chunks = self._split_message("", raw_content)

        char = self.CHARACTERS[char_key]
        log.info(f"  📰  News Feed       : Mirroring {char_key} update as {char['username']}...")

        try:
            if webhook_url:
                async with aiohttp.ClientSession() as session:
                    webhook = discord.Webhook.from_url(webhook_url, session=session)
                    for chunk in chunks[:-1]:
                        send_kwargs = {
                            "content": chunk,
                            "username": char["username"],
                            "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=False),
                        }
                        if char.get("avatar_url"):
                            send_kwargs["avatar_url"] = char["avatar_url"]
                        await webhook.send(**send_kwargs)

                    last_kwargs = {
                        "content": chunks[-1] if chunks else "",
                        "username": char["username"],
                        "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=False),
                    }
                    if char.get("avatar_url"):
                        last_kwargs["avatar_url"] = char["avatar_url"]
                    if embeds_to_send:
                        last_kwargs["embeds"] = embeds_to_send
                    if files_to_send:
                        last_kwargs["files"] = files_to_send

                    await webhook.send(**last_kwargs)
            elif fallback_ch_id:
                target_ch = self.bot.get_channel(fallback_ch_id) or await self.bot.fetch_channel(fallback_ch_id)
                if target_ch:
                    for chunk in chunks[:-1]:
                        await target_ch.send(
                            content=chunk,
                            allowed_mentions=discord.AllowedMentions(roles=True, users=True, everyone=False)
                        )
                    last_kwargs = {
                        "content": chunks[-1] if chunks else "",
                        "allowed_mentions": discord.AllowedMentions(roles=True, users=True, everyone=False)
                    }
                    if embeds_to_send:
                        last_kwargs["embeds"] = embeds_to_send
                    if files_to_send:
                        last_kwargs["files"] = files_to_send
                    await target_ch.send(**last_kwargs)
            log.info(f"  ✅  News Feed       : Broadcasted {char_key} update via {char['username']} character webhook.")
            return True
        except Exception as e:
            log.error(f"Failed to mirror {char_key} message: {e}")
            return False

    async def _catchup_all_raw_channels(self, force_last: bool = False, specific_channel_id: int | None = None) -> int:
        """Scan raw followed news channels for missed or un-mirrored messages and mirror them."""
        await self.bot.wait_until_ready()
        await asyncio.sleep(4)
        log.info("  📰  News Feed       : Running catchup check for raw news channels...")

        raw_channel_ids = [
            config.Channels.GTA_WEEKLY,
            config.Channels.GTA_NORMAL,
            config.Channels.VALO_RAW,
            config.Channels.MINECRAFT_RAW,
            config.Channels.FREE_LOOT_RAW,
            config.Channels.DEAL_ALERTS_RAW,
            config.Channels.NEW_RELEASES_RAW,
            config.Channels.GAMING_HEADLINES_RAW,
        ]

        if specific_channel_id:
            raw_channel_ids = [specific_channel_id]

        mirrored_count = 0
        for ch_id in raw_channel_ids:
            if not ch_id:
                continue
            try:
                ch = self.bot.get_channel(ch_id)
                if not ch:
                    try:
                        ch = await self.bot.fetch_channel(ch_id)
                    except Exception:
                        continue
                if not ch or not hasattr(ch, "history"):
                    continue

                messages = []
                async for msg in ch.history(limit=5):
                    messages.append(msg)
                messages.reverse()

                if not messages:
                    continue

                for idx, msg in enumerate(messages):
                    msg_id_key = f"mirror_msg_{msg.id}"
                    is_last = (idx == len(messages) - 1)

                    if force_last and is_last:
                        log.info(f"  📰  News Feed       : Force re-mirroring latest message {msg.id} in #{ch.name}...")
                        success = await self._process_mirror_message(msg, force=True)
                        if success:
                            mirrored_count += 1
                        continue

                    if msg.id in self._processing_messages or await self._is_article_published("mirroring", msg_id_key):
                        continue

                    log.info(f"  📰  News Feed       : Catching up missed message {msg.id} in #{ch.name}...")
                    success = await self._process_mirror_message(msg)
                    if success:
                        mirrored_count += 1
                    await asyncio.sleep(1.5)

            except Exception as e:
                log.warning(f"Error checking catchup for raw channel {ch_id}: {e}")

        log.info(f"  📰  News Feed       : Catchup check finished. Mirrored {mirrored_count} missed posts.")
        return mirrored_count

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        """Listen to all raw news channels and mirror them cleanly with a single role tag."""
        await self._process_mirror_message(message)

    @discord.slash_command(
        name="newssync",
        description="Sync and mirror recent missed news posts from raw channels. Staff only.",
        default_member_permissions=discord.Permissions(manage_guild=True),
    )
    @is_staff()
    async def newssync_cmd(
        self,
        ctx: discord.ApplicationContext,
        target: discord.Option(
            str,
            "Feed to sync",
            choices=["GTA Weekly", "GTA Normal", "Valorant", "Minecraft", "All"],
            required=False,
            default="All",
        ) = "All",
        force_latest: discord.Option(
            bool,
            "Force mirror the latest message even if previously tracked",
            required=False,
            default=False,
        ) = False,
    ) -> None:
        await ctx.defer(ephemeral=True)
        channel_map = {
            "GTA Weekly": config.Channels.GTA_WEEKLY,
            "GTA Normal": config.Channels.GTA_NORMAL,
            "Valorant": config.Channels.VALO_RAW,
            "Minecraft": config.Channels.MINECRAFT_RAW,
        }
        specific_id = channel_map.get(target)
        count = await self._catchup_all_raw_channels(force_last=force_latest, specific_channel_id=specific_id)
        await ctx.respond(f"✅ News sync completed for **{target}**. Mirrored **{count}** news updates.", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(NewsCog(bot))
