# ============================================================
#  THE ARCHITECT BOT — cogs/announcements.py
#  Scheduled announcements — staff schedules an announcement
#  for a future time, bot posts it automatically
# ============================================================

import logging
import asyncio
from datetime import datetime, timezone
import discord
from discord.ext import commands
from utils.checks import is_staff
import config

log = logging.getLogger("architect.announcements")


class AnnouncementsCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # Pending: list of {channel_id, embed, ping, fire_at, task}
        self._scheduled: list[dict] = []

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
        title: discord.Option(str, "Announcement title", required=True),
        message: discord.Option(str, "Announcement body", required=True),
        delay: discord.Option(str, "When to post: 30m, 1h, 2h, 6h, 12h, 24h", required=True),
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

        unit = delay[-1].lower()
        try:
            amount = int(delay[:-1])
        except ValueError:
            await ctx.respond("❌ Invalid format. Use: `30m`, `1h`, `6h`, `24h`", ephemeral=True)
            return

        from datetime import timedelta
        if unit == "m":
            delta = timedelta(minutes=amount)
        elif unit == "h":
            delta = timedelta(hours=amount)
        elif unit == "d":
            delta = timedelta(days=amount)
        else:
            await ctx.respond("❌ Use `m`, `h`, or `d`.", ephemeral=True)
            return

        fire_at  = datetime.now(timezone.utc) + delta
        fire_ts  = int(fire_at.timestamp())

        embed = discord.Embed(
            title=f"📣  {title}",
            description=message,
            colour=0xC9A84C,
            timestamp=fire_at,
        )
        embed.set_footer(
            text=f"Scheduled by {ctx.author.display_name} · The Richmen's",
            icon_url=ctx.author.display_avatar.url if ctx.author.display_avatar else discord.Embed.Empty,
        )

        # Schedule the task
        task = self.bot.loop.create_task(
            self._fire_announcement(target, embed, ping_everyone, delta)
        )

        self._scheduled.append({
            "title": title,
            "channel": target.name,
            "fire_at": fire_ts,
            "task": task,
        })

        await ctx.respond(
            f"✅ Announcement scheduled for <t:{fire_ts}:R> in {target.mention}.",
            ephemeral=True,
        )
        log.info(f"{ctx.author} scheduled announcement '{title}' in {delay}")

    async def _fire_announcement(
        self,
        channel: discord.TextChannel,
        embed: discord.Embed,
        ping: bool,
        delta,
    ) -> None:
        await asyncio.sleep(delta.total_seconds())
        content = None
        if ping:
            pings = []
            if config.Roles.PING_ANNOUNCEMENTS:
                pings.append(f"<@&{config.Roles.PING_ANNOUNCEMENTS}>")
            gentlemen_mention = f"<@&{config.Roles.GENTLEMEN}>" if config.Roles.GENTLEMEN else "@Gentlemen"
            stranger_mention = f"<@&{config.Roles.STRANGER}>" if config.Roles.STRANGER else "@Stranger"
            pings.extend([gentlemen_mention, stranger_mention])
            content = " ".join(pings)
            
        try:
            await channel.send(
                content=content,
                embed=embed,
                allowed_mentions=discord.AllowedMentions(roles=True, users=True, everyone=True)
            )
            log.info(f"Scheduled announcement fired in #{channel.name}")
        except discord.HTTPException as e:
            log.error(f"Failed to fire scheduled announcement: {e}")

    @schedule_group.command(name="list", description="View all pending scheduled announcements. Staff only.")
    @is_staff()
    async def scheduled(self, ctx: discord.ApplicationContext) -> None:
        await ctx.defer(ephemeral=True)

        # Clean up completed tasks
        self._scheduled = [s for s in self._scheduled if not s["task"].done()]

        if not self._scheduled:
            await ctx.respond("No announcements currently scheduled.", ephemeral=True)
            return

        embed = discord.Embed(
            title="📅  Scheduled Announcements",
            colour=0xC9A84C,
        )
        for s in self._scheduled:
            embed.add_field(
                name=s["title"],
                value=f"Channel: #{s['channel']}\nFires: <t:{s['fire_at']}:R>",
                inline=False,
            )
        embed.set_footer(text="The Richmen's · Est. 2024")
        await ctx.respond(embed=embed, ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(AnnouncementsCog(bot))