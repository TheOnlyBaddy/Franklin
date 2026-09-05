# ============================================================
#  THE ARCHITECT BOT — cogs/setups.py
#  Interactive Setup Lounge Management & Showcase System
# ============================================================

import logging
import asyncio
import aiohttp
import re
import json
import discord
from discord.ext import commands
from datetime import datetime
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode
import html as html_lib
from sqlalchemy import select, func, update, delete
from database.db import get_session
from database.models import (
    UserSetupProfile, SetupPost, SetupVote,
    SetupHelpRecord, SetupWishlistItem, SetupWishlistVote
)
from utils.checks import is_staff
import config

log = logging.getLogger("architect.setups")

# ── E-commerce Scraping & URL Sanitization Helpers ──────────────────────

def clean_html_tags(text: str) -> str:
    if not text:
        return ""
    # Remove script and style elements completely
    text = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', text, flags=re.DOTALL | re.IGNORECASE)
    # Strip HTML tags
    text = re.sub(r'<[^>]+>', ' ', text)
    # Unescape HTML entities
    text = html_lib.unescape(text)
    # Normalize whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def sanitize_product_url(url: str) -> str:
    """Clean up tracking query parameters and canonicalize Amazon links."""
    try:
        parsed = urlparse(url)
        netloc = parsed.netloc.lower()
        
        # Amazon canonicalization
        if "amazon." in netloc:
            # Match standard Amazon ASIN patterns
            asin_match = re.search(r"/(?:dp|gp/product|gp/aw/d|d)/([A-Z0-9]{10})", parsed.path, re.IGNORECASE)
            if asin_match:
                asin = asin_match.group(1).upper()
                # Reconstruct canonical Amazon URL
                clean_path = f"/dp/{asin}"
                return urlunparse((parsed.scheme, parsed.netloc, clean_path, "", "", ""))
        
        # General parameter cleaning
        # Keep important params like 'pid' for Flipkart or 'id' for general shops
        if parsed.query:
            query_params = parse_qsl(parsed.query)
            clean_params = []
            for k, v in query_params:
                k_lower = k.lower()
                # Drop common tracking params
                if k_lower.startswith("utm_") or k_lower in (
                    "ref", "ref_", "qid", "sr", "crid", "sprefix", "keywords", 
                    "fbclid", "gclid", "affid", "affextparam", "cmpid", "_rc"
                ):
                    continue
                clean_params.append((k, v))
            
            new_query = urlencode(clean_params)
            return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment))
    except Exception as e:
        log.warning(f"Error sanitizing URL {url}: {e}")
    return url

# ── E-commerce Scraper Tag & Slug Extraction Helpers ──────────────────────

def extract_tag_attribute(html: str, tag_name: str, identifier_attr: str, identifier_val: str, target_attr: str) -> str | None:
    """Find a tag like <img id="landingImage"> and extract its target attribute."""
    pattern = rf'<{tag_name}\b[^>]*?{identifier_attr}\s*=\s*["\']{re.escape(identifier_val)}["\'][^>]*?>'
    match = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
    if match:
        tag_content = match.group(0)
        attr_match = re.search(rf'{target_attr}\s*=\s*["\']([^"\']+)["\']', tag_content, re.IGNORECASE)
        if attr_match:
            return attr_match.group(1)
    return None

def clean_amazon_image_url(url: str) -> str:
    """Strip size/resize suffix from Amazon image URLs to get base high-res image."""
    match = re.match(r'^(https?://[^/]+/images/[IP]/[a-zA-Z0-9\-_%+]+).*?\.(jpg|jpeg|png|webp|gif)$', url, re.IGNORECASE)
    if match:
        return f"{match.group(1)}.{match.group(2)}"
    return url

def extract_title_from_slug(url: str) -> str | None:
    """Extract a user-readable title from the URL slug as a fallback."""
    try:
        parsed = urlparse(url)
        path = parsed.path.strip("/")
        parts = path.split("/")
        for part in parts:
            if part and len(part) > 3 and not re.match(r'^[a-zA-Z0-9]{10,25}$', part) and not part.isdigit():
                slug = part.replace("-", " ").replace("_", " ")
                return slug.title().strip()
    except Exception:
        pass
    return None

# ── Metadata Link Fetcher ──────────────────────────────────────
async def fetch_link_metadata(url: str) -> dict:
    """Extract product metadata (title, image, description, price) from various e-commerce sites."""
    sanitized_url = sanitize_product_url(url)
    
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1"
    }
    
    # Placeholders
    title = ""
    image = None
    description = ""
    price = None
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(sanitized_url, headers=headers, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                if resp.status == 200:
                    html_content = await resp.text(errors='ignore')
                    
                    # 1. Check for JSON-LD Product schema
                    ld_json_blocks = re.findall(
                        r'<script\s+type=["\']application/ld\+json["\']\s*>(.*?)</script>', 
                        html_content, 
                        re.DOTALL | re.IGNORECASE
                    )
                    for block in ld_json_blocks:
                        try:
                            json_str = block.strip()
                            if json_str.startswith("/*<![CDATA[*/"):
                                json_str = json_str.replace("/*<![CDATA[*/", "").replace("/*]]>*/", "")
                            data = json.loads(json_str)
                            
                            items = data if isinstance(data, list) else [data]
                            for item in items:
                                if not isinstance(item, dict):
                                    continue
                                
                                graph = item.get("@graph", [])
                                sub_items = [item] + (graph if isinstance(graph, list) else [graph])
                                
                                for sub_item in sub_items:
                                    if not isinstance(sub_item, dict):
                                        continue
                                    item_type = sub_item.get("@type", "")
                                    if isinstance(item_type, list) and any("Product" in str(t) for t in item_type) or (isinstance(item_type, str) and "Product" in item_type):
                                        if not title and sub_item.get("name"):
                                            title = clean_html_tags(sub_item["name"])
                                        
                                        if not description and sub_item.get("description"):
                                            description = clean_html_tags(sub_item["description"])
                                            
                                        if not image:
                                            img_val = sub_item.get("image")
                                            if isinstance(img_val, list) and img_val:
                                                image = img_val[0]
                                            elif isinstance(img_val, str):
                                                image = img_val
                                            elif isinstance(img_val, dict) and "url" in img_val:
                                                image = img_val["url"]
                                                
                                        if not price:
                                            offers = sub_item.get("offers")
                                            if isinstance(offers, dict):
                                                p = offers.get("price")
                                                curr = offers.get("priceCurrency")
                                                if p:
                                                    price = f"{curr} {p}" if curr else str(p)
                                            elif isinstance(offers, list) and offers:
                                                first_offer = offers[0]
                                                if isinstance(first_offer, dict):
                                                    p = first_offer.get("price")
                                                    curr = first_offer.get("priceCurrency")
                                                    if p:
                                                        price = f"{curr} {p}" if curr else str(p)
                        except Exception as json_err:
                            log.debug(f"JSON-LD parsing issue: {json_err}")
                    
                    # 2. Specific website parsers (Amazon / Flipkart)
                    domain = urlparse(sanitized_url).netloc.lower()
                    
                    if "amazon." in domain:
                        # Amazon custom scraping
                        # Title
                        title_m = re.search(r'<span\s+id=["\']productTitle["\'][^>]*>\s*([^<]+?)\s*</span>', html_content, re.IGNORECASE | re.DOTALL)
                        if title_m:
                            title = clean_html_tags(title_m.group(1))
                            
                        # Image: try landingImage attributes first
                        dyn_m = re.search(r'data-a-dynamic-image=["\'](?:[^"\']*?)(https?://[^\s"\']+?\.(?:jpg|jpeg|png))', html_content, re.IGNORECASE)
                        if dyn_m:
                            image = clean_amazon_image_url(dyn_m.group(1))
                        
                        if not image:
                            landing_src = extract_tag_attribute(html_content, "img", "id", "landingImage", "src")
                            if landing_src:
                                image = clean_amazon_image_url(landing_src)
                                
                        if not image:
                            for tag in ["imgBlkFront", "main-image"]:
                                src_val = extract_tag_attribute(html_content, "img", "id", tag, "src")
                                if src_val:
                                    image = clean_amazon_image_url(src_val)
                                    break
                                    
                        if not image:
                            all_amazon_imgs = re.findall(
                                r'https?://(?:[^/]+)/images/[IP]/([a-zA-Z0-9\-_%+]+).*?\.(?:jpg|jpeg|png|webp)', 
                                html_content, 
                                re.IGNORECASE
                            )
                            blacklist = {"logo", "button", "sprite", "pixel", "clear", "stars", "rating", "cart", "flag", "nav", "menu", "footer"}
                            for img_id in all_amazon_imgs:
                                if not any(b in img_id.lower() for b in blacklist):
                                    full_url_match = re.search(rf'(https?://[^/]+/images/[IP]/{re.escape(img_id)}.*?\.(?:jpg|jpeg|png|webp))', html_content, re.IGNORECASE)
                                    if full_url_match:
                                        image = clean_amazon_image_url(full_url_match.group(1))
                                        break
                            
                        # Price
                        price_m = re.search(r'<span\s+class=["\']a-offscreen["\'][^>]*>\s*([^<]+?)\s*</span>', html_content, re.IGNORECASE)
                        if price_m:
                            price = clean_html_tags(price_m.group(1))
                        
                        if not price:
                            price_whole = re.search(r'<span\s+class=["\']a-price-whole["\'][^>]*>\s*([^<]+?)\s*</span>', html_content, re.IGNORECASE)
                            price_symbol = re.search(r'<span\s+class=["\']a-price-symbol["\'][^>]*>\s*([^<]+?)\s*</span>', html_content, re.IGNORECASE)
                            if price_whole:
                                sym = price_symbol.group(1) if price_symbol else "$"
                                price = f"{sym}{price_whole.group(1).strip()}"
                                
                        if not price:
                            for pattern in [
                                r'formattedFullPrice\\?&quot;:\s*\\?&quot;([^&"]+)',
                                r'displayString\\?&quot;:\s*\\?&quot;([^&"]+)',
                                r'"formattedFullPrice"\s*:\s*"([^"]+)"',
                                r'"displayString"\s*:\s*"([^"]+)"'
                            ]:
                                match = re.search(pattern, html_content, re.IGNORECASE)
                                if match:
                                    raw_price = match.group(1).strip()
                                    if "$" in raw_price or "₹" in raw_price or "EUR" in raw_price or "£" in raw_price:
                                        price = raw_price
                                        break
                                        
                        if not price:
                            for pattern in [
                                r'formattedFullPriceNoCurrency\\?&quot;:\s*\\?&quot;([^&"]+)',
                                r'"formattedFullPriceNoCurrency"\s*:\s*"([^"]+)"'
                            ]:
                                match = re.search(pattern, html_content, re.IGNORECASE)
                                if match:
                                    val = match.group(1).strip()
                                    curr_match = re.search(r'currencyCode\\?&quot;:\s*\\?&quot;([A-Z]{3})', html_content, re.IGNORECASE)
                                    if not curr_match:
                                        curr_match = re.search(r'"currencyCode"\s*:\s*"([A-Z]{3})"', html_content, re.IGNORECASE)
                                    curr = curr_match.group(1) if curr_match else "USD"
                                    price = f"{curr} {val}"
                                    break
                            
                        # Description
                        bullets_m = re.search(r'<div\s+id=["\']feature-bullets["\'][^>]*>(.*?)</div>', html_content, re.IGNORECASE | re.DOTALL)
                        if bullets_m:
                            lis = re.findall(r'<li[^>]*>\s*(<span[^>]*>.*?</span>|.*?)\s*</li>', bullets_m.group(1), re.IGNORECASE | re.DOTALL)
                            if lis:
                                cleaned_lis = [clean_html_tags(li) for li in lis if clean_html_tags(li)]
                                description = "\n".join(f"• {li}" for li in cleaned_lis)
                        if not description:
                            desc_m = re.search(r'<div\s+id=["\']productDescription["\'][^>]*>(.*?)</div>', html_content, re.IGNORECASE | re.DOTALL)
                            if desc_m:
                                description = clean_html_tags(desc_m.group(1))
                                
                    elif "flipkart." in domain:
                        # Flipkart custom scraping
                        title_m = re.search(r'<span\s+class=["\']B_NuCI["\'][^>]*>\s*([^<]+?)\s*</span>', html_content, re.IGNORECASE | re.DOTALL)
                        if not title_m:
                            title_m = re.search(r'<h1\s+class=["\']yhB1nd["\'][^>]*>\s*([^<]+?)\s*</h1>', html_content, re.IGNORECASE | re.DOTALL)
                        if title_m:
                            title = clean_html_tags(title_m.group(1))
                            
                        price_m = re.search(r'<div\s+class=["\']_30jeq3\s+_16Jk6d["\'][^>]*>\s*([^<]+?)\s*</div>', html_content, re.IGNORECASE)
                        if not price_m:
                            price_m = re.search(r'<div\s+class=["\']Nx9512\s+_2936df["\'][^>]*>\s*([^<]+?)\s*</div>', html_content, re.IGNORECASE)
                        if price_m:
                            price = clean_html_tags(price_m.group(1))
                            
                        desc_m = re.search(r'<div\s+class=["\']_1mX13t["\'][^>]*>(.*?)</div>', html_content, re.IGNORECASE | re.DOTALL)
                        if desc_m:
                            description = clean_html_tags(desc_m.group(1))
                            
                    # 3. Fallbacks to OpenGraph and general Meta tags
                    if not title or "flipkart" in title.lower() or "amazon" in title.lower():
                        title_m = re.search(r'<meta\s+property=["\']og:title["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if not title_m:
                            title_m = re.search(r'<meta\s+name=["\']twitter:title["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if title_m:
                            candidate = clean_html_tags(title_m.group(1))
                            if len(candidate) > 5:
                                title = candidate
                        
                    if not title or "flipkart" in title.lower() or "amazon" in title.lower():
                        title_m = re.search(r'<title[^>]*>(.*?)</title>', html_content, re.IGNORECASE | re.DOTALL)
                        if title_m:
                            candidate = clean_html_tags(title_m.group(1))
                            if len(candidate) > 5 and not ("buy products online" in candidate.lower() or "page not found" in candidate.lower() or "robot" in candidate.lower()):
                                title = candidate

                    if not title or "flipkart" in title.lower() or "amazon" in title.lower():
                        slug_title = extract_title_from_slug(url)
                        if slug_title:
                            title = slug_title
                                
                    if not image:
                        image_m = re.search(r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if not image_m:
                            image_m = re.search(r'<meta\s+name=["\']twitter:image["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if not image_m:
                            image_m = re.search(r'<link\s+rel=["\']image_src["\']\s+href=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if image_m:
                            image = image_m.group(1).strip()
                            
                    if not description or "flipkart" in description.lower() or "amazon" in description.lower() or "robot check" in description.lower():
                        desc_m = re.search(r'<meta\s+property=["\']og:description["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if not desc_m:
                            desc_m = re.search(r'<meta\s+name=["\']twitter:description["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if not desc_m:
                            desc_m = re.search(r'<meta\s+name=["\']description["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if desc_m:
                            candidate = clean_html_tags(desc_m.group(1))
                            if len(candidate) > 10 and not ("online shopping" in candidate.lower() or "robot check" in candidate.lower()):
                                description = candidate
                            
                    if not price:
                        price_m = re.search(r'<meta\s+property=["\'](?:og|product):price:amount["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                        if price_m:
                            curr_m = re.search(r'<meta\s+property=["\'](?:og|product):price:currency["\']\s+content=["\']([^"\']+)["\']', html_content, re.IGNORECASE)
                            curr = curr_m.group(1) if curr_m else "$"
                            price = f"{curr}{price_m.group(1).strip()}"
                            
                    if not title:
                        title = domain if domain else (sanitized_url.split("/")[2] if len(sanitized_url.split("/")) > 2 else sanitized_url)
                        
                    if price:
                        price = re.sub(r'\s+', ' ', price).strip()
                        
                    if not title or title.lower() in ("amazon.in", "amazon.com", "amazon.co.uk", "amazon", "flipkart", "flipkart.com"):
                        slug_title = extract_title_from_slug(url)
                        if slug_title:
                            title = slug_title
                            
                    if title.lower() in ("amazon.in", "amazon.com", "amazon.co.uk", "amazon"):
                        asin_match = re.search(r"/(?:dp|gp/product|gp/aw/d|d)/([A-Z0-9]{10})", sanitized_url, re.IGNORECASE)
                        if asin_match:
                            title = f"Amazon Product ({asin_match.group(1).upper()})"
                    elif title.lower() in ("flipkart.com", "flipkart"):
                        parsed_url = urlparse(url)
                        params = dict(parse_qsl(parsed_url.query))
                        pid = params.get("pid")
                        if pid:
                            title = f"Flipkart Product ({pid})"
                        
                    title = title.strip()[:200]
                    if description:
                        description = description.strip()
                        if len(description) > 150:
                            description = description[:147] + "..."
                            
                    return {
                        "url": sanitized_url,
                        "title": title,
                        "image": image,
                        "description": description or None,
                        "price": price or None
                    }
    except Exception as e:
        log.warning(f"Failed to fetch metadata for {url}: {e}")
        
    domain = urlparse(sanitized_url).netloc.lower() or (sanitized_url.split("/")[2] if len(sanitized_url.split("/")) > 2 else sanitized_url)
    slug_title = extract_title_from_slug(url)
    title = slug_title or domain
    
    if title.lower() in ("amazon.in", "amazon.com", "amazon.co.uk", "amazon"):
        asin_match = re.search(r"/(?:dp|gp/product|gp/aw/d|d)/([A-Z0-9]{10})", sanitized_url, re.IGNORECASE)
        if asin_match:
            title = f"Amazon Product ({asin_match.group(1).upper()})"
    elif title.lower() in ("flipkart.com", "flipkart"):
        parsed_url = urlparse(url)
        params = dict(parse_qsl(parsed_url.query))
        pid = params.get("pid")
        if pid:
            title = f"Flipkart Product ({pid})"
            
    return {
        "url": sanitized_url,
        "title": title,
        "image": None,
        "description": None,
        "price": None
    }


# ── Interactive Selects & Views ─────────────────────────────────

# Helper to cast ratings in DB
async def cast_setup_rating(interaction: discord.Interaction, msg_id: int, vote_type: str, score: int):
    await interaction.response.defer(ephemeral=True)
    voter_id = interaction.user.id
    guild_id = interaction.guild_id

    async with await get_session() as session:
        # Check if this is the user's own setup
        post_res = await session.execute(
            select(SetupPost).where(SetupPost.message_id == msg_id)
        )
        post = post_res.scalar_one_or_none()
        if not post:
            await interaction.followup.send("❌ Setup post could not be found in database.", ephemeral=True)
            return
        
        if post.author_id == voter_id:
            await interaction.followup.send("❌ You cannot rate your own setup!", ephemeral=True)
            return

        # Check for existing vote
        vote_res = await session.execute(
            select(SetupVote).where(
                SetupVote.message_id == msg_id,
                SetupVote.voter_id == voter_id,
                SetupVote.vote_type == vote_type
            )
        )
        vote = vote_res.scalar_one_or_none()

        if vote:
            vote.score = score
        else:
            new_vote = SetupVote(
                guild_id=guild_id,
                message_id=msg_id,
                voter_id=voter_id,
                vote_type=vote_type,
                score=score
            )
            session.add(new_vote)

        await session.commit()

        # Recalculate aggregates for this specific vote_type
        votes_res = await session.execute(
            select(SetupVote).where(
                SetupVote.message_id == msg_id,
                SetupVote.vote_type == vote_type
            )
        )
        votes = votes_res.scalars().all()
        total_score = sum(v.score for v in votes)
        total_count = len(votes)

        if vote_type == "aesthetics":
            post.aesthetics_sum = total_score
            post.aesthetics_count = total_count
        elif vote_type == "cable":
            post.cable_sum = total_score
            post.cable_count = total_count
        elif vote_type == "potato":
            post.potato_sum = total_score
            post.potato_count = total_count

        await session.commit()

        # Format average
        aes_avg = (post.aesthetics_sum / post.aesthetics_count) if post.aesthetics_count > 0 else 0.0
        cable_avg = (post.cable_sum / post.cable_count) if post.cable_count > 0 else 0.0
        potato_avg = (post.potato_sum / post.potato_count) if post.potato_count > 0 else 0.0

        # Update embed
        try:
            original_msg = await interaction.channel.fetch_message(msg_id)
            if original_msg and original_msg.embeds:
                embed = original_msg.embeds[0]
                if vote_type == "potato":
                    embed.set_footer(
                        text=f"🥔 Potato Rating: {potato_avg:.1f}/5 ({post.potato_count} votes)"
                    )
                else:
                    embed.set_footer(
                        text=f"✨ Aesthetics: {aes_avg:.1f}/5 ({post.aesthetics_count} votes) | 🔌 Cables: {cable_avg:.1f}/5 ({post.cable_count} votes)"
                    )
                await original_msg.edit(embed=embed)
        except Exception as e:
            log.error(f"Failed to update original setup embed: {e}")

    # Render category string for user response
    cat_str = "Aesthetics" if vote_type == "aesthetics" else ("Cable Management" if vote_type == "cable" else "Potato")
    await interaction.followup.send(
        f"✅ Saved your rating of **{score}/5** for **{cat_str}**!",
        ephemeral=True
    )


class SetupCardView(discord.ui.View):
    """Action elements for normal setups with direct rating button rows for aesthetics and cables."""
    def __init__(self):
        super().__init__(timeout=None)

    # Row 0: Aesthetics Label
    @discord.ui.button(label="Aesthetics ✨", style=discord.ButtonStyle.secondary, disabled=True, row=0, custom_id="label_aes")
    async def label_aes(self, button: discord.ui.Button, interaction: discord.Interaction):
        pass

    # Row 1: Aesthetics Ratings (all ButtonStyle.secondary)
    @discord.ui.button(label="1 💀", style=discord.ButtonStyle.secondary, row=1, custom_id="rate_aes_1")
    async def rate_aes_1(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "aesthetics", 1)

    @discord.ui.button(label="2 🥱", style=discord.ButtonStyle.secondary, row=1, custom_id="rate_aes_2")
    async def rate_aes_2(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "aesthetics", 2)

    @discord.ui.button(label="3 🤝", style=discord.ButtonStyle.secondary, row=1, custom_id="rate_aes_3")
    async def rate_aes_3(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "aesthetics", 3)

    @discord.ui.button(label="4 🔥", style=discord.ButtonStyle.secondary, row=1, custom_id="rate_aes_4")
    async def rate_aes_4(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "aesthetics", 4)

    @discord.ui.button(label="5 👑", style=discord.ButtonStyle.secondary, row=1, custom_id="rate_aes_5")
    async def rate_aes_5(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "aesthetics", 5)

    # Row 2: Cables Label
    @discord.ui.button(label="Cables 🔌", style=discord.ButtonStyle.secondary, disabled=True, row=2, custom_id="label_cable")
    async def label_cable(self, button: discord.ui.Button, interaction: discord.Interaction):
        pass

    # Row 3: Cable Ratings (all ButtonStyle.secondary)
    @discord.ui.button(label="1 💀", style=discord.ButtonStyle.secondary, row=3, custom_id="rate_cable_1")
    async def rate_cable_1(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "cable", 1)

    @discord.ui.button(label="2 🥱", style=discord.ButtonStyle.secondary, row=3, custom_id="rate_cable_2")
    async def rate_cable_2(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "cable", 2)

    @discord.ui.button(label="3 🤝", style=discord.ButtonStyle.secondary, row=3, custom_id="rate_cable_3")
    async def rate_cable_3(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "cable", 3)

    @discord.ui.button(label="4 🔥", style=discord.ButtonStyle.secondary, row=3, custom_id="rate_cable_4")
    async def rate_cable_4(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "cable", 4)

    @discord.ui.button(label="5 👑", style=discord.ButtonStyle.secondary, row=3, custom_id="rate_cable_5")
    async def rate_cable_5(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "cable", 5)

    # View Specs Button (Row 4)
    @discord.ui.button(
        label="View Specs 🖥️",
        style=discord.ButtonStyle.secondary,
        row=4,
        custom_id="view_specs_btn"
    )
    async def view_specs(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        msg_id = interaction.message.id
        
        async with await get_session() as session:
            post_res = await session.execute(
                select(SetupPost).where(SetupPost.message_id == msg_id)
            )
            post = post_res.scalar_one_or_none()
            if not post:
                await interaction.followup.send("❌ Setup post could not be found.", ephemeral=True)
                return

            profile_res = await session.execute(
                select(UserSetupProfile).where(
                    UserSetupProfile.guild_id == interaction.guild_id,
                    UserSetupProfile.user_id == post.author_id
                )
            )
            profile = profile_res.scalar_one_or_none()

            if not profile:
                await interaction.followup.send(
                    "❌ This user has not registered their setup specifications yet.\n"
                    "Use `/setups edit` to build your own specs profile!",
                    ephemeral=True
                )
                return

            # Build specs embed
            guild = interaction.guild
            member = guild.get_member(post.author_id)
            name = member.display_name if member else f"User {post.author_id}"
            avatar = member.display_avatar.url if member else None

            embed = discord.Embed(
                title=f"🖥️  Setup Specifications — {name}",
                colour=config.Colours.GOLD,
                timestamp=profile.last_updated
            )
            if avatar:
                embed.set_thumbnail(url=avatar)
                
            embed.add_field(name="🖥️  Monitors", value=profile.monitors or "*Not set*", inline=False)
            embed.add_field(name="⚙️  PC Components", value=profile.pc_specs or "*Not set*", inline=False)
            embed.add_field(name="⌨️  Peripherals", value=profile.peripherals or "*Not set*", inline=False)
            embed.add_field(name="🪑  Desk & Furniture", value=profile.furniture or "*Not set*", inline=False)
            embed.set_footer(text="Last Updated")

            await interaction.followup.send(embed=embed, ephemeral=True)


class PotatoCardView(discord.ui.View):
    """Action elements for potato setups with styled rating buttons (1-5)."""
    def __init__(self):
        super().__init__(timeout=None)

    # Row 0 Buttons (1-5)
    @discord.ui.button(label="1 💀", style=discord.ButtonStyle.secondary, row=0, custom_id="potato_rate_1")
    async def rate_1(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "potato", 1)

    @discord.ui.button(label="2 🥱", style=discord.ButtonStyle.secondary, row=0, custom_id="potato_rate_2")
    async def rate_2(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "potato", 2)

    @discord.ui.button(label="3 🤝", style=discord.ButtonStyle.secondary, row=0, custom_id="potato_rate_3")
    async def rate_3(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "potato", 3)

    @discord.ui.button(label="4 🔥", style=discord.ButtonStyle.secondary, row=0, custom_id="potato_rate_4")
    async def rate_4(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "potato", 4)

    @discord.ui.button(label="5 👑", style=discord.ButtonStyle.secondary, row=0, custom_id="potato_rate_5")
    async def rate_5(self, button: discord.ui.Button, interaction: discord.Interaction):
        await cast_setup_rating(interaction, interaction.message.id, "potato", 5)


# ── Modals ─────────────────────────────────────────────────────

class SetupEditModal(discord.ui.Modal):
    def __init__(self, current_profile: UserSetupProfile | None = None):
        super().__init__(title="Update Setup Specifications")
        
        self.add_item(
            discord.ui.InputText(
                label="Monitors",
                placeholder="e.g. Asus ROG 27\" 1440p, Dell 24\" vertical",
                value=current_profile.monitors if current_profile else "",
                style=discord.InputTextStyle.long,
                required=False,
                max_length=500
            )
        )
        self.add_item(
            discord.ui.InputText(
                label="PC Components",
                placeholder="e.g. RTX 4080 Super, Intel i7-14700K, 64GB RAM",
                value=current_profile.pc_specs if current_profile else "",
                style=discord.InputTextStyle.long,
                required=False,
                max_length=500
            )
        )
        self.add_item(
            discord.ui.InputText(
                label="Peripherals",
                placeholder="e.g. Keychron Q1 Pro, Logitech G502, DT 770 Pro",
                value=current_profile.peripherals if current_profile else "",
                style=discord.InputTextStyle.long,
                required=False,
                max_length=500
            )
        )
        self.add_item(
            discord.ui.InputText(
                label="Desk & Furniture",
                placeholder="e.g. Secretlab Titan Evo, IKEA Karlby tabletop",
                value=current_profile.furniture if current_profile else "",
                style=discord.InputTextStyle.long,
                required=False,
                max_length=500
            )
        )

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild_id = interaction.guild_id
        user_id = interaction.user.id
        
        monitors = self.children[0].value
        pc_specs = self.children[1].value
        peripherals = self.children[2].value
        furniture = self.children[3].value

        async with await get_session() as session:
            profile_res = await session.execute(
                select(UserSetupProfile).where(
                    UserSetupProfile.guild_id == guild_id,
                    UserSetupProfile.user_id == user_id
                )
            )
            profile = profile_res.scalar_one_or_none()

            if profile:
                profile.monitors = monitors
                profile.pc_specs = pc_specs
                profile.peripherals = peripherals
                profile.furniture = furniture
                profile.last_updated = func.now()
            else:
                profile = UserSetupProfile(
                    guild_id=guild_id,
                    user_id=user_id,
                    monitors=monitors,
                    pc_specs=pc_specs,
                    peripherals=peripherals,
                    furniture=furniture
                )
                session.add(profile)
                
            await session.commit()
            
        await interaction.followup.send("✅ Successfully updated your setup spec sheet!", ephemeral=True)


# ── Help Advisor Views ─────────────────────────────────────────

class HelpResolveSelect(discord.ui.Select):
    """User select menu to nominate the helpful helper in advice threads."""
    def __init__(self, author_id: int):
        self.author_id = author_id
        super().__init__(
            placeholder="Choose the member who gave the best advice...",
            min_values=1,
            max_values=1,
            select_type=discord.ComponentType.user_select
        )

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if not self.values:
            await interaction.followup.send("❌ No member was selected.", ephemeral=True)
            return

        helper = self.values[0]
        thread = interaction.channel
        guild_id = interaction.guild_id
        owner_id = thread.owner_id if (hasattr(thread, "owner_id") and thread.owner_id) else self.author_id

        if helper.id == owner_id:
            await interaction.followup.send("❌ You cannot mark yourself as the helper!", ephemeral=True)
            return

        async with await get_session() as session:
            # Check if already resolved
            exist_res = await session.execute(
                select(SetupHelpRecord).where(SetupHelpRecord.thread_id == thread.id)
            )
            if exist_res.scalar_one_or_none():
                await interaction.followup.send("❌ This advice thread is already resolved.", ephemeral=True)
                return

            # Save help record
            rec = SetupHelpRecord(
                guild_id=guild_id,
                thread_id=thread.id,
                author_id=owner_id,
                helper_id=helper.id
            )
            session.add(rec)
            await session.commit()

        # Disable all items in view
        view = discord.ui.View.from_message(interaction.message)
        for child in view.children:
            child.disabled = True
        await interaction.message.edit(view=view)

        # Notify & lock thread
        await thread.send(
            embed=discord.Embed(
                title="✅ Thread Marked as Resolved",
                description=(
                    f"Big thanks to {helper.mention} for the helpful advice! 💡\n\n"
                    "This thread has been completed and is now locked."
                ),
                colour=config.Colours.SUCCESS
            )
        )
        try:
            await thread.edit(locked=True, archived=True)
        except Exception:
            pass


class HelpResolveView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=None)
        self.author_id = author_id

    @discord.ui.button(
        label="Mark as Resolved ✅",
        style=discord.ButtonStyle.success,
        custom_id="resolve_advice_thread_btn"
    )
    async def resolve(self, button: discord.ui.Button, interaction: discord.Interaction):
        thread = interaction.channel
        owner_id = thread.owner_id if (hasattr(thread, "owner_id") and thread.owner_id) else self.author_id

        if interaction.user.id != owner_id and not interaction.user.guild_permissions.manage_threads:
            await interaction.response.send_message(
                "❌ Only the thread creator can mark this as resolved.",
                ephemeral=True
            )
            return

        # Respond with user select drop-down
        view = discord.ui.View(timeout=120)
        view.add_item(HelpResolveSelect(owner_id))
        await interaction.response.send_message(
            content="Who helped you solve this issue?",
            view=view,
            ephemeral=True
        )


# ── Wishlist Views ─────────────────────────────────────────────

class WishlistCardView(discord.ui.View):
    """Actions for shopping item product cards."""
    def __init__(self, item_id: int, product_url: str):
        super().__init__(timeout=None)
        self.item_id = item_id
        
        # Link button to product
        self.add_item(
            discord.ui.Button(
                label="View Product 🛒",
                style=discord.ButtonStyle.link,
                url=product_url
            )
        )

    @discord.ui.button(
        label="Add to Wishlist ⭐",
        style=discord.ButtonStyle.primary,
        custom_id="wishlist_vote_btn"
    )
    async def wishlist_vote(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild_id = interaction.guild_id
        voter_id = interaction.user.id

        async with await get_session() as session:
            # Query the item
            item_res = await session.execute(
                select(SetupWishlistItem).where(SetupWishlistItem.id == self.item_id)
            )
            item = item_res.scalar_one_or_none()
            if not item:
                await interaction.followup.send("❌ Item could not be found in wishlist database.", ephemeral=True)
                return

            if item.added_by == voter_id:
                await interaction.followup.send("❌ You cannot wishlist your own recommended item!", ephemeral=True)
                return

            # Check double-voting
            vote_res = await session.execute(
                select(SetupWishlistVote).where(
                    SetupWishlistVote.item_id == self.item_id,
                    SetupWishlistVote.voter_id == voter_id
                )
            )
            vote = vote_res.scalar_one_or_none()

            if vote:
                # Toggle vote off
                await session.delete(vote)
                item.votes -= 1
                await session.commit()
                msg = "Removed from your server wishlist."
            else:
                # Add vote
                new_vote = SetupWishlistVote(
                    guild_id=guild_id,
                    item_id=self.item_id,
                    voter_id=voter_id
                )
                session.add(new_vote)
                item.votes += 1
                await session.commit()
                msg = "Added to your server wishlist!"

            # Update votes display in original card
            votes_count = item.votes
            try:
                original_msg = interaction.message
                if original_msg and original_msg.embeds:
                    embed = original_msg.embeds[0]
                    # Update embed footer or field
                    embed.set_footer(text=f"Total Community Wishlists: {votes_count} ⭐")
                    await original_msg.edit(embed=embed)
            except Exception as e:
                log.error(f"Failed to update wishlist card: {e}")

        await interaction.followup.send(msg, ephemeral=True)


# ── The Cog ────────────────────────────────────────────────────

class SetupsCog(commands.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        # Re-register views for persistence
        self.bot.add_view(SetupCardView())
        self.bot.add_view(PotatoCardView())
        self.bot.add_view(HelpResolveView(0))
        log.info("Registered persistent Setup and Advice views.")

    # ── Showcase Interceptor ───────────────────────────────────────
    
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return

        is_setup_showcase = message.channel.id in [
            config.Channels.GAMING_SETUPS,
            config.Channels.OFFICE_SETUPS,
            config.Channels.CREATIVE_SETUPS,
            config.Channels.BATTLESTATION_SETUPS
        ]
        is_potato_setups = message.channel.id == config.Channels.POTATO_SETUPS

        if not (is_setup_showcase or is_potato_setups):
            # ── Link Scraper in `#setup-shopping-list` ──
            if message.channel.id == config.Channels.SETUP_SHOPPING:
                urls = re.findall(r'(https?://[^\s]+)', message.content)
                if urls:
                    url = urls[0]
                    # Run metadata scraping (deletion is handled inside _process_shopping_link)
                    asyncio.create_task(self._process_shopping_link(message, url))
                return

            # ── Auto-Threads in `#setup-advice` ──
            if message.channel.id == config.Channels.SETUP_ADVICE:
                # Skip if message is in an existing thread or is bot
                if isinstance(message.channel, discord.Thread):
                    return
                try:
                    title = f"Help: {message.author.display_name}'s Query"
                    thread = await message.create_thread(name=title)
                    embed = discord.Embed(
                        title="💡  Setup Advice Lounge Thread",
                        description=(
                            f"Welcome to your help lounge thread, {message.author.mention}!\n\n"
                            "Estemed members can discuss, critique, and answer your questions below.\n"
                            "Once your questions are answered, click the **Mark as Resolved** button below to award points."
                        ),
                        colour=config.Colours.GOLD
                    )
                    await thread.send(embed=embed, view=HelpResolveView(message.author.id))
                except Exception as e:
                    log.error(f"Failed to create advice thread: {e}")
                return
            return

        # Ensure showcase post contains an image or video
        has_media = False
        if message.attachments:
            for att in message.attachments:
                is_img_content = att.content_type and (att.content_type.startswith("image/") or att.content_type.startswith("video/"))
                is_img_ext = any(att.filename.lower().endswith(ext) for ext in [
                    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".bmp",
                    ".mp4", ".mov", ".mkv", ".webm", ".avi", ".flv"
                ])
                if is_img_content or is_img_ext:
                    has_media = True
                    break

        if not has_media:
            try:
                await message.delete()
                
                # Send temporary warning message in the channel that self-deletes after 7 seconds
                await message.channel.send(
                    f"⚠️ {message.author.mention}, you may only post setup image or video uploads here. Chatting belongs in `#setup-chat`.",
                    delete_after=7
                )
            except Exception as e:
                log.error(f"Failed to clean up plain text setups message: {e}")
            return

        # Process setup post
        attachment = message.attachments[0]
        caption = message.content or ""
        author = message.author
        channel = message.channel

        # Download attachment first before deleting message
        try:
            file = await attachment.to_file()
        except Exception as e:
            log.error(f"Failed to download attachment from setup post: {e}")
            return

        # Delete raw message
        try:
            await message.delete()
        except discord.Forbidden:
            pass

        # Build card embed
        embed = discord.Embed(
            title=f"🖥️  Setup Showcase — {author.display_name}",
            description=caption,
            colour=config.Colours.GOLD,
            timestamp=datetime.utcnow()
        )
        embed.set_author(name=author.display_name, icon_url=author.display_avatar.url)
        embed.set_image(url=f"attachment://{attachment.filename}")

        if is_potato_setups:
            embed.set_footer(text="🥔 Potato Rating: 0.0/5 (0 votes)")
        else:
            embed.set_footer(text="✨ Aesthetics: 0.0/5 (0 votes) | 🔌 Cables: 0.0/5 (0 votes)")

        # Send card post
        try:
            if is_potato_setups:
                view = PotatoCardView()
                card = await channel.send(embed=embed, file=file, view=view)
            else:
                view = SetupCardView()
                card = await channel.send(embed=embed, file=file, view=view)

            # Store in DB
            async with await get_session() as session:
                new_post = SetupPost(
                    guild_id=message.guild.id,
                    message_id=card.id,
                    author_id=author.id,
                    channel_id=channel.id
                )
                session.add(new_post)
                await session.commit()
                log.info(f"Showcase setup post registered for {author.display_name} in #{channel.name}.")
        except Exception as e:
            log.error(f"Failed to post setup showcase card: {e}", exc_info=True)

    # ── Shopping link processing ────────────────────────────────────

    async def _process_shopping_link(self, message: discord.Message, url: str):
        try:
            metadata = await fetch_link_metadata(url)
            clean_url = metadata["url"]
            
            # Wait up to 3 seconds for Discord to populate embeds (which bypasses cloud IP blocks)
            discord_title = ""
            discord_image = None
            discord_description = ""
            
            for _ in range(6):
                try:
                    message = await message.channel.fetch_message(message.id)
                    if message.embeds:
                        discord_embed = message.embeds[0]
                        if discord_embed.title:
                            discord_title = discord_embed.title.strip()
                        if discord_embed.description:
                            discord_description = discord_embed.description.strip()
                        if discord_embed.image and discord_embed.image.url:
                            discord_image = discord_embed.image.url
                        elif discord_embed.thumbnail and discord_embed.thumbnail.url:
                            discord_image = discord_embed.thumbnail.url
                        break
                except Exception:
                    pass
                await asyncio.sleep(0.5)
                
            # Merge Discord embed metadata with scraped metadata
            final_title = metadata["title"]
            if final_title.lower() in ("amazon.in", "amazon.com", "amazon.co.uk", "amazon", "flipkart.com", "flipkart") or final_title.startswith("Amazon Product"):
                if discord_title and not (discord_title.lower() in ("amazon.in", "amazon.com", "amazon.co.uk", "amazon", "flipkart.com", "flipkart")):
                    final_title = discord_title
                    
            final_image = metadata["image"] or discord_image
            if final_image and ("amazon." in final_image or "media-amazon.com" in final_image):
                final_image = clean_amazon_image_url(final_image)
                
            final_description = metadata["description"] or discord_description
            if final_description:
                fd_lower = final_description.lower()
                if "robot check" in fd_lower or "captcha" in fd_lower or "online shopping" in fd_lower or "buy products online" in fd_lower:
                    final_description = ""
                    
            if final_description:
                final_description = clean_html_tags(final_description)
                if len(final_description) > 150:
                    final_description = final_description[:147] + "..."
                    
            # Build description text
            desc_text = ""
            if final_description:
                desc_text += f"{final_description}\n\n"
            desc_text += f"👤 **Recommended by:** {message.author.mention}"
            
            embed = discord.Embed(
                title=final_title,
                url=clean_url,
                description=desc_text,
                colour=config.Colours.GOLD,
                timestamp=datetime.utcnow()
            )
            if metadata["price"]:
                embed.add_field(name="💰 Price", value=metadata["price"], inline=True)
                
            if final_image:
                embed.set_image(url=final_image)
                
            # Check if the product already exists in database
            async with await get_session() as session:
                exist_res = await session.execute(
                    select(SetupWishlistItem).where(SetupWishlistItem.product_url == clean_url)
                )
                exist_item = exist_res.scalar_one_or_none()
                
                if exist_item:
                    # Use existing details or votes
                    embed.set_footer(text=f"Total Community Wishlists: {exist_item.votes} ⭐")
                    card_msg = await message.channel.send(embed=embed)
                    await card_msg.edit(view=WishlistCardView(exist_item.id, clean_url))
                    return

                # If it's a new item
                embed.set_footer(text="Total Community Wishlists: 0 ⭐")
                
                new_item = SetupWishlistItem(
                    guild_id=message.guild.id,
                    product_name=final_title,
                    product_url=clean_url,
                    product_image=final_image,
                    product_description=final_description or None,
                    price=metadata["price"],
                    added_by=message.author.id,
                    votes=0
                )
                session.add(new_item)
                await session.commit()
                item_id = new_item.id

            card_msg = await message.channel.send(embed=embed)
            await card_msg.edit(view=WishlistCardView(item_id, clean_url))
        except Exception as e:
            log.error(f"Error processing shopping link: {e}", exc_info=True)
        finally:
            try:
                await message.delete()
            except Exception:
                pass


    # ── Slash Commands ────────────────────────────────────────────

    setups_cmd = discord.SlashCommandGroup("setups", "Specifications and profiles for setup lounge.")

    @setups_cmd.command(
        name="edit",
        description="Update your PC hardware and desk setup specifications."
    )
    async def setup_edit(self, ctx: discord.ApplicationContext):
        # Fetch current specs from DB if exist
        async with await get_session() as session:
            profile_res = await session.execute(
                select(UserSetupProfile).where(
                    UserSetupProfile.guild_id == ctx.guild_id,
                    UserSetupProfile.user_id == ctx.author.id
                )
            )
            profile = profile_res.scalar_one_or_none()

        modal = SetupEditModal(profile)
        await ctx.send_modal(modal)

    @setups_cmd.command(
        name="view",
        description="Inspect another member's desk setup specifications."
    )
    async def setup_view(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "The member to view", required=True)
    ):
        await ctx.defer(ephemeral=True)
        async with await get_session() as session:
            profile_res = await session.execute(
                select(UserSetupProfile).where(
                    UserSetupProfile.guild_id == ctx.guild_id,
                    UserSetupProfile.user_id == member.id
                )
            )
            profile = profile_res.scalar_one_or_none()

            if not profile:
                await ctx.respond(
                    f"❌ {member.display_name} has not saved their setup specifications yet.",
                    ephemeral=True
                )
                return

            embed = discord.Embed(
                title=f"🖥️  Setup Specifications — {member.display_name}",
                colour=config.Colours.GOLD,
                timestamp=profile.last_updated
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(name="🖥️  Monitors", value=profile.monitors or "*Not set*", inline=False)
            embed.add_field(name="⚙️  PC Components", value=profile.pc_specs or "*Not set*", inline=False)
            embed.add_field(name="⌨️  Peripherals", value=profile.peripherals or "*Not set*", inline=False)
            embed.add_field(name="🪑  Desk & Furniture", value=profile.furniture or "*Not set*", inline=False)
            embed.set_footer(text="Last Updated")

            await ctx.respond(embed=embed, ephemeral=True)

    @setups_cmd.command(
        name="leaderboard",
        description="Show the top-rated setups in the community."
    )
    async def setup_leaderboard(self, ctx: discord.ApplicationContext):
        await ctx.defer()
        
        async with await get_session() as session:
            # Query all posts that are not in potato setups
            posts_res = await session.execute(
                select(SetupPost).where(
                    SetupPost.guild_id == ctx.guild_id,
                    SetupPost.channel_id != config.Channels.POTATO_SETUPS
                )
            )
            posts = posts_res.scalars().all()
            
            # Sort by overall average of Aesthetics and Cables
            scored_posts = []
            for p in posts:
                # Calculate separate averages
                aes_avg = (p.aesthetics_sum / p.aesthetics_count) if p.aesthetics_count > 0 else 0.0
                cable_avg = (p.cable_sum / p.cable_count) if p.cable_count > 0 else 0.0
                
                # Overall average is mean of aesthetics and cables
                if p.aesthetics_count > 0 and p.cable_count > 0:
                    avg = (aes_avg + cable_avg) / 2.0
                elif p.aesthetics_count > 0:
                    avg = aes_avg
                elif p.cable_count > 0:
                    avg = cable_avg
                else:
                    continue  # exclude setups with no votes at all
                    
                scored_posts.append((p, avg, aes_avg, cable_avg))

            scored_posts.sort(key=lambda x: x[1], reverse=True)
            top_posts = scored_posts[:10]

            if not top_posts:
                await ctx.respond("📰  No rated setup posts found in the database.")
                return

            embed = discord.Embed(
                title="🏆  Setup Showcase Leaderboard",
                description="The highest-rated community setups on the estate.",
                colour=config.Colours.GOLD
            )
            
            for index, (post, avg, aes_avg, cable_avg) in enumerate(top_posts, start=1):
                member = ctx.guild.get_member(post.author_id)
                name = member.display_name if member else f"User {post.author_id}"
                
                # Fetch a jump link to original message if possible
                channel = ctx.guild.get_channel(post.channel_id)
                link_str = ""
                if channel:
                    link_str = f" [[Jump to Post]](https://discord.com/channels/{ctx.guild_id}/{post.channel_id}/{post.message_id})"
                
                embed.add_field(
                    name=f"{index}. {name}",
                    value=(
                        f"**Overall Rating:** {avg:.2f}/5 ⭐\n"
                        f"└ Aesthetics: {aes_avg:.1f}/5 | Cables: {cable_avg:.1f}/5\n"
                        f"└ Total Votes Cast: {post.aesthetics_count + post.cable_count}{link_str}"
                    ),
                    inline=False
                )

            embed.set_footer(text="The Setup Lounge · The Richmen's")
            await ctx.respond(embed=embed)


    @discord.slash_command(
        name="wishlist",
        description="Display the community setup shopping wishlist."
    )
    async def wishlist_cmd(self, ctx: discord.ApplicationContext):
        await ctx.defer()
        
        async with await get_session() as session:
            items_res = await session.execute(
                select(SetupWishlistItem)
                .where(SetupWishlistItem.guild_id == ctx.guild_id)
                .order_by(SetupWishlistItem.votes.desc())
                .limit(10)
            )
            items = items_res.scalars().all()

            if not items:
                await ctx.respond("🛒 The community wishlist is currently empty. Post links in `#setup-shopping-list` to populate it!")
                return

            embed = discord.Embed(
                title="🛒  Community Setup Wishlist",
                description="Top recommended upgrades and equipment requested by the estate.",
                colour=config.Colours.GOLD
            )

            for index, item in enumerate(items, start=1):
                added_member = ctx.guild.get_member(item.added_by)
                added_by_name = added_member.display_name if added_member else f"User {item.added_by}"
                price_str = f" | Price: {item.price}" if item.price else ""
                
                embed.add_field(
                    name=f"{index}. {item.product_name[:100]}",
                    value=(
                        f"⭐ **Wishlisted:** {item.votes} times\n"
                        f"└ Recommended by: {added_by_name}{price_str}\n"
                        f"└ **[Product Link]({item.product_url})**"
                    ),
                    inline=False
                )

            embed.set_footer(text="The Setup Lounge Wishlist · The Richmen's")
            await ctx.respond(embed=embed)

    @discord.slash_command(
        name="setup-champion-award",
        description="Award the weekly Setup Champion role to a member. Staff only."
    )
    @is_staff()
    async def award_setup_champion(
        self,
        ctx: discord.ApplicationContext,
        winner: discord.Option(discord.Member, "The winner of Setup of the Week", required=True)
    ):
        await ctx.defer()
        guild = ctx.guild
        champion_role_id = config.Roles.SETUP_CHAMPION
        
        if not champion_role_id:
            await ctx.respond("❌ SETUP_CHAMPION role ID is not configured in `.env`.")
            return

        champion_role = guild.get_role(champion_role_id)
        if not champion_role:
            await ctx.respond("❌ SETUP_CHAMPION role was not found in the guild list.")
            return

        # Remove the champion role from any previous member
        removed_members = []
        for member in guild.members:
            if champion_role in member.roles and member.id != winner.id:
                try:
                    await member.remove_roles(champion_role, reason="Setup Showdown: Weekly rotation")
                    removed_members.append(member.display_name)
                except discord.Forbidden:
                    log.error(f"Failed to remove Setup Champion role from {member}")

        # Assign the champion role to the new winner
        try:
            await winner.add_roles(champion_role, reason="Setup Showdown: Weekly winner")
        except discord.Forbidden:
            await ctx.respond(f"❌ Failed to assign the role. Please check my bot permission hierarchy.")
            return

        # Construct announcement embed
        announcement = discord.Embed(
            title="👑  Setup Champion of the Week  👑",
            description=(
                f"Estemed Citizens!\n\n"
                f"Please raise your glasses to **{winner.mention}**, crowned as this week's **Setup Champion**! 🍾✨\n\n"
                f"Their setup showcases incredible layout, premium aesthetics, and immaculate cable routing. "
                f"They have been awarded the {champion_role.mention} badge in the lounge!"
            ),
            colour=config.Colours.GOLD,
            timestamp=datetime.utcnow()
        )
        announcement.set_thumbnail(url=winner.display_avatar.url)
        announcement.set_footer(text="The Setup Lounge Showdown · The Richmen's")

        # Post in setup-chat
        chat_ch = guild.get_channel(config.Channels.SETUP_CHAT)
        if chat_ch:
            await chat_ch.send(embed=announcement)

        removed_str = f" (removed from: {', '.join(removed_members)})" if removed_members else ""
        await ctx.respond(f"👑 Successfully awarded {winner.mention} as Setup Champion{removed_str}!")

    @discord.slash_command(
        name="setup-lounge-info",
        description="[Staff] Post or refresh the official Setup Lounge directory guide."
    )
    @is_staff()
    async def setup_lounge_info_cmd(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "Target channel (default: #setup-lounge-info)", required=False)
    ):
        await ctx.defer(ephemeral=True)
        target = channel or ctx.guild.get_channel(config.Channels.SETUP_LOUNGE_INFO) or ctx.channel
        embed = build_setup_lounge_info_embed()
        await target.send(embed=embed)
        await ctx.respond(f"✅ Successfully posted Setup Lounge guide to {target.mention}!", ephemeral=True)


def build_setup_lounge_info_embed() -> discord.Embed:
    """Build the official gold-embellished directory guide for the Setup Lounge category."""
    embed = discord.Embed(
        title="🖥️  THE BARONY — SETUP LOUNGE DIRECTORY  🖥️",
        description=(
            "Welcome to **The Barony & Setup Lounge**! 🛠️✨\n"
            "An exclusive wing of The Richmen's Estate dedicated to PC hardware, aesthetic battlestations, "
            "workspaces, and hardware engineering.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "### 🏛️ 1. SHOWCASE CHANNELS & VOTING\n"
            "Post photos of your hardware setup in the designated showcase lounges to receive automatic community rating cards:\n\n"
            f"• <#{config.Channels.BATTLESTATION_SETUPS}> — Ultimate high-end luxury battlestations\n"
            f"• <#{config.Channels.GAMING_SETUPS}> — Elite gaming battle stations & RGB rigs\n"
            f"• <#{config.Channels.OFFICE_SETUPS}> — Clean productivity, coding & ergonomic workspaces\n"
            f"• <#{config.Channels.CREATIVE_SETUPS}> — Audio production, video editing & design suites\n"
            f"• <#{config.Channels.POTATO_SETUPS}> — Budget builds, retro rigs & janky survivals *(Potato Meter 🥔)*\n\n"
            "⭐ **Interactive Ratings:** Whenever you post an image in any showcase channel, The Architect attaches interactive rating buttons: "
            "`Aesthetics (1-5 ⭐)` and `Cable Management (1-5 ⭐)`.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "### 💬 2. DISCUSSION, ADVICE & WISHLIST\n"
            f"• <#{config.Channels.SETUP_CHAT}> — General desk setup discussion, gear chat & peripherals\n"
            f"• <#{config.Channels.SETUP_ADVICE}> — Ask for hardware upgrades, troubleshooting & layout tips\n"
            f"• <#{config.Channels.SETUP_SHOPPING}> — Drop Amazon/e-commerce links to auto-generate wishlist cards!\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "### ⚙️ 3. SETUP COMMANDS DIRECTORY\n"
            "• `/setups edit` — Save or update your PC specs, monitors, peripherals & furniture\n"
            "• `/setups view <@member>` — Inspect any resident's saved hardware specifications\n"
            "• `/setups leaderboard` — View the top 10 highest-rated setups across the estate\n"
            "• `/wishlist` — View top community-voted hardware products and shopping recommendations\n"
            "• `/setup-champion-award <@member>` — *(Staff)* Crown the weekly Setup Champion & role"
        ),
        colour=config.Colours.GOLD
    )
    embed.set_footer(text="The Richmen's Estate · The Barony Setup Network", icon_url=config.EMBED_FOOTER_ICON or None)
    return embed


def setup(bot: discord.Bot):
    bot.add_cog(SetupsCog(bot))
