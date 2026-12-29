# ============================================================
#  THE ARCHITECT BOT — cogs/announcements.py
#  Scheduled announcements — staff schedules an announcement
#  for a future time, bot posts it automatically
# ============================================================

import logging
from datetime import datetime, timedelta, timezone
import discord
from discord.ext import commands, tasks
from sqlalchemy import select, update
from database.db import get_session
from database.models import ScheduledAnnouncement
from utils.checks import is_staff
from utils.durations import parse_duration
import config

log = logging.getLogger("architect.announcements")


class AnnouncementsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.post_due.start()

    def cog_unload(self) -> None:
        self.post_due.cancel()

    schedule_group = discord.SlashCommandGroup(
        name="schedule",
        description="Scheduled announcements management. Staff only.",
        default_member_permissions=discord.Permissions(mention_everyone=True),
    )

    @schedule_group.command(name="create", description="Schedule an announcement for a future time. Staff only.")
    @is_staff()
    async def schedule(
        self,
        ctx: discord.ApplicationContext,
        title: discord.Option(str, "Announcement title", required=True, max_length=200),
        message: discord.Option(str, "Announcement body", required=True, max_length=4000),
        delay: discord.Option(str, "When to post: 30m, 1h, 2h, 6h, 12h, 24h", required=True, max_length=16),
        ping_everyone: discord.Option(bool, "Ping Gentlemen and Strangers?", required=False, default=False),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target_ch_id = config.Channels.ANNOUNCEMENTS
        if not target_ch_id:
            await ctx.respond("❌ Announcements channel is not configured in config.", ephemeral=True)
            return

        target = ctx.guild.get_channel(target_ch_id)
        if not target:
            try:
                target = await ctx.guild.fetch_channel(target_ch_id)
            except Exception:
                pass

        if not target:
            await ctx.respond(f"❌ Announcements channel ({target_ch_id}) not found or inaccessible.", ephemeral=True)
            return

        delta = parse_duration(delay, "mhd")
        if not delta:
            await ctx.respond("❌ Invalid time. Use `30m`, `1h`, `6h` or `1d`, up to 365 days.", ephemeral=True)
            return

        fire_at  = datetime.now(timezone.utc) + delta
        fire_ts  = int(fire_at.timestamp())

        # post_due posts it, also after a restart
        async with await get_session() as session:
            session.add(ScheduledAnnouncement(
                guild_id=ctx.guild.id,
                channel_id=target.id,
                title=title,
                message=message,
                ping=ping_everyone,
                author_name=ctx.author.display_name,
                author_icon=ctx.author.display_avatar.url if ctx.author.display_avatar else None,
                fire_at=fire_at.replace(tzinfo=None),
            ))
            await session.commit()

        await ctx.respond(
            f"✅ Announcement scheduled for <t:{fire_ts}:R> in {target.mention}.",
            ephemeral=True,
        )
        log.info(f"  📢  Announcements   : @{ctx.author.name} scheduled announcement '{title}' in {delay}")

    @tasks.loop(seconds=30)
    async def post_due(self) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        try:
            async with await get_session() as session:
                due = (await session.scalars(
                    select(ScheduledAnnouncement).where(ScheduledAnnouncement.status == "PENDING", ScheduledAnnouncement.fire_at <= now)
                )).all()
        except Exception as e:
            log.error(f"  ❌  Announcements   : Could not read the scheduled announcements — {e}")
            return

        for item in due:
            try:
                # Marked first: if saving fails, the same announcement is not posted every 30 seconds.
                late = now - item.fire_at > timedelta(days=1)
                await self._set_status(item.id, "CANCELLED" if late else "SENT")
                if late:
                    log.warning(f"  ⚠️  Announcements   : Scheduled announcement {item.id} is more than a day late (Franklin was off), not posted")
                    continue
                try:
                    await self._post(item)
                except Exception as e:
                    if not (isinstance(e, discord.HTTPException) and e.status < 500):  # a refusal stays a refusal
                        await self._set_status(item.id, "PENDING")
                    raise
            except Exception as e:
                log.error(f"  ❌  Announcements   : Failed to fire scheduled announcement {item.id} — {e}")

    @post_due.before_loop
    async def before_post_due(self) -> None:
        await self.bot.wait_until_ready()

    async def _set_status(self, announcement_id: int, status: str) -> None:
        async with await get_session() as session:
            await session.execute(update(ScheduledAnnouncement).where(ScheduledAnnouncement.id == announcement_id).values(status=status))
            await session.commit()

    async def _post(self, item: ScheduledAnnouncement) -> None:
        channel = self.bot.get_channel(item.channel_id) or await self.bot.fetch_channel(item.channel_id)
        embed = discord.Embed(
            title=f"📣  {item.title}",
            description=item.message,
            colour=0xC9A84C,
            timestamp=item.fire_at.replace(tzinfo=timezone.utc),
        )
        embed.set_footer(
            text=f"Scheduled by {item.author_name} · The Richmen's",
            icon_url=item.author_icon,
        )
        content = None
        if item.ping:
            target_role = config.Roles.PING_ANNOUNCEMENTS or config.Roles.GENTLEMEN
            content = f"<@&{target_role}>" if target_role else "@Announcements"

        await channel.send(
            content=content,
            embed=embed,
            allowed_mentions=discord.AllowedMentions(roles=True, users=True, everyone=True)
        )
        log.info(f"  📢  Announcements   : Scheduled announcement fired in #{channel.name}")

    @schedule_group.command(name="list", description="View all pending scheduled announcements. Staff only.")
    @is_staff()
    async def scheduled(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        async with await get_session() as session:
            pending = (await session.scalars(
                select(ScheduledAnnouncement)
                .where(ScheduledAnnouncement.guild_id == ctx.guild.id, ScheduledAnnouncement.status == "PENDING")
                .order_by(ScheduledAnnouncement.fire_at)
                .limit(25)
            )).all()

        if not pending:
            await ctx.respond("No announcements currently scheduled.", ephemeral=True)
            return

        embed = discord.Embed(
            title="📅  Scheduled Announcements",
            colour=0xC9A84C,
        )
        for item in pending:
            fires = int(item.fire_at.replace(tzinfo=timezone.utc).timestamp())
            embed.add_field(
                name=item.title[:256],
                value=f"Channel: <#{item.channel_id}>\nFires: <t:{fires}:R>",
                inline=False,
            )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(AnnouncementsCog(bot))