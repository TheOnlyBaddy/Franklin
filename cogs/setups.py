# ============================================================
#  THE ARCHITECT BOT — cogs/setups.py
#  Setup Showcase & Interactive Rating System
# ============================================================

import logging
import io
import re
import html
import json
from collections import defaultdict
import asyncio
import aiohttp
from urllib.parse import urljoin, urlparse
from datetime import datetime, timezone
import discord
from discord.ext import commands
from sqlalchemy import select, func, delete

import config
from database import db
from database.models import SetupPost, SetupRating, GearWishlist
from utils.checks import check_is_staff

log = logging.getLogger("architect.setups")

ESTATE_GOLD = 0xC9A84C
POTATO_RUST = 0xD35400


# ── Visual Card Generator for Flex vs Potato Personalities ─────

def render_setup_card_embed(
    owner: discord.User | discord.Member,
    category_name: str,
    image_url: str,
    description: str | None = None,
    cpu: str | None = None,
    gpu: str | None = None,
    ram: str | None = None,
    storage: str | None = None,
    monitor: str | None = None,
    other_specs: str | None = None,
    total_votes: int = 0,
    avg_rating: float = 0.0,
    guild_icon_url: str | None = None,
) -> discord.Embed:
    """Generate state-aware setup showcase embed supporting Flex vs Potato personalities."""
    is_potato = "potato" in category_name.lower()

    if is_potato:
        color = POTATO_RUST
        header_title = "🥔  POTATO SETUP SHOWCASE"
        tagline = "*Budget doesn't mean boring — respecting the hustle!* 🥔"
        rating_field_name = "🥔 Potato Score"
        icon_symbol = "🥔"
    else:
        color = ESTATE_GOLD
        header_title = f"🖥️  {category_name.upper()} SHOWCASE"
        tagline = "*The Richmen's Estate · Community Hardware Showcase* ✨"
        rating_field_name = "⭐ Average Rating"
        icon_symbol = "⭐"

    desc_parts = [f"**Owner:** {owner.mention}\n{tagline}"]

    # Build formatted specs section
    specs_list = []
    if cpu and cpu.strip():
        specs_list.append(f"• **CPU:** {cpu.strip()}")
    if gpu and gpu.strip():
        specs_list.append(f"• **GPU:** {gpu.strip()}")
    if ram and ram.strip():
        specs_list.append(f"• **RAM:** {ram.strip()}")
    if storage and storage.strip():
        specs_list.append(f"• **Storage:** {storage.strip()}")
    if monitor and monitor.strip():
        specs_list.append(f"• **Display:** {monitor.strip()}")
    if other_specs and other_specs.strip():
        specs_list.append(f"• **Other Gear:** {other_specs.strip()}")

    if specs_list:
        desc_parts.append("\n**🖥️ Hardware Specs:**\n" + "\n".join(specs_list))
    elif description and description.strip() and description.strip() != "No description provided.":
        pass  # Will be shown in description block below
    else:
        desc_parts.append("\n**🖥️ Hardware Specs:**\n*No itemized specs specified.*")

    # Potato Achievements (Deterministic & Fun for Potato setups)
    if is_potato:
        potato_achievements = ["🏆 Still Running"]
        storage_lower = (storage or "").lower()
        desc_lower = (description or "").lower()
        other_lower = (other_specs or "").lower()

        if "hdd" in storage_lower or "hard drive" in storage_lower or "hdd" in desc_lower:
            potato_achievements.append("💾 HDD Survivor")
        else:
            potato_achievements.append("💾 Storage Veteran")

        if "60" in (monitor or "") or "60" in desc_lower or "fps" in desc_lower:
            potato_achievements.append("🧊 60 FPS Warrior")
        else:
            potato_achievements.append("⚡ Low-Temp Overclock")

        if "tape" in desc_lower or "wire" in desc_lower or "zip" in desc_lower or "box" in desc_lower:
            potato_achievements.append("🔌 Duct Tape Engineering")

        desc_parts.append("\n**🏆 Potato Achievements Unlocked:**\n" + "\n".join(f"• {a}" for a in potato_achievements[:3]))

    # Description / Story section
    clean_desc = (description or "").strip()
    if clean_desc and clean_desc != "No description provided.":
        desc_parts.append(f"\n**📝 Owner Notes & Story:**\n{clean_desc}")

    desc_parts.append(f"\n{'━' * 38}")

    embed = discord.Embed(
        title=header_title,
        description="\n".join(desc_parts),
        colour=color,
        timestamp=datetime.now(timezone.utc),
    )

    if image_url and image_url != "none":
        embed.set_image(url=image_url)

    # Dynamic Rating calculation
    if total_votes > 0:
        icons_count = min(5, max(1, round(avg_rating)))
        visual_icons = icon_symbol * icons_count
        rating_val = f"**{avg_rating:.1f} / 5.0** {visual_icons} `({total_votes:,} vote{'s' if total_votes != 1 else ''})`"
    else:
        rating_val = f"**0.0 / 5.0** ☆ `(0 votes)`"

    embed.add_field(name=rating_field_name, value=rating_val, inline=True)

    embed.set_footer(
        text=f"The Richmen's Estate · {category_name}",
        icon_url=guild_icon_url,
    )

    return embed


# ── Rating Selector View (Ephemeral Modal / Button Menu) ───────

class SetupStarRatingButton(discord.ui.Button):
    def __init__(self, stars: int, is_potato: bool = False):
        label = f"{stars} {'🥔' if is_potato else '★'}"
        super().__init__(
            label=label,
            style=discord.ButtonStyle.secondary if stars < 4 else discord.ButtonStyle.primary,
            custom_id=f"fr_setup_select_star_{stars}",
        )
        self.stars = stars
        self.is_potato = is_potato

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        msg_id = getattr(self.view, "message_id", 0) or (interaction.message.id if interaction.message else 0)
        voter_id = interaction.user.id

        if not msg_id:
            await interaction.followup.send("❌ Error target setup message not identified.", ephemeral=True)
            return

        try:
            async with await db.get_session() as session:
                # 1. Fetch post
                stmt = select(SetupPost).where(SetupPost.message_id == msg_id)
                res = await session.execute(stmt)
                post = res.scalar_one_or_none()

                if not post:
                    await interaction.followup.send("❌ Setup record not found in database.", ephemeral=True)
                    return

                # 2. Block self-rating
                if post.user_id == voter_id:
                    await interaction.followup.send("❌ You cannot rate your own setup!", ephemeral=True)
                    return

                # 3. Upsert user rating
                rating_stmt = select(SetupRating).where(
                    SetupRating.message_id == msg_id,
                    SetupRating.user_id == voter_id,
                )
                r_res = await session.execute(rating_stmt)
                existing_rating = r_res.scalar_one_or_none()

                if existing_rating:
                    existing_rating.stars = self.stars
                else:
                    new_rating = SetupRating(
                        message_id=msg_id,
                        user_id=voter_id,
                        stars=self.stars,
                    )
                    session.add(new_rating)

                await session.commit()

                # 4. Calculate new stats
                stats_stmt = select(
                    func.count(SetupRating.id),
                    func.sum(SetupRating.stars),
                    func.avg(SetupRating.stars),
                ).where(SetupRating.message_id == msg_id)
                stats_res = await session.execute(stats_stmt)
                total_count, sum_stars, avg_stars = stats_res.one()

                total_count = total_count or 0
                avg_stars = float(avg_stars) if avg_stars else 0.0

                post.total_votes = total_count
                post.sum_stars = sum_stars or 0
                post.avg_rating = avg_stars
                await session.commit()

                # 5. Fetch target channel & message to edit embed in real-time
                try:
                    ch = interaction.guild.get_channel(post.channel_id) if interaction.guild else None
                    if ch:
                        target_msg = await ch.fetch_message(post.message_id)
                        owner_member = interaction.guild.get_member(post.user_id) if interaction.guild else None
                        if not owner_member:
                            owner_member = await interaction.client.fetch_user(post.user_id)

                        guild_icon = interaction.guild.icon.url if (interaction.guild and interaction.guild.icon) else None
                        new_embed = render_setup_card_embed(
                            owner=owner_member or interaction.user,
                            category_name=post.category_name,
                            image_url=post.image_url,
                            description=post.description,
                            cpu=post.cpu,
                            gpu=post.gpu,
                            ram=post.ram,
                            storage=post.storage,
                            monitor=post.monitor,
                            other_specs=post.other_specs,
                            total_votes=post.total_votes,
                            avg_rating=post.avg_rating,
                            guild_icon_url=guild_icon,
                        )
                        await target_msg.edit(embed=new_embed)
                except Exception as e:
                    log.debug(f"Notice updating setup card embed after vote: {e}")

                unit = "potato score" if self.is_potato else "stars"
                await interaction.followup.send(
                    f"✅ You rated this setup **{self.stars}/5 {unit}**!",
                    ephemeral=True,
                )
        except Exception as e:
            log.error(f"Error processing setup rating: {e}", exc_info=e)
            try:
                await interaction.followup.send(f"❌ Failed to record your rating: {e}", ephemeral=True)
            except Exception:
                pass


class SetupRatingSelectorView(discord.ui.View):
    """Ephemeral rating view offering 1-5 star or potato buttons."""
    def __init__(self, message_id: int, is_potato: bool = False):
        super().__init__(timeout=120)
        self.message_id = message_id
        for i in range(1, 6):
            self.add_item(SetupStarRatingButton(stars=i, is_potato=is_potato))


# ── Action View Attached to Every Showcase Card ───────────────

class SetupActionView(discord.ui.View):
    """Persistent view attached to setup showcase cards: [ Rate ] [ Discussion ] [ Specs ]"""
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Rate Setup",
        style=discord.ButtonStyle.primary,
        emoji="⭐",
        custom_id="setup_action_rate",
    )
    async def rate_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        msg_id = interaction.message.id
        voter_id = interaction.user.id

        # Check setup record
        async with await db.get_session() as session:
            stmt = select(SetupPost).where(SetupPost.message_id == msg_id)
            res = await session.execute(stmt)
            post = res.scalar_one_or_none()

            if not post:
                await interaction.followup.send("❌ Setup record not found in database.", ephemeral=True)
                return

            if post.user_id == voter_id:
                await interaction.followup.send("❌ You cannot rate your own setup!", ephemeral=True)
                return

            is_potato = "potato" in post.category_name.lower()
            existing_stmt = select(SetupRating).where(
                SetupRating.message_id == msg_id,
                SetupRating.user_id == voter_id,
            )
            e_res = await session.execute(existing_stmt)
            existing = e_res.scalar_one_or_none()

        view = SetupRatingSelectorView(message_id=msg_id, is_potato=is_potato)
        current_str = f"\nYour current rating: **{existing.stars}/5**" if existing else ""
        icon = "🥔" if is_potato else "⭐"
        await interaction.followup.send(
            f"Select your rating for this {post.category_name} {icon}:{current_str}",
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(
        label="Discussion",
        style=discord.ButtonStyle.secondary,
        emoji="💬",
        custom_id="setup_action_discuss",
    )
    async def discuss_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        msg_id = interaction.message.id
        async with await db.get_session() as session:
            stmt = select(SetupPost).where(SetupPost.message_id == msg_id)
            res = await session.execute(stmt)
            post = res.scalar_one_or_none()

        if post and post.thread_id and interaction.guild:
            thread_url = f"https://discord.com/channels/{interaction.guild.id}/{post.thread_id}"
            await interaction.followup.send(
                f"💬 **[Click here to open the Discussion Thread]({thread_url})**",
                ephemeral=True,
            )
        else:
            await interaction.followup.send("💬 Check the thread attached below this setup post for comments & discussion!", ephemeral=True)

    @discord.ui.button(
        label="Details & Specs",
        style=discord.ButtonStyle.secondary,
        emoji="🔍",
        custom_id="setup_action_specs",
    )
    async def specs_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        msg_id = interaction.message.id
        async with await db.get_session() as session:
            stmt = select(SetupPost).where(SetupPost.message_id == msg_id)
            res = await session.execute(stmt)
            post = res.scalar_one_or_none()

        if not post:
            await interaction.followup.send("❌ Setup details not found in database.", ephemeral=True)
            return

        owner = interaction.guild.get_member(post.user_id) if interaction.guild else None
        if not owner:
            owner = await interaction.client.fetch_user(post.user_id)

        embed = discord.Embed(
            title=f"🔍  Full Hardware Specs & Details — {post.category_name}",
            colour=POTATO_RUST if "potato" in post.category_name.lower() else ESTATE_GOLD,
            timestamp=post.created_at or datetime.now(timezone.utc),
        )
        embed.add_field(name="Owner", value=owner.mention if owner else f"<@{post.user_id}>", inline=True)
        embed.add_field(name="Rating", value=f"⭐ **{post.avg_rating:.1f}/5.0** (`{post.total_votes}` votes)", inline=True)

        specs_info = []
        if post.cpu: specs_info.append(f"**CPU:** {post.cpu}")
        if post.gpu: specs_info.append(f"**GPU:** {post.gpu}")
        if post.ram: specs_info.append(f"**RAM:** {post.ram}")
        if post.storage: specs_info.append(f"**Storage:** {post.storage}")
        if post.monitor: specs_info.append(f"**Display:** {post.monitor}")
        if post.other_specs: specs_info.append(f"**Other Gear:** {post.other_specs}")

        if specs_info:
            embed.add_field(name="Hardware Specs", value="\n".join(specs_info), inline=False)
        else:
            embed.add_field(name="Hardware Specs", value="*No detailed specs registered.*", inline=False)

        if post.description:
            embed.add_field(name="Owner Story & Notes", value=post.description[:1000], inline=False)

        if post.image_url and post.image_url != "none":
            embed.set_thumbnail(url=post.image_url)

        await interaction.followup.send(embed=embed, ephemeral=True)


# ── Legacy / Backwards Compatibility Rating View ──────────────

class SetupRatingButton(discord.ui.Button):
    def __init__(self, stars: int):
        super().__init__(
            label=f"{stars} ★",
            style=discord.ButtonStyle.secondary if stars < 4 else discord.ButtonStyle.primary,
            custom_id=f"fr_setup_rate_{stars}",
        )
        self.stars = stars

    async def callback(self, interaction: discord.Interaction):
        btn = SetupStarRatingButton(stars=self.stars, is_potato=False)
        btn.view = self.view
        await btn.callback(interaction)


class SetupRatingView(discord.ui.View):
    """Legacy rating view containing 1-5 star buttons for backwards compatibility."""
    def __init__(self):
        super().__init__(timeout=None)
        for i in range(1, 6):
            self.add_item(SetupRatingButton(stars=i))


# ── Setup Advice Solved Button ────────────────────────────────

class SetupAdviceSolvedView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Mark as Solved",
        style=discord.ButtonStyle.success,
        emoji="✅",
        custom_id="setup_advice_solve_btn",
    )
    async def mark_solved(self, button: discord.ui.Button, interaction: discord.Interaction):
        thread = interaction.channel
        if not isinstance(thread, discord.Thread):
            await interaction.response.send_message("❌ This button must be used inside the advice thread.", ephemeral=True)
            return

        has_staff = check_is_staff(interaction.user)
        is_owner = (thread.owner_id == interaction.user.id)

        if not (is_owner or has_staff):
            await interaction.response.send_message("❌ Only the member who asked the question (or Staff) can mark it as solved.", ephemeral=True)
            return

        button.disabled = True
        button.label = f"Solved by {interaction.user.display_name}"
        button.style = discord.ButtonStyle.secondary

        new_name = thread.name
        if "🔴" in new_name:
            new_name = new_name.replace("🔴", "🟢")
        elif not new_name.startswith("🟢"):
            new_name = f"🟢 {new_name}"

        try:
            await thread.edit(name=new_name[:100])
        except Exception as e:
            log.debug(f"Error editing thread name: {e}")

        embed = discord.Embed(
            title="✅  Hardware & Setup Question Solved",
            description=(
                f"This advice request has been marked as **Solved** by {interaction.user.mention}!\n\n"
                "Thank you to everyone who provided recommendations and troubleshooting advice. 🛠️"
            ),
            colour=0x2ECC71,
            timestamp=datetime.now(timezone.utc),
        )
        try:
            if not interaction.response.is_done():
                await interaction.response.edit_message(view=self)
            elif interaction.message:
                await interaction.message.edit(view=self)
        except Exception as e:
            log.debug(f"Notice updating mark_solved view: {e}")
        await thread.send(embed=embed)


# ── Setup Shopping & Gear Recommendations ─────────────────────

SETUP_SHOP_RECOMMENDS: dict[int, set[int]] = defaultdict(set)
SETUP_SHOP_WISHLISTS: dict[int, set[int]] = defaultdict(set)


class SetupShoppingRecommendButton(discord.ui.Button):
    def __init__(self, count: int = 0):
        super().__init__(
            label=f"Recommend ({count})" if count else "Recommend",
            style=discord.ButtonStyle.secondary,
            emoji="👍",
            custom_id="setup_shop_recommend_btn",
        )

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        msg_id = interaction.message.id if interaction.message else 0
        user_id = interaction.user.id

        label = self.label or ""
        current = 0
        if "(" in label and ")" in label:
            try:
                current = int(label.split("(")[1].split(")")[0])
            except ValueError:
                current = 0

        user_set = SETUP_SHOP_RECOMMENDS[msg_id]

        if user_id in user_set:
            user_set.remove(user_id)
            current = max(0, current - 1)
            self.label = f"Recommend ({current})" if current > 0 else "Recommend"
            if current == 0:
                self.style = discord.ButtonStyle.secondary
            try:
                if interaction.message:
                    await interaction.message.edit(view=self.view)
            except Exception as e:
                log.debug(f"Notice updating recommend button view: {e}")
            await interaction.followup.send("❌ Removed from your recommendations.", ephemeral=True)
        else:
            user_set.add(user_id)
            current += 1
            self.label = f"Recommend ({current})"
            self.style = discord.ButtonStyle.primary
            try:
                if interaction.message:
                    await interaction.message.edit(view=self.view)
            except Exception as e:
                log.debug(f"Notice updating recommend button view: {e}")
            await interaction.followup.send("👍 You recommended this gear item!", ephemeral=True)


class SetupShoppingWantButton(discord.ui.Button):
    def __init__(self, count: int = 0):
        super().__init__(
            label=f"Want This ({count})" if count else "Want This",
            style=discord.ButtonStyle.secondary,
            emoji="🔥",
            custom_id="setup_shop_want_btn",
        )

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        msg_id = interaction.message.id if interaction.message else 0
        user_id = interaction.user.id

        label = self.label or ""
        current = 0
        if "(" in label and ")" in label:
            try:
                current = int(label.split("(")[1].split(")")[0])
            except ValueError:
                current = 0

        user_set = SETUP_SHOP_WISHLISTS[msg_id]

        item_title = "Hardware & Gear Item"
        product_url = None
        if interaction.message and interaction.message.embeds:
            em = interaction.message.embeds[0]
            if em.title:
                clean_t = em.title.replace("🛒  ", "").strip()
                if clean_t:
                    item_title = clean_t[:200]
            product_url = em.url
            if not product_url and em.description:
                m = re.search(r'\[(?:View & Buy|View Product|Store|Product)[^\]]*\]\((https?://[^\)]+)\)', em.description)
                if m:
                    product_url = m.group(1)

        try:
            async with await db.get_session() as session:
                stmt = select(GearWishlist).where(
                    GearWishlist.user_id == user_id,
                    GearWishlist.message_id == msg_id,
                )
                res = await session.execute(stmt)
                existing = res.scalar_one_or_none()

                if existing or (user_id in user_set):
                    if existing:
                        await session.delete(existing)
                        await session.commit()
                    user_set.discard(user_id)
                    current = max(0, current - 1)
                    self.label = f"Want This ({current})" if current > 0 else "Want This"
                    if current == 0:
                        self.style = discord.ButtonStyle.secondary
                    try:
                        if interaction.message:
                            await interaction.message.edit(view=self.view)
                    except Exception as e:
                        log.debug(f"Notice updating want button view: {e}")
                    await interaction.followup.send("🗑️ Removed from your hardware wishlist!", ephemeral=True)
                else:
                    new_item = GearWishlist(
                        guild_id=interaction.guild_id or config.GUILD_ID,
                        user_id=user_id,
                        item_name=item_title,
                        product_url=product_url,
                        message_id=msg_id,
                        added_at=datetime.utcnow(),
                    )
                    session.add(new_item)
                    await session.commit()
                    user_set.add(user_id)
                    current += 1
                    self.label = f"Want This ({current})"
                    self.style = discord.ButtonStyle.primary
                    try:
                        if interaction.message:
                            await interaction.message.edit(view=self.view)
                    except Exception as e:
                        log.debug(f"Notice updating want button view: {e}")
                    await interaction.followup.send(
                        "🔥 Added to your hardware wishlist!\n💡 *Tip: Type `/wishlist` anytime to view all your saved items.*",
                        ephemeral=True,
                    )
        except Exception as e:
            log.error(f"Error handling want button callback: {e}", exc_info=e)
            try:
                await interaction.followup.send(f"❌ Could not update wishlist: {e}", ephemeral=True)
            except Exception:
                pass


class SetupShoppingView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(SetupShoppingRecommendButton())
        self.add_item(SetupShoppingWantButton())


# ── Interactive Wishlist UI Components ─────────────────────────

def render_wishlist_embed(user: discord.User | discord.Member, items: list[GearWishlist]) -> discord.Embed:
    embed = discord.Embed(
        title=f"🔥  Hardware & Gear Wishlist — {user.display_name}",
        description=f"You have **{len(items)}** item{'s' if len(items) != 1 else ''} saved on your wishlist.\n{'━' * 38}",
        colour=ESTATE_GOLD,
        timestamp=datetime.now(timezone.utc),
    )

    lines = []
    for i, item in enumerate(items, 1):
        ts = int(item.added_at.timestamp())
        if item.product_url:
            lines.append(f"`#{i}` 🔥 **[{item.item_name}]({item.product_url})** — added <t:{ts}:R>")
        else:
            lines.append(f"`#{i}` 🔥 **{item.item_name}** — added <t:{ts}:R>")

    embed.description += "\n\n" + "\n\n".join(lines[:20])
    if len(items) > 20:
        embed.description += f"\n\n*...and {len(items) - 20} more items.*"

    embed.set_footer(text="Use the dropdown below to remove any item from your wishlist.")
    return embed


class WishlistRemoveSelect(discord.ui.Select):
    def __init__(self, items: list[GearWishlist]):
        options = []
        for item in items[:25]:
            clean_name = item.item_name[:50]
            options.append(
                discord.SelectOption(
                    label=clean_name,
                    value=str(item.id),
                    description=f"Added {item.added_at.strftime('%b %d, %Y')}",
                    emoji="🗑️",
                )
            )
        super().__init__(
            placeholder="Select an item to remove from your wishlist...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        item_id = int(self.values[0])
        user_id = interaction.user.id

        async with await db.get_session() as session:
            stmt = select(GearWishlist).where(
                GearWishlist.id == item_id,
                GearWishlist.user_id == user_id,
            )
            res = await session.execute(stmt)
            item = res.scalar_one_or_none()

            if not item:
                await interaction.followup.send("❌ Item not found in your wishlist.", ephemeral=True)
                return

            removed_name = item.item_name
            await session.delete(item)
            await session.commit()

        async with await db.get_session() as session:
            stmt = select(GearWishlist).where(
                GearWishlist.user_id == user_id,
            ).order_by(GearWishlist.added_at.desc())
            res = await session.execute(stmt)
            updated_items = res.scalars().all()

        try:
            if not updated_items:
                embed = discord.Embed(
                    title=f"🔥 Hardware Wishlist — {interaction.user.display_name}",
                    description="Your hardware wishlist is currently empty!\n\n💡 *Tip: Click 🔥 Want This on gear cards in `#setup-shopping-list` or use `/wishlist add` to save items.*",
                    colour=ESTATE_GOLD,
                )
                await interaction.edit_original_response(embed=embed, view=None)
            else:
                embed = render_wishlist_embed(interaction.user, updated_items)
                view = WishlistRemoveView(updated_items)
                await interaction.edit_original_response(embed=embed, view=view)
            await interaction.followup.send(f"🗑️ Removed **{removed_name}** from your wishlist!", ephemeral=True)
        except Exception as e:
            log.debug(f"Notice updating wishlist remove selection response: {e}")


class WishlistRemoveView(discord.ui.View):
    def __init__(self, items: list[GearWishlist]):
        super().__init__(timeout=180)
        self.add_item(WishlistRemoveSelect(items))


# ── Interactive Gear Recommendation Modal ─────────────────────

class RecommendGearModal(discord.ui.Modal):
    def __init__(self, cog: "SetupsCog"):
        super().__init__(title="Recommend Hardware / Gear")
        self.cog = cog

        self.link_input = discord.ui.InputText(
            label="Product Link (URL)",
            placeholder="https://... (Flipkart, Amazon, custom store, etc.)",
            style=discord.InputTextStyle.short,
            required=True,
        )
        self.add_item(self.link_input)

        self.name_input = discord.ui.InputText(
            label="Item Name",
            placeholder="e.g. Logitech G Pro X Superlight 2 (Auto-scraped if empty)",
            style=discord.InputTextStyle.short,
            required=False,
        )
        self.add_item(self.name_input)

        self.thoughts_input = discord.ui.InputText(
            label="Your Review / Thoughts",
            placeholder="Why do you recommend this gear? What do you think about it?",
            style=discord.InputTextStyle.long,
            required=False,
            max_length=1000,
        )
        self.add_item(self.thoughts_input)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        link = (self.link_input.value or "").strip()
        name = (self.name_input.value or "").strip() or None
        thoughts = (self.thoughts_input.value or "").strip() or None

        if not link.startswith("http://") and not link.startswith("https://"):
            link = "https://" + link

        target_ch_id = config.Channels.SETUP_SHOPPING
        target_channel = interaction.guild.get_channel(target_ch_id) if (interaction.guild and target_ch_id) else None
        if not target_channel:
            target_channel = interaction.channel

        try:
            card_msg = await self.cog.dispatch_gear_card(
                channel=target_channel,
                author=interaction.user,
                product_url=link,
                custom_name=name,
                user_note=thoughts,
            )
            await interaction.followup.send(
                f"✅ Your gear recommendation has been posted in {target_channel.mention}!\n🔗 [Jump to Card]({card_msg.jump_url})",
                ephemeral=True,
            )
        except Exception as e:
            log.error(f"Error dispatching gear card from modal: {e}", exc_info=e)
            await interaction.followup.send(f"❌ Failed to post gear recommendation: {e}", ephemeral=True)


# ── Interactive Setup Submission Modal & Preview System ────────

class SubmitSetupModal(discord.ui.Modal):
    """Modal for creating/editing setup specs before publishing."""
    def __init__(self, cog: "SetupsCog", category_name: str, image_url: str, initial_data: dict | None = None):
        is_potato = "potato" in category_name.lower()
        title = "🥔 Submit Potato Rig Showcase" if is_potato else "🖥️ Submit Gaming Setup Showcase"
        super().__init__(title=title[:45])
        self.cog = cog
        self.category_name = category_name
        self.image_url = image_url
        initial = initial_data or {}

        self.cpu_input = discord.ui.InputText(
            label="CPU (Processor)",
            placeholder="e.g. Intel i7-13700K or Core 2 Duo",
            style=discord.InputTextStyle.short,
            required=False,
            default=initial.get("cpu", ""),
        )
        self.add_item(self.cpu_input)

        self.gpu_input = discord.ui.InputText(
            label="GPU (Graphics Card)",
            placeholder="e.g. NVIDIA RTX 4080 or GT 710",
            style=discord.InputTextStyle.short,
            required=False,
            default=initial.get("gpu", ""),
        )
        self.add_item(self.gpu_input)

        self.ram_input = discord.ui.InputText(
            label="RAM (Memory)",
            placeholder="e.g. 32GB DDR5-6000 or 4GB DDR3",
            style=discord.InputTextStyle.short,
            required=False,
            default=initial.get("ram", ""),
        )
        self.add_item(self.ram_input)

        self.storage_input = discord.ui.InputText(
            label="Storage Drives",
            placeholder="e.g. 2TB NVMe SSD or 500GB HDD",
            style=discord.InputTextStyle.short,
            required=False,
            default=initial.get("storage", ""),
        )
        self.add_item(self.storage_input)

        self.desc_input = discord.ui.InputText(
            label="Setup Story / Owner Notes",
            placeholder="Tell us about your build, lighting, peripherals, or potato survival story!",
            style=discord.InputTextStyle.long,
            required=False,
            max_length=1000,
            default=initial.get("description", ""),
        )
        self.add_item(self.desc_input)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        setup_data = {
            "category_name": self.category_name,
            "image_url": self.image_url,
            "cpu": (self.cpu_input.value or "").strip() or None,
            "gpu": (self.gpu_input.value or "").strip() or None,
            "ram": (self.ram_input.value or "").strip() or None,
            "storage": (self.storage_input.value or "").strip() or None,
            "description": (self.desc_input.value or "").strip() or None,
        }

        # Render Preview Card
        guild_icon = interaction.guild.icon.url if (interaction.guild and interaction.guild.icon) else None
        preview_embed = render_setup_card_embed(
            owner=interaction.user,
            category_name=self.category_name,
            image_url=self.image_url,
            description=setup_data["description"],
            cpu=setup_data["cpu"],
            gpu=setup_data["gpu"],
            ram=setup_data["ram"],
            storage=setup_data["storage"],
            guild_icon_url=guild_icon,
        )

        preview_view = SetupPreviewView(cog=self.cog, setup_data=setup_data)
        await interaction.followup.send(
            content="📋 **SETUP PREVIEW — Verify your showcase card before publishing to the channel!**",
            embed=preview_embed,
            view=preview_view,
            ephemeral=True,
        )


class SetupPreviewView(discord.ui.View):
    """Preview step view: [ Edit ] [ Publish ] [ Cancel ]"""
    def __init__(self, cog: "SetupsCog", setup_data: dict):
        super().__init__(timeout=300)
        self.cog = cog
        self.setup_data = setup_data

    @discord.ui.button(label="Publish Setup", style=discord.ButtonStyle.success, emoji="🚀")
    async def publish_btn(self, button: discord.ui.Button, interaction: discord.Interaction):
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass

        # Determine target channel
        target_ch_id = config.Channels.POTATO_SETUPS if "potato" in self.setup_data["category_name"].lower() else config.Channels.GAMING_SETUPS
        target_channel = interaction.guild.get_channel(target_ch_id) if (interaction.guild and target_ch_id) else None
        if not target_channel:
            target_channel = interaction.channel

        guild_icon = interaction.guild.icon.url if (interaction.guild and interaction.guild.icon) else None
        card_embed = render_setup_card_embed(
            owner=interaction.user,
            category_name=self.setup_data["category_name"],
            image_url=self.setup_data["image_url"],
            description=self.setup_data.get("description"),
            cpu=self.setup_data.get("cpu"),
            gpu=self.setup_data.get("gpu"),
            ram=self.setup_data.get("ram"),
            storage=self.setup_data.get("storage"),
            guild_icon_url=guild_icon,
        )

        card_msg = await target_channel.send(embed=card_embed, view=SetupActionView())

        # Create Discussion Thread
        thread_id = None
        try:
            thread = await card_msg.create_thread(
                name=f"💬 {interaction.user.display_name}'s {self.setup_data['category_name']} Discussion",
                auto_archive_duration=1440,
            )
            thread_id = thread.id
            await thread.send(
                f"💬 **Welcome to the discussion thread for {interaction.user.mention}'s setup!**\n"
                "Ask questions, share recommendations, or discuss their hardware specs below! 🎮"
            )
        except Exception as e:
            log.debug(f"Notice creating setup thread: {e}")

        # Save to DB
        try:
            async with await db.get_session() as session:
                new_post = SetupPost(
                    guild_id=interaction.guild_id or config.GUILD_ID,
                    channel_id=target_channel.id,
                    message_id=card_msg.id,
                    user_id=interaction.user.id,
                    category_name=self.setup_data["category_name"],
                    image_url=self.setup_data["image_url"],
                    description=self.setup_data.get("description"),
                    cpu=self.setup_data.get("cpu"),
                    gpu=self.setup_data.get("gpu"),
                    ram=self.setup_data.get("ram"),
                    storage=self.setup_data.get("storage"),
                    total_votes=0,
                    sum_stars=0,
                    avg_rating=0.0,
                    thread_id=thread_id,
                )
                session.add(new_post)
                await session.commit()
        except Exception as e:
            log.error(f"Failed saving setup submission to DB: {e}", exc_info=e)

        await interaction.followup.send(
            f"🎉 **Your setup showcase has been published!**\n🔗 [Jump to Showcase Card]({card_msg.jump_url}) in {target_channel.mention}",
            ephemeral=True,
        )

    @discord.ui.button(label="Edit Specs", style=discord.ButtonStyle.secondary, emoji="✏️")
    async def edit_btn(self, button: discord.ui.Button, interaction: discord.Interaction):
        modal = SubmitSetupModal(
            cog=self.cog,
            category_name=self.setup_data["category_name"],
            image_url=self.setup_data["image_url"],
            initial_data=self.setup_data,
        )
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger, emoji="❌")
    async def cancel_btn(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.send_message("❌ Setup submission cancelled.", ephemeral=True)


# ── Setup Lounge Cog Main Implementation ──────────────────────

class SetupsCog(commands.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        """Register persistent views on startup."""
        self.bot.add_view(SetupActionView())
        self.bot.add_view(SetupRatingView())
        self.bot.add_view(SetupAdviceSolvedView())
        self.bot.add_view(SetupShoppingView())

    def _get_setup_channel_config(self, channel_id: int):
        """Map channel IDs to their setup category name & emoji."""
        mapping = {
            config.Channels.BATTLESTATION_SETUPS: ("Battlestation", "🖥️"),
            config.Channels.GAMING_SETUPS:       ("Gaming Setup", "🎮"),
            config.Channels.OFFICE_SETUPS:       ("Office Workspace", "💼"),
            config.Channels.CREATIVE_SETUPS:     ("Creative Studio", "🎨"),
            config.Channels.POTATO_SETUPS:       ("Potato Rig", "🥔"),
        }
        return mapping.get(channel_id)

    def _parse_html_metadata(self, text: str, base_url: str) -> dict:
        data = {"title": None, "description": None, "image_url": None, "site_name": None}
        if not text:
            return data

        ld_matches = re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', text, re.I | re.S)
        for ld_text in ld_matches:
            try:
                ld_obj = json.loads(ld_text.strip())
                stack = ld_obj if isinstance(ld_obj, list) else [ld_obj]
                while stack:
                    item = stack.pop(0)
                    if not isinstance(item, dict):
                        continue
                    if "@graph" in item and isinstance(item["@graph"], list):
                        stack.extend(item["@graph"])
                    if not data["title"] and item.get("name"):
                        data["title"] = str(item["name"]).strip()
                    if not data["description"] and item.get("description"):
                        data["description"] = str(item["description"]).strip()[:300]
                    if not data["image_url"]:
                        img = item.get("image") or item.get("thumbnailUrl")
                        if isinstance(img, list) and img:
                            data["image_url"] = str(img[0] if not isinstance(img[0], dict) else img[0].get("url", ""))
                        elif isinstance(img, dict) and img.get("url"):
                            data["image_url"] = str(img["url"])
                        elif isinstance(img, str):
                            data["image_url"] = img
            except Exception:
                pass

        if not data["image_url"]:
            img_patterns = [
                r'<meta[^>]+(?:property|name)=["\'](?:og:image|og:image:url|og:image:secure_url|twitter:image:src|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|og:image:url|og:image:secure_url|twitter:image:src|twitter:image)["\']',
                r'<link[^>]+rel=["\']image_src["\'][^>]+href=["\']([^"\']+)["\']',
                r'<meta[^>]+itemprop=["\']image["\'][^>]+content=["\']([^"\']+)["\']',
                r'<meta[^>]+name=["\']thumbnail["\'][^>]+content=["\']([^"\']+)["\']',
            ]
            for pat in img_patterns:
                m = re.search(pat, text, re.I)
                if m:
                    data["image_url"] = html.unescape(m.group(1).strip())
                    break

        if not data["image_url"]:
            fk_m = re.search(r'(https?://rukminim\d*\.flixcart\.com/image/[^\s"\'<>]+\.(?:jpeg|jpg|png|webp))', text, re.I)
            if fk_m:
                data["image_url"] = fk_m.group(1)
            amz_m = re.search(r'(https?://(?:images-(?:na|eu)\.ssl-images-amazon\.com|m\.media-amazon\.com)/images/I/[A-Za-z0-9%\-_+\.]+\.(?:jpg|jpeg|png|webp))', text, re.I)
            if amz_m:
                data["image_url"] = amz_m.group(1)

        if not data["title"]:
            title_patterns = [
                r'<meta[^>]+(?:property|name)=["\'](?:og:title|twitter:title)["\'][^>]+content=["\']([^"\']+)["\']',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:title|twitter:title)["\']',
                r'<title[^>]*>([^<]+)</title>',
            ]
            for pat in title_patterns:
                m = re.search(pat, text, re.I)
                if m:
                    data["title"] = html.unescape(m.group(1).strip())
                    break

        if not data["description"]:
            desc_patterns = [
                r'<meta[^>]+(?:property|name)=["\'](?:og:description|twitter:description|description)["\'][^>]+content=["\']([^"\']+)["\']',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:description|twitter:description|description)["\']',
            ]
            for pat in desc_patterns:
                m = re.search(pat, text, re.I)
                if m:
                    data["description"] = html.unescape(m.group(1).strip())[:300]
                    break

        m = re.search(r'<meta[^>]+(?:property|name)=["\']og:site_name["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
        if m:
            data["site_name"] = html.unescape(m.group(1).strip())

        if data["image_url"]:
            img = data["image_url"]
            if img.startswith("//"):
                img = "https:" + img
            elif img.startswith("/"):
                img = urljoin(base_url, img)
            if "rukminim" in img and "/image/" in img:
                img = re.sub(r'/image/\d+/\d+/', '/image/800/800/', img)
            if "media-amazon.com" in img:
                img = re.sub(r'\._[A-Z0-9_,]+_\.jpg$', '.jpg', img)
            data["image_url"] = img

        if data["title"]:
            data["title"] = re.sub(r'\s*[\-|\:\|•]\s*(?:Flipkart\.com|Amazon\.in|Amazon\.com|Best Buy|Newegg|eBay|Walmart).*$', '', data["title"], flags=re.I).strip()

        return data

    async def _scrape_product_metadata(self, url: str) -> dict:
        if not url:
            return {"title": None, "description": None, "image_url": None, "site_name": None}

        if not url.startswith("http://") and not url.startswith("https://"):
            url = "https://" + url

        uas = [
            "WhatsApp/2.21.12.21 A",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Discordbot/2.0; +https://discordapp.com",
        ]

        timeout = aiohttp.ClientTimeout(total=4)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            for ua in uas:
                headers = {
                    "User-Agent": ua,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Cache-Control": "no-cache",
                }
                try:
                    async with session.get(url, headers=headers, allow_redirects=True) as resp:
                        if resp.status in (200, 203):
                            text = await resp.text(errors="ignore")
                            meta = self._parse_html_metadata(text, str(resp.url))
                            if meta.get("image_url"):
                                return meta
                            if meta.get("title"):
                                return meta
                except Exception as e:
                    log.debug(f"Notice scraping {url} with {ua[:15]}: {e}")

        return {"title": None, "description": None, "image_url": None, "site_name": None}

    async def dispatch_gear_card(
        self,
        channel: discord.TextChannel,
        author: discord.Member | discord.User,
        product_url: str | None = None,
        custom_name: str | None = None,
        user_note: str | None = None,
        attachment: discord.Attachment | None = None,
        discord_embeds: list[discord.Embed] | None = None,
    ) -> discord.Message:
        if product_url and product_url.startswith("www."):
            product_url = "https://" + product_url

        file_to_send = None
        image_url = None

        if attachment:
            try:
                b = await attachment.read()
                clean_ext = ".png"
                if attachment.filename and "." in attachment.filename:
                    ext = attachment.filename.rsplit(".", 1)[-1].lower()
                    if ext in ["png", "jpg", "jpeg", "webp", "gif"]:
                        clean_ext = f".{ext}"
                filename = f"gear_{author.id}{clean_ext}"
                file_to_send = discord.File(io.BytesIO(b), filename=filename)
                image_url = f"attachment://{filename}"
            except Exception as e:
                log.debug(f"Failed to read attachment bytes: {e}")
                image_url = attachment.url

        scraped_title = None
        scraped_desc = None
        site_name = None

        if discord_embeds:
            for em in discord_embeds:
                if not image_url:
                    if em.image and em.image.url:
                        image_url = em.image.url
                    elif em.thumbnail and em.thumbnail.url:
                        image_url = em.thumbnail.url
                if em.title and not scraped_title:
                    scraped_title = em.title
                if em.description and not scraped_desc:
                    scraped_desc = em.description
                if em.provider and em.provider.name and not site_name:
                    site_name = em.provider.name

        if product_url and (not image_url or not scraped_title):
            scraped_data = await self._scrape_product_metadata(product_url)
            if not image_url and scraped_data.get("image_url"):
                image_url = scraped_data["image_url"]
            if not scraped_title and scraped_data.get("title"):
                scraped_title = scraped_data["title"]
            if not scraped_desc and scraped_data.get("description"):
                scraped_desc = scraped_data["description"]
            if not site_name and scraped_data.get("site_name"):
                site_name = scraped_data["site_name"]

        if not site_name and product_url:
            lower_url = product_url.lower()
            if "flipkart." in lower_url: site_name = "Flipkart"
            elif "amazon." in lower_url: site_name = "Amazon"
            elif "bestbuy." in lower_url: site_name = "Best Buy"
            elif "newegg." in lower_url: site_name = "Newegg"
            elif "pcpartpicker." in lower_url: site_name = "PCPartPicker"
            elif "aliexpress." in lower_url: site_name = "AliExpress"
            elif "razer." in lower_url: site_name = "Razer"
            elif "logitech" in lower_url: site_name = "Logitech"
            elif "microcenter." in lower_url: site_name = "Micro Center"
            else:
                try:
                    site_name = urlparse(product_url).netloc.replace("www.", "").split(".")[0].capitalize()
                except Exception:
                    site_name = "Store"

        if custom_name and custom_name.strip():
            card_title = f"🛒  {custom_name.strip()[:100]}"
        elif scraped_title:
            card_title = f"🛒  {scraped_title.strip()[:100]}"
        elif user_note and len(user_note.strip()) <= 100:
            card_title = f"🛒  {user_note.strip()}"
        else:
            card_title = "🛒  Hardware & Gear Recommendation"

        desc_lines = [f"**Shared By:** {author.mention}"]
        if user_note and user_note.strip():
            desc_lines.append(f"\n**Member Review:**\n{user_note.strip()}")
        if scraped_desc and scraped_desc.strip():
            desc_lines.append(f"\n> {scraped_desc.strip()}")
        if product_url and site_name:
            desc_lines.append(f"\n🔗 **[View & Buy on {site_name}]({product_url})**")
        elif product_url:
            desc_lines.append(f"\n🔗 **[View Product]({product_url})**")

        desc_lines.append(f"\n{'━' * 38}")

        embed = discord.Embed(
            title=card_title,
            url=product_url if product_url else None,
            description="\n".join(desc_lines),
            colour=ESTATE_GOLD,
            timestamp=datetime.now(timezone.utc),
        )

        if image_url:
            embed.set_image(url=image_url)

        guild = channel.guild if hasattr(channel, "guild") else None
        embed.set_footer(
            text=f"The Richmen's Estate · {site_name or 'Gear & Shopping Hub'}",
            icon_url=guild.icon.url if (guild and guild.icon) else None,
        )

        shop_view = SetupShoppingView()
        send_kwargs = {"embed": embed, "view": shop_view}
        if file_to_send:
            send_kwargs["file"] = file_to_send

        card_msg = await channel.send(**send_kwargs)
        log.info(f"🛒 Dispatched Gear Card for @{author} ({site_name or 'Gear'}) in #{channel.name}")
        return card_msg

    # ── Slash Commands ────────────────────────────────────────

    @discord.slash_command(
        name="submit-setup",
        description="Submit your Gaming Setup or Potato Rig showcase with specs & photo!",
    )
    async def submit_setup_cmd(
        self,
        ctx: discord.ApplicationContext,
        category: discord.Option(
            str,
            "Choose setup showcase category",
            choices=["Flex / Gaming Setup", "Potato Setup"],
            required=True,
        ),
        image_url: discord.Option(
            str,
            "Direct link to setup photo (or upload photo)",
            required=True,
        ),
    ):
        """Submit a setup showcase with interactive modal form and live preview."""
        cat_name = "Potato Rig" if category == "Potato Setup" else "Gaming Setup"
        modal = SubmitSetupModal(cog=self, category_name=cat_name, image_url=image_url)
        await ctx.send_modal(modal)

    @discord.slash_command(
        name="edit-setup",
        description="Edit hardware specs or description of your published setup showcase.",
    )
    async def edit_setup_cmd(
        self,
        ctx: discord.ApplicationContext,
        message_id: discord.Option(str, "Message ID of your setup post", required=True),
        cpu: discord.Option(str, "New CPU model", required=False, default=None),
        gpu: discord.Option(str, "New GPU model", required=False, default=None),
        ram: discord.Option(str, "New RAM specs", required=False, default=None),
        storage: discord.Option(str, "New Storage drives", required=False, default=None),
        monitor: discord.Option(str, "New Display specs", required=False, default=None),
        description: discord.Option(str, "New description / story", required=False, default=None),
    ):
        """Edit an existing setup post's specs or story."""
        try:
            target_msg_id = int(message_id.strip())
        except ValueError:
            await ctx.respond("❌ Invalid message ID format.", ephemeral=True)
            return

        await ctx.defer(ephemeral=True)

        async with await db.get_session() as session:
            stmt = select(SetupPost).where(SetupPost.message_id == target_msg_id)
            res = await session.execute(stmt)
            post = res.scalar_one_or_none()

            if not post:
                await ctx.respond("❌ Setup post not found in database.", ephemeral=True)
                return

            if post.user_id != ctx.author.id and not check_is_staff(ctx.author):
                await ctx.respond("❌ You can only edit your own setup showcase!", ephemeral=True)
                return

            if cpu is not None: post.cpu = cpu.strip() or None
            if gpu is not None: post.gpu = gpu.strip() or None
            if ram is not None: post.ram = ram.strip() or None
            if storage is not None: post.storage = storage.strip() or None
            if monitor is not None: post.monitor = monitor.strip() or None
            if description is not None: post.description = description.strip() or None

            await session.commit()

            # Re-render published showcase embed
            try:
                ch = ctx.guild.get_channel(post.channel_id) if ctx.guild else None
                if ch:
                    msg = await ch.fetch_message(post.message_id)
                    owner = ctx.guild.get_member(post.user_id) or ctx.author
                    guild_icon = ctx.guild.icon.url if ctx.guild and ctx.guild.icon else None
                    new_embed = render_setup_card_embed(
                        owner=owner,
                        category_name=post.category_name,
                        image_url=post.image_url,
                        description=post.description,
                        cpu=post.cpu,
                        gpu=post.gpu,
                        ram=post.ram,
                        storage=post.storage,
                        monitor=post.monitor,
                        other_specs=post.other_specs,
                        total_votes=post.total_votes,
                        avg_rating=post.avg_rating,
                        guild_icon_url=guild_icon,
                    )
                    await msg.edit(embed=new_embed)
            except Exception as e:
                log.debug(f"Notice updating edited setup embed: {e}")

        await ctx.respond("✅ **Setup showcase updated successfully!**", ephemeral=True)

    @discord.slash_command(
        name="recommend-gear",
        description="Share a hardware or gear recommendation with store link, specs, and review.",
    )
    async def recommend_gear(self, ctx: discord.ApplicationContext):
        await ctx.send_modal(RecommendGearModal(cog=self))

    @discord.slash_command(
        name="gear",
        description="Quick shortcut to recommend hardware, setup gear, or peripherals.",
    )
    async def gear(self, ctx: discord.ApplicationContext):
        await ctx.send_modal(RecommendGearModal(cog=self))

    async def _check_wishlist_channel(self, ctx: discord.ApplicationContext) -> bool:
        if not ctx.guild:
            return True
        ch_id = getattr(config.Channels, "BUTLER_COMMANDS", 0)
        ch_name = ctx.channel.name.lower().replace("・", "-").replace(" ", "-") if hasattr(ctx.channel, "name") else ""
        if (ch_id and ctx.channel.id == ch_id) or any(kw in ch_name for kw in ("bot-commands", "butler-commands", "botcommands", "bot_commands")):
            return True

        bot_ch = None
        if ch_id:
            bot_ch = ctx.guild.get_channel(ch_id)
        if not bot_ch:
            bot_ch = discord.utils.get(ctx.guild.text_channels, name="bot-commands") or discord.utils.get(ctx.guild.text_channels, name="butler-commands")

        mention = bot_ch.mention if bot_ch else "`#bot-commands`"
        await ctx.respond(
            f"🚫 **Command Restricted:** `/wishlist` can only be used in the {mention} channel.",
            ephemeral=True,
        )
        return False

    @discord.slash_command(
        name="wishlist",
        description="View your saved hardware wishlist sent directly to your DMs.",
    )
    async def wishlist_cmd(self, ctx: discord.ApplicationContext):
        if not await self._check_wishlist_channel(ctx):
            return

        await ctx.defer(ephemeral=True)
        async with await db.get_session() as session:
            stmt = select(GearWishlist).where(
                GearWishlist.user_id == ctx.author.id,
            ).order_by(GearWishlist.added_at.desc())
            res = await session.execute(stmt)
            items = res.scalars().all()

        if not items:
            embed = discord.Embed(
                title=f"🔥 Hardware Wishlist — {ctx.author.display_name}",
                description="Your hardware wishlist is currently empty!\n\n💡 *Tip: Click 🔥 Want This on gear cards in `#setup-shopping-list` to save items.*",
                colour=ESTATE_GOLD,
            )
            try:
                await ctx.author.send(embed=embed)
                await ctx.respond("📬 Your hardware wishlist is currently empty! Details sent to your DMs.", ephemeral=True)
            except discord.Forbidden:
                await ctx.respond(embed=embed, ephemeral=True)
            return

        embed = render_wishlist_embed(ctx.author, items)
        view = WishlistRemoveView(items)

        try:
            await ctx.author.send(embed=embed, view=view)
            await ctx.respond("📬 **Sent your hardware wishlist to your DMs!** Check your Direct Messages.", ephemeral=True)
        except discord.Forbidden:
            await ctx.respond(
                embed=embed,
                view=view,
                content="⚠️ *Could not send DM (your Direct Messages may be disabled). Displaying your wishlist here:*",
                ephemeral=True,
            )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or message.guild.id != config.GUILD_ID:
            return

        # ── 1. Setup Advice Helper (#setup-advice) ─────────────
        if message.channel.id == config.Channels.SETUP_ADVICE:
            if not isinstance(message.channel, discord.Thread):
                clean_title = (message.clean_content or "Hardware Advice").replace("\n", " ")[:50]
                thread_name = f"🔴 [HELP] {message.author.display_name}: {clean_title}"
                try:
                    thread = await message.create_thread(
                        name=thread_name[:100],
                        auto_archive_duration=1440,
                    )
                    solved_view = SetupAdviceSolvedView()
                    embed = discord.Embed(
                        title="💡  Setup Advice & Hardware Help Thread",
                        description=(
                            f"**Member:** {message.author.mention}\n"
                            f"**Question:** {message.content[:500]}\n\n"
                            "Community members can reply with recommendations, component links, and troubleshooting advice below!\n\n"
                            "✨ *When your question has been answered, click the button below to mark it as solved.*"
                        ),
                        colour=0xF1C40F,
                        timestamp=datetime.now(timezone.utc),
                    )
                    await thread.send(embed=embed, view=solved_view)
                    log.info(f"💡 Created Setup Advice Help Thread for @{message.author} in #{message.channel.name}")
                except Exception as e:
                    log.debug(f"Notice creating setup advice thread: {e}")
            return

        # ── 2. Setup Shopping & Gear Helper (#setup-shopping-list) ──
        if message.channel.id == config.Channels.SETUP_SHOPPING:
            await asyncio.sleep(2)
            try:
                message = await message.channel.fetch_message(message.id)
            except Exception:
                pass

            urls = re.findall(r'https?://[^\s<>"]+|www\.[^\s<>"]+', message.content)
            has_link = bool(urls)
            has_media = bool(message.attachments)

            if not (has_link or has_media):
                try:
                    await message.delete()
                    notice = await message.channel.send(
                        f"ℹ️  {message.author.mention}, this channel is reserved for **Hardware & Gear Recommendations** with store links or photos.\n"
                        f"💡 *Tip:* Use `/recommend-gear` or `/gear` to share recommendations with your review, or chat in <#{config.Channels.SETUP_CHAT}>!"
                    )
                    await asyncio.sleep(7)
                    await notice.delete()
                except Exception:
                    pass
                return

            primary_url = urls[0] if urls else None
            user_text = message.content
            for u in urls:
                user_text = user_text.replace(u, "").strip()
            user_text = re.sub(r' +', ' ', user_text).strip() or None

            first_attachment = None
            if message.attachments:
                for att in message.attachments:
                    if (att.content_type and att.content_type.startswith("image/")) or any(att.filename.lower().endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".webp", ".gif"]):
                        first_attachment = att
                        break

            try:
                await self.dispatch_gear_card(
                    channel=message.channel,
                    author=message.author,
                    product_url=primary_url,
                    user_note=user_text,
                    attachment=first_attachment,
                    discord_embeds=message.embeds,
                )
                await message.delete()
            except Exception as e:
                log.error(f"Error handling setup shopping message: {e}", exc_info=e)
            return

        # ── 3. Setup Showcase Channels (5 Categories) ─────────
        cfg = self._get_setup_channel_config(message.channel.id)
        if not cfg:
            return

        category_name, category_emoji = cfg

        # 1. Extract image media & read bytes
        image_url = None
        target_att = None
        file_bytes = None

        if message.attachments:
            for att in message.attachments:
                is_media_content = att.content_type and (att.content_type.startswith("image/") or att.content_type.startswith("video/"))
                is_media_ext = any(att.filename.lower().endswith(ext) for ext in [
                    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".bmp", ".mp4", ".mov"
                ])
                if is_media_content or is_media_ext:
                    target_att = att
                    break

        if target_att:
            try:
                file_bytes = await target_att.read()
                image_url = target_att.url
            except Exception as e:
                log.warning(f"Failed to read setup attachment: {e}")
                image_url = target_att.url

        if not image_url and message.content:
            words = message.content.split()
            for w in words:
                if w.startswith("http://") or w.startswith("https://"):
                    if any(w.lower().endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".webp", ".gif"]):
                        image_url = w
                        break

        # 2. Text-only message handling (Polite auto-delete & redirect)
        if not image_url:
            try:
                await message.delete()
                chat_ch_id = config.Channels.SETUP_CHAT or message.channel.id
                advice_ch_id = config.Channels.SETUP_ADVICE or message.channel.id
                await message.channel.send(
                    f"❌ {message.author.mention} Setup showcase channels are reserved for **photos of your setup**!\n"
                    f"• For general gear chat, please use <#{chat_ch_id}>.\n"
                    f"• For hardware advice and upgrade questions, head to <#{advice_ch_id}>.",
                    delete_after=7,
                )
                log.info(f"🧹 Redirected text-only setup message from @{message.author} in #{message.channel.name}")
            except Exception as e:
                log.debug(f"Notice handling text-only setup message: {e}")
            return

        # 3. Create Showcase Card Embed with visual personality
        description_text = message.content.strip() if message.content else "No description provided."
        if target_att and description_text == target_att.url:
            description_text = "No description provided."

        guild_icon = message.guild.icon.url if message.guild.icon else None
        embed = render_setup_card_embed(
            owner=message.author,
            category_name=category_name,
            image_url=image_url,
            description=description_text,
            total_votes=0,
            avg_rating=0.0,
            guild_icon_url=guild_icon,
        )

        # 4. Send showcase card with persistent SetupActionView
        card_msg = await message.channel.send(embed=embed, view=SetupActionView())

        # 5. Create Discussion Thread & permanently store high-res photo
        thread_id = None
        try:
            thread = await card_msg.create_thread(
                name=f"💬 {message.author.display_name}'s {category_name} Discussion",
                auto_archive_duration=1440,
            )
            thread_id = thread.id

            thread_kwargs = {
                "content": (
                    f"💬 **Welcome to the discussion thread for {message.author.mention}'s setup!**\n"
                    f"Feel free to ask about their specs, cable management, lighting, or gear below!\n\n"
                    f"📸 *Full-resolution setup photo:*"
                )
            }
            if file_bytes:
                clean_ext = ".png"
                if target_att and target_att.filename and "." in target_att.filename:
                    ext = target_att.filename.rsplit(".", 1)[-1].lower()
                    if ext in ["png", "jpg", "jpeg", "webp", "gif", "heic", "bmp"]:
                        clean_ext = f".{ext}"
                thread_kwargs["file"] = discord.File(io.BytesIO(file_bytes), filename=f"showcase_{card_msg.id}{clean_ext}")

            thread_msg = await thread.send(**thread_kwargs)

            if thread_msg.attachments:
                permanent_url = thread_msg.attachments[0].url
                embed.set_image(url=permanent_url)
                await card_msg.edit(embed=embed)
                image_url = permanent_url
        except Exception as e:
            log.debug(f"Notice creating setup discussion thread: {e}")

        # 6. Delete raw user upload message
        try:
            await message.delete()
        except Exception:
            pass

        # 7. Save SetupPost record in Database
        final_image_url = (
            card_msg.embeds[0].image.url
            if (card_msg.embeds and card_msg.embeds[0].image)
            else (image_url or "none")
        )
        try:
            async with await db.get_session() as session:
                new_post = SetupPost(
                    guild_id=message.guild.id,
                    channel_id=message.channel.id,
                    message_id=card_msg.id,
                    user_id=message.author.id,
                    category_name=category_name,
                    image_url=final_image_url,
                    description=description_text,
                    total_votes=0,
                    sum_stars=0,
                    avg_rating=0.0,
                    thread_id=thread_id,
                )
                session.add(new_post)
                await session.commit()
                log.info(f"📸 Created {category_name} Showcase Card for @{message.author} in #{message.channel.name}")
        except Exception as e:
            log.error(f"❌ Failed to save setup post to database: {e}", exc_info=e)


def setup(bot: discord.Bot):
    bot.add_cog(SetupsCog(bot))
