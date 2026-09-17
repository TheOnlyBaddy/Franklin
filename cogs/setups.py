# ============================================================
#  THE ARCHITECT BOT — cogs/setups.py
#  Setup Showcase & Interactive Rating System
# ============================================================

import logging
from datetime import datetime, timezone
import discord
from discord.ext import commands
from sqlalchemy import select, func, delete

import config
from database import db
from database.models import SetupPost, SetupRating

log = logging.getLogger("architect.setups")

ESTATE_GOLD = 0xC9A84C


# ── Interactive Rating Buttons (1 to 5 Stars) ─────────────────

class SetupRatingButton(discord.ui.Button):
    def __init__(self, stars: int):
        super().__init__(
            label=f"{stars} ★",
            style=discord.ButtonStyle.secondary if stars < 4 else discord.ButtonStyle.primary,
            custom_id=f"fr_setup_rate_{stars}",
        )
        self.stars = stars

    async def callback(self, interaction: discord.Interaction):
        msg_id = interaction.message.id
        voter_id = interaction.user.id

        async with await db.get_session() as session:
            # 1. Fetch post
            stmt = select(SetupPost).where(SetupPost.message_id == msg_id)
            res = await session.execute(stmt)
            post = res.scalar_one_or_none()

            if not post:
                await interaction.response.send_message("❌ Setup record not found in database.", ephemeral=True)
                return

            # 2. Block self-rating
            if post.user_id == voter_id:
                await interaction.response.send_message("❌ You cannot rate your own setup!", ephemeral=True)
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

            # 5. Update card embed in real-time
            embed = interaction.message.embeds[0] if interaction.message.embeds else None
            if embed:
                stars_visual = "⭐" * round(avg_stars) if avg_stars > 0 else "☆"
                rating_str = f"**{avg_stars:.1f} / 5.0** {stars_visual} `({total_count:,} vote{'s' if total_count != 1 else ''})`"

                # Update or add Average Rating field
                field_updated = False
                for i, field in enumerate(embed.fields):
                    if "Rating" in field.name:
                        embed.set_field_at(i, name="⭐ Average Rating", value=rating_str, inline=True)
                        field_updated = True
                        break

                if not field_updated:
                    embed.add_field(name="⭐ Average Rating", value=rating_str, inline=True)

                await interaction.message.edit(embed=embed)

            await interaction.response.send_message(
                f"✅ You rated this setup **{self.stars}/5 stars**!",
                ephemeral=True,
            )


class SetupRatingView(discord.ui.View):
    """Persistent rating view containing 1-5 star buttons."""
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

        from utils.checks import is_staff
        has_staff = is_staff(interaction.user)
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
        await interaction.response.edit_message(view=self)
        await thread.send(embed=embed)


# ── Setup Shopping & Gear Recommendations ─────────────────────

class SetupShoppingRecommendButton(discord.ui.Button):
    def __init__(self, count: int = 0):
        super().__init__(
            label=f"Recommend ({count})" if count else "Recommend",
            style=discord.ButtonStyle.secondary,
            emoji="👍",
            custom_id="setup_shop_recommend_btn",
        )

    async def callback(self, interaction: discord.Interaction):
        label = self.label or ""
        current = 0
        if "(" in label and ")" in label:
            try:
                current = int(label.split("(")[1].split(")")[0])
            except ValueError:
                current = 0

        current += 1
        self.label = f"Recommend ({current})"
        self.style = discord.ButtonStyle.primary
        await interaction.response.edit_message(view=self.view)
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
        label = self.label or ""
        current = 0
        if "(" in label and ")" in label:
            try:
                current = int(label.split("(")[1].split(")")[0])
            except ValueError:
                current = 0

        current += 1
        self.label = f"Want This ({current})"
        self.style = discord.ButtonStyle.primary
        await interaction.response.edit_message(view=self.view)
        await interaction.followup.send("🔥 Added to your hardware wishlist!", ephemeral=True)


class SetupShoppingView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(SetupShoppingRecommendButton())
        self.add_item(SetupShoppingWantButton())


# ── Setup Lounge Cog ──────────────────────────────────────────

class SetupsCog(commands.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        """Register persistent views on startup."""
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

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        """Auto-convert setup photos, advice threads, and shopping recommendations into interactive cards."""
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
            has_link = any(kw in message.content.lower() for kw in ("http://", "https://", "amazon.", "newegg.", "bestbuy.", "pcpartpicker.", "aliexpress.", "microcenter."))
            has_media = bool(message.attachments)

            if has_link or has_media:
                embed = discord.Embed(
                    title="🛒  Hardware & Gear Recommendation",
                    description=f"**Shared By:** {message.author.mention}\n\n{message.content}",
                    colour=ESTATE_GOLD,
                    timestamp=datetime.now(timezone.utc),
                )
                if message.attachments:
                    att = message.attachments[0]
                    if att.content_type and att.content_type.startswith("image/"):
                        embed.set_thumbnail(url=att.url)

                embed.set_footer(
                    text="The Richmen's Estate · Gear & Shopping Hub",
                    icon_url=message.guild.icon.url if message.guild.icon else None,
                )
                shop_view = SetupShoppingView()
                await message.channel.send(embed=embed, view=shop_view)
                try:
                    await message.delete()
                except Exception:
                    pass
                log.info(f"🛒 Formatted Gear & Shopping Card for @{message.author} in #{message.channel.name}")
            return

        # ── 3. Setup Showcase Channels (5 Categories) ─────────
        cfg = self._get_setup_channel_config(message.channel.id)
        if not cfg:
            return

        category_name, category_emoji = cfg

        # 1. Extract image media & download bytes before deleting original message
        image_url = None
        file_to_send = None
        target_att = None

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
                import io
                file_bytes = await target_att.read()
                filename = target_att.filename or "setup.png"
                file_to_send = discord.File(io.BytesIO(file_bytes), filename=filename)
                image_url = f"attachment://{filename}"
            except Exception as e:
                log.warning(f"Failed to read setup attachment: {e}")
                image_url = target_att.url

        # Check for external image URLs in message body if no attachment found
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
                notice = await message.channel.send(
                    f"❌ {message.author.mention} Setup showcase channels are reserved for **photos of your setup**!\n"
                    f"• For general gear chat, please use <#{chat_ch_id}>.\n"
                    f"• For hardware advice and upgrade questions, head to <#{advice_ch_id}>.",
                    delete_after=7,
                )
                log.info(f"🧹 Redirected text-only setup message from @{message.author} in #{message.channel.name}")
            except Exception as e:
                log.debug(f"Notice handling text-only setup message: {e}")
            return

        # 3. Create Showcase Card Embed
        description_text = message.content.strip() if message.content else "No description provided."
        if target_att and description_text == target_att.url:
            description_text = "No description provided."

        embed = discord.Embed(
            title=f"{category_emoji}  {category_name} Showcase",
            description=f"**Owner:** {message.author.mention}\n\n**Details & Specs:**\n{description_text}",
            colour=ESTATE_GOLD,
            timestamp=datetime.now(timezone.utc),
        )
        embed.set_image(url=image_url)
        embed.add_field(name="⭐ Average Rating", value="**0.0 / 5.0** ☆ `(0 votes)`", inline=True)
        embed.set_footer(
            text=f"The Richmen's Estate · {category_name} Showcase",
            icon_url=message.guild.icon.url if message.guild.icon else None,
        )

        # 4. Delete raw user post & send showcase card with re-attached file
        try:
            await message.delete()
        except Exception:
            pass

        if file_to_send:
            card_msg = await message.channel.send(embed=embed, view=SetupRatingView(), file=file_to_send)
        else:
            card_msg = await message.channel.send(embed=embed, view=SetupRatingView())

        # 5. Create Discussion Thread attached to card
        thread_id = None
        try:
            thread = await card_msg.create_thread(
                name=f"💬 {message.author.display_name}'s {category_name} Discussion",
                auto_archive_duration=1440,
            )
            thread_id = thread.id
            await thread.send(
                f"💬 **Welcome to the discussion thread for {message.author.mention}'s setup!**\n"
                f"Feel free to ask about their specs, cable management, lighting, or gear below!"
            )
        except Exception as e:
            log.debug(f"Notice creating setup discussion thread: {e}")

        # 6. Save SetupPost record in Database
        final_image_url = card_msg.embeds[0].image.url if (card_msg.embeds and card_msg.embeds[0].image) else (image_url or "none")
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
