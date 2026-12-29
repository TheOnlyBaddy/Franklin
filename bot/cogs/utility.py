# ============================================================
#  THE ARCHITECT BOT — cogs/utility.py
#  Member and staff utility commands
#
#  /suggest   — Members submit suggestions to a staff channel
#  /poll      — Staff creates a poll with reactions
#  /reminder  — Members set personal reminders
# ============================================================

import logging
import re
import asyncio
from datetime import datetime, timedelta, timezone

import discord
from utils import errors
from config import Channels, Roles
from discord.ext import commands, tasks
from sqlalchemy import select, update
from database.db import get_session
from database.models import MemberXP, SquadRequestData, UserQuest, UserReminder
from cogs.streaks import today_in_india
from utils.checks import is_staff, is_moderator
from utils.durations import parse_duration

log = logging.getLogger("architect.utility")

def resolve_game_ping_role(guild: discord.Guild | None, game_name: str) -> str:
    """Find specific game notification role ping or fallback to @Gamer / @Gamers."""
    if not guild:
        return f"**@{game_name}**"

    clean_game = game_name.lower()
    target_role = None

    # Check known config roles
    if "gta" in clean_game or "grand theft auto" in clean_game:
        r_id = getattr(Roles, "GTA", 0)
        if r_id: target_role = guild.get_role(r_id)
    elif "valorant" in clean_game or "valo" in clean_game:
        r_id = getattr(Roles, "VALORANT", 0)
        if r_id: target_role = guild.get_role(r_id)
    elif "minecraft" in clean_game:
        r_id = getattr(Roles, "MINECRAFT", 0)
        if r_id: target_role = guild.get_role(r_id)
    elif "duty" in clean_game or "cod" in clean_game or "warzone" in clean_game:
        r_id = getattr(Roles, "COD", 0)
        if r_id: target_role = guild.get_role(r_id)
    elif "apex" in clean_game:
        r_id = getattr(Roles, "APEX", 0)
        if r_id: target_role = guild.get_role(r_id)
    elif "counter" in clean_game or "cs" in clean_game:
        r_id = getattr(Roles, "CS", 0)
        if r_id: target_role = guild.get_role(r_id)
    elif "fortnite" in clean_game:
        r_id = getattr(Roles, "FORTNITE", 0)
        if r_id: target_role = guild.get_role(r_id)
    elif "rocket" in clean_game or "league" in clean_game:
        r_id = getattr(Roles, "ROCKET_LEAGUE", 0)
        if r_id: target_role = guild.get_role(r_id)
    elif "overwatch" in clean_game:
        r_id = getattr(Roles, "OVERWATCH", 0)
        if r_id: target_role = guild.get_role(r_id)

    # Search roles in guild by name if not resolved by ID
    if not target_role:
        for r in guild.roles:
            r_clean = r.name.lower()
            if clean_game in r_clean or any(w in r_clean for w in clean_game.split() if len(w) > 2):
                target_role = r
                break

    # Fallback to general GAMER role
    if not target_role:
        gamer_id = getattr(Roles, "GAMER", 0)
        if gamer_id:
            target_role = guild.get_role(gamer_id)
        if not target_role:
            target_role = discord.utils.get(guild.roles, name="Gamer") or discord.utils.get(guild.roles, name="Gamers")

    return target_role.mention if target_role else f"**@{game_name}**"


class SquadConfig:
    def __init__(self, host: discord.Member):
        self.host = host
        self.game_name = "Valorant"
        self.custom_game = ""
        self.party_size = 4
        self.tagged_members: list[discord.Member] = []
        self.note = "Looking for squad members!"

    @property
    def effective_game(self) -> str:
        if self.game_name == "Other / Custom Game" and self.custom_game:
            return self.custom_game.strip()
        return self.game_name


class SquadDetailsModal(discord.ui.Modal):
    def __init__(self, config: SquadConfig, parent_view: "SquadSetupView"):
        super().__init__(title="Edit Squad Details & Custom Title")
        self.config = config
        self.parent_view = parent_view

        self.add_item(
            discord.ui.InputText(
                label="Custom Game Title (Optional)",
                placeholder="Required if 'Other / Custom Game' is selected",
                value=self.config.custom_game,
                required=False,
                max_length=100,
            )
        )
        self.add_item(
            discord.ui.InputText(
                label="Squad Note / Activity Details",
                placeholder="e.g. Competitive Ranked, need 2 players with mic!",
                value=self.config.note,
                style=discord.InputTextStyle.long,
                required=False,
                max_length=500,
            )
        )

    async def callback(self, interaction: discord.Interaction):
        custom_input = self.children[0].value.strip() if self.children[0].value else ""
        note_input = self.children[1].value.strip() if self.children[1].value else "Looking for squad members!"

        self.config.custom_game = custom_input
        self.config.note = note_input

        selected_game = self.config.effective_game
        role_ping = resolve_game_ping_role(interaction.guild, selected_game)
        tagged_pings = " ".join([m.mention for m in self.config.tagged_members])
        party_size = self.config.party_size
        note_text = self.config.note
        host = self.config.host

        initial_member_ids = [host.id]
        for m in self.config.tagged_members:
            if m.id not in initial_member_ids:
                initial_member_ids.append(m.id)

        initial_lines = [
            f"{idx}. <@{uid}>" + (" *(Host)*" if uid == host.id else "")
            for idx, uid in enumerate(initial_member_ids, 1)
        ]
        initial_list_str = "\n".join(initial_lines)

        embed = discord.Embed(
            title=f"🎮  Squad Request — {selected_game}",
            description=(
                f"**Host:** {host.mention}\n"
                f"**Game:** `{selected_game}`\n"
                f"**Party Size:** `{len(initial_member_ids)} / {party_size}` Players\n\n"
                f"👥 **Current Teammates:**\n{initial_list_str}\n\n"
                f"📝 **Details:** {note_text}\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "Click the button below to join the squad!"
            ),
            colour=0x3498DB,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Squad Finder")
        if host.display_avatar:
            embed.set_thumbnail(url=host.display_avatar.url)

        class JoinSquadView(discord.ui.View):
            def __init__(self, host_id: int, initial_ids: list[int]):
                super().__init__(timeout=86400)
                self.host_id = host_id
                self.members = list(initial_ids)
                if len(self.members) >= party_size:
                    for item in self.children:
                        if isinstance(item, discord.ui.Button):
                            item.disabled = True
                            item.label = "Squad Full"

            @discord.ui.button(label="Join Squad", style=discord.ButtonStyle.success, emoji="🎮")
            async def join_callback(self, button: discord.ui.Button, btn_interaction: discord.Interaction):
                if btn_interaction.user.id in self.members:
                    await btn_interaction.response.send_message("✅ You are already in this squad!", ephemeral=True)
                    return
                if len(self.members) >= party_size:
                    await btn_interaction.response.send_message("❌ Squad is already full!", ephemeral=True)
                    return

                self.members.append(btn_interaction.user.id)
                is_full = len(self.members) >= party_size
                if is_full:
                    button.disabled = True
                    button.label = "Squad Full"
                    footer_note = "🔥 **Squad is now FULL!**"
                else:
                    footer_note = "Click the button below to join the squad!"

                member_lines = [
                    f"{idx}. <@{uid}>" + (" *(Host)*" if uid == self.host_id else "")
                    for idx, uid in enumerate(self.members, 1)
                ]
                member_list_str = "\n".join(member_lines)
                embed.description = (
                    f"**Host:** <@{self.host_id}>\n"
                    f"**Game:** `{selected_game}`\n"
                    f"**Party Size:** `{len(self.members)} / {party_size}` Players\n\n"
                    f"👥 **Current Teammates:**\n{member_list_str}\n\n"
                    f"📝 **Details:** {note_text}\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"{footer_note}"
                )

                await btn_interaction.message.edit(embed=embed, view=self)
                await btn_interaction.response.send_message(f"🎉 You joined <@{self.host_id}>'s **{selected_game}** squad!", ephemeral=True)

                # Update DB record
                try:
                    import json

                    async with await get_session() as session:
                        res = await session.execute(
                            select(SquadRequestData).where(SquadRequestData.message_id == btn_interaction.message.id)
                        )
                        squad_rec = res.scalar_one_or_none()
                        if squad_rec:
                            squad_rec.member_ids_json = json.dumps(self.members)
                            if is_full and squad_rec.status == "OPEN":
                                squad_rec.status = "FULL"
                            await session.commit()
                except Exception as e:
                    log.error(f"  ❌  Squad DB      : Could not update squad #{btn_interaction.message.id} in DB — {e}")

                # Send DM notification to the Host
                try:
                    host_user = btn_interaction.guild.get_member(self.host_id) if btn_interaction.guild else None
                    if not host_user:
                        host_user = await btn_interaction.client.fetch_user(self.host_id)
                    if host_user and host_user.id != btn_interaction.user.id:
                        dm_embed = discord.Embed(
                            title="🎮  New Squad Member Joined!",
                            description=(
                                f"**{btn_interaction.user.mention}** (**@{btn_interaction.user.name}**) joined your **{selected_game}** squad!\n\n"
                                f"**Current Party:** `{len(self.members)} / {party_size}` Players\n"
                                f"**Channel:** {btn_interaction.channel.mention}"
                            ),
                            colour=0x2ECC71,
                            timestamp=datetime.utcnow(),
                        )
                        if btn_interaction.user.display_avatar:
                            dm_embed.set_thumbnail(url=btn_interaction.user.display_avatar.url)
                        dm_embed.set_footer(text="The Richmen's Estate · Squad Finder")
                        await host_user.send(embed=dm_embed)
                except Exception as e:
                    log.warning(f"  ⚠️  Squad DM      : Could not send join DM to host {self.host_id} — {e}")

        view = JoinSquadView(host_id=host.id, initial_ids=initial_member_ids)
        if tagged_pings:
            content_msg = f"🎮 {role_ping} — {host.mention} is forming a **{selected_game}** squad! (Inviting: {tagged_pings})"
        else:
            content_msg = f"🎮 {role_ping} — {host.mention} is forming a **{selected_game}** squad!"

        # Send public LFG card into the channel
        lfg_msg = await interaction.channel.send(
            content=content_msg,
            embed=embed,
            view=view,
            allowed_mentions=discord.AllowedMentions(roles=True, users=True, everyone=False),
        )

        # Save Squad Request to DB
        try:
            import json

            async with await get_session() as session:
                new_squad_rec = SquadRequestData(
                    guild_id=interaction.guild.id if interaction.guild else 0,
                    channel_id=interaction.channel.id,
                    message_id=lfg_msg.id,
                    host_id=host.id,
                    game_name=selected_game,
                    party_size=party_size,
                    details=note_text,
                    status="FULL" if len(initial_member_ids) >= party_size else "OPEN",
                    member_ids_json=json.dumps(initial_member_ids),
                )
                session.add(new_squad_rec)
                await session.commit()
                log.info(f"  🎮  Squad DB      : Saved squad request #{lfg_msg.id} for {selected_game} by @{host.name}")
        except Exception as e:
            log.error(f"  ❌  Squad DB      : Could not save squad #{lfg_msg.id} to DB — {e}")

        # Update control center message
        success_embed = discord.Embed(
            title="🚀  Squad Request Launched!",
            description=f"Your **{selected_game}** squad request has been published in {interaction.channel.mention}!",
            colour=0x2ECC71,
        )
        await interaction.response.edit_message(content=None, embed=success_embed, view=None)
        self.parent_view.stop()


class SquadSetupView(discord.ui.View):
    """🎮 SQUAD CONTROL CENTER — Interactive setup panel with live preview, UserSelect, and direct launch."""

    GAME_OPTIONS = [
        ("Valorant", "🎯", "Tactical 5v5 shooter"),
        ("Grand Theft Auto (GTA V)", "🚗", "Heists & open world action"),
        ("Call of Duty (COD)", "🔫", "Warzone & Multiplayer"),
        ("Minecraft", "⛏️", "Survival & SMP gaming"),
        ("Apex Legends", "🏆", "Battle royale trios/duos"),
        ("Counter-Strike (CS2)", "💣", "Competitive 5v5 FPS"),
        ("Rocket League", "🏎️", "3v3 soccer with cars"),
        ("Overwatch 2", "🛡️", "Hero shooter 5v5"),
        ("Fortnite", "🪂", "Battle royale squads"),
        ("Other / Custom Game", "🎮", "Specify custom game title"),
    ]

    def __init__(self, host: discord.Member):
        super().__init__(timeout=900)
        self.config = SquadConfig(host=host)

        # Row 0: Game Dropdown
        game_select_options = [
            discord.SelectOption(
                label=name,
                value=name,
                emoji=emoji,
                description=desc,
                default=(name == self.config.game_name),
            )
            for name, emoji, desc in self.GAME_OPTIONS
        ]
        self.game_select = discord.ui.Select(
            placeholder="🎮 Select Game Title...",
            min_values=1,
            max_values=1,
            options=game_select_options,
            row=0,
        )
        self.game_select.callback = self._on_game_select
        self.add_item(self.game_select)

        # Row 1: Teammate UserSelect (Native typable/searchable member select)
        self.user_select = discord.ui.UserSelect(
            placeholder="👥 Select / Tag Teammates (Type to search members)",
            min_values=0,
            max_values=10,
            row=1,
        )
        self.user_select.callback = self._on_user_select
        self.add_item(self.user_select)

        # Row 2: Party Size Stepper
        self.btn_minus = discord.ui.Button(label="➖", style=discord.ButtonStyle.secondary, row=2)
        self.btn_minus.callback = self._on_btn_minus
        self.add_item(self.btn_minus)

        self.btn_party_display = discord.ui.Button(
            label=f"Party Size: {self.config.party_size}",
            style=discord.ButtonStyle.secondary,
            disabled=True,
            row=2,
        )
        self.add_item(self.btn_party_display)

        self.btn_plus = discord.ui.Button(label="➕", style=discord.ButtonStyle.secondary, row=2)
        self.btn_plus.callback = self._on_btn_plus
        self.add_item(self.btn_plus)

        # Row 3: Launch Squad Request (Opens SquadDetailsModal)
        self.btn_launch = discord.ui.Button(
            label="Launch Squad Request",
            emoji="🚀",
            style=discord.ButtonStyle.success,
            row=3,
        )
        self.btn_launch.callback = self._on_btn_launch
        self.add_item(self.btn_launch)

    def build_preview_response(self, guild: discord.Guild | None) -> tuple[str, discord.Embed]:
        selected_game = self.config.effective_game
        role_ping = resolve_game_ping_role(guild, selected_game)
        tagged_pings = " ".join([m.mention for m in self.config.tagged_members])

        header_text = (
            "🎮 **SQUAD CONTROL CENTER**\n"
            "*Configure your LFG squad invitation before posting*\n\n"
            f"**Selected Game:** `{selected_game}`\n"
            f"**Target Role Ping:** {role_ping}\n"
            f"**Tagged Teammates:** {tagged_pings if tagged_pings else 'None'}"
        )

        all_initial = [self.config.host] + [m for m in self.config.tagged_members if m.id != self.config.host.id]
        preview_lines = [
            f"{idx}. {m.mention}" + (" *(Host)*" if m.id == self.config.host.id else "")
            for idx, m in enumerate(all_initial, 1)
        ]
        preview_list_str = "\n".join(preview_lines)

        embed = discord.Embed(
            title=f"🎮  Squad Request — {selected_game}",
            description=(
                f"**Host:** {self.config.host.mention}\n"
                f"**Game:** `{selected_game}`\n"
                f"**Party Size:** `{len(all_initial)} / {self.config.party_size}` Players\n\n"
                f"👥 **Current Teammates:**\n{preview_list_str}\n\n"
                f"📝 **Details:** {self.config.note}\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "Click the button below to join the squad!"
            ),
            colour=0x3498DB,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Squad Finder (Live Preview)")
        if self.config.host.display_avatar:
            embed.set_thumbnail(url=self.config.host.display_avatar.url)

        return header_text, embed

    async def update_preview(self, interaction: discord.Interaction):
        self.btn_party_display.label = f"Party Size: {self.config.party_size}"
        for opt in self.game_select.options:
            opt.default = (opt.value == self.config.game_name)

        text, embed = self.build_preview_response(interaction.guild)
        if interaction.response.is_done():
            await interaction.followup.edit_message(message_id=interaction.message.id, content=text, embed=embed, view=self)
        else:
            await interaction.response.edit_message(content=text, embed=embed, view=self)

    async def _on_game_select(self, interaction: discord.Interaction):
        if self.game_select.values:
            self.config.game_name = self.game_select.values[0]
        await self.update_preview(interaction)

    async def _on_user_select(self, interaction: discord.Interaction):
        selected_users = self.user_select.values
        self.config.tagged_members = [u for u in selected_users if isinstance(u, discord.Member)]
        await self.update_preview(interaction)

    async def _on_btn_minus(self, interaction: discord.Interaction):
        if self.config.party_size > 2:
            self.config.party_size -= 1
        await self.update_preview(interaction)

    async def _on_btn_plus(self, interaction: discord.Interaction):
        if self.config.party_size < 20:
            self.config.party_size += 1
        await self.update_preview(interaction)

    async def _on_btn_launch(self, interaction: discord.Interaction):
        await interaction.response.send_modal(SquadDetailsModal(self.config, self))


class UtilityCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self._claim_lock = asyncio.Lock()  # two quick presses must not both count
        self.expire_squads.start()
        self.send_reminders.start()

    def cog_unload(self):
        self.expire_squads.cancel()
        self.send_reminders.cancel()

    # ── Squad records ─────────────────────────────────────────

    async def _cancel_squads(self, which: str, *conditions) -> None:
        try:
            async with await get_session() as session:
                await session.execute(update(SquadRequestData).where(*conditions).values(status="CANCELLED"))
                await session.commit()
        except Exception as e:
            log.error(f"  ❌  Squad DB      : Could not cancel {which} — {e}")

    @tasks.loop(minutes=15)
    async def expire_squads(self):
        """The Join button works for 24 hours, so an older open squad is over."""
        day_ago = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24)
        await self._cancel_squads("old squads", SquadRequestData.status == "OPEN", SquadRequestData.created_at < day_ago)

    @expire_squads.before_loop
    async def before_expire_squads(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        await self._cancel_squads(f"squad #{payload.message_id}", SquadRequestData.message_id == payload.message_id)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent) -> None:
        await self._cancel_squads(f"squads {payload.message_ids}", SquadRequestData.message_id.in_(payload.message_ids))

    # ── /suggest ──────────────────────────────────────────────

    @discord.slash_command(name="suggest", description="Submit a suggestion to the server staff.")
    async def suggest(
        self,
        ctx: discord.ApplicationContext,
        suggestion: discord.Option(str, "Your suggestion", required=True, max_length=2000),
    ) -> None:
        await ctx.defer(ephemeral=True)

        embed = discord.Embed(
            title="💡  New Suggestion",
            description=suggestion,
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text=f"Submitted by {ctx.author.display_name} ({ctx.author.id})")

        channel = ctx.guild.get_channel(Channels.SUGGESTIONS)
        msg_id = None
        if channel:
            msg = await channel.send(embed=embed)
            await msg.add_reaction("👍")
            await msg.add_reaction("👎")
            msg_id = msg.id

        # Save Suggestion to DB
        try:
            from database.db import get_session
            from database.models import ServerSuggestion

            async with await get_session() as session:
                sug_rec = ServerSuggestion(
                    guild_id=ctx.guild.id if ctx.guild else 0,
                    channel_id=channel.id if channel else 0,
                    message_id=msg_id,
                    user_id=ctx.author.id,
                    suggestion_text=suggestion,
                    status="PENDING",
                )
                session.add(sug_rec)
                await session.commit()
        except Exception as e:
            log.warning(f"  ⚠️  Suggest DB    : Could not save suggestion to DB — {e}")

        await ctx.respond("✅ Your suggestion has been submitted. Thank you!", ephemeral=True)
        log.info(f"{ctx.author} submitted a suggestion")

    # ── /poll ─────────────────────────────────────────────────

    @discord.slash_command(
        name="poll",
        description="Create a poll with reactions. Moderator only.",
        default_member_permissions=discord.Permissions(manage_messages=True),
    )
    @is_moderator()
    async def poll(
        self,
        ctx: discord.ApplicationContext,
        question: discord.Option(str, "The poll question", required=True, max_length=250),
        option1: discord.Option(str, "Option 1", required=True, max_length=200),
        option2: discord.Option(str, "Option 2", required=True, max_length=200),
        option3: discord.Option(str, "Option 3 (optional)", required=False, default=None, max_length=200),
        option4: discord.Option(str, "Option 4 (optional)", required=False, default=None, max_length=200),
    ) -> None:
        await ctx.defer(ephemeral=False)

        options = [option1, option2]
        if option3:
            options.append(option3)
        if option4:
            options.append(option4)

        number_emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣"]

        embed = discord.Embed(
            title=f"📊  {question}",
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        description_lines = []
        for i, option in enumerate(options):
            description_lines.append(f"{number_emojis[i]}  {option}")

        embed.description = "\n\n".join(description_lines)
        embed.set_footer(text=f"Poll by {ctx.author.display_name} · The Richmen's")

        await ctx.respond(embed=embed)
        real_msg = await ctx.interaction.original_response()

        for i in range(len(options)):
            await real_msg.add_reaction(number_emojis[i])

        # Save Poll to DB
        try:
            from database.db import get_session
            from database.models import ServerPoll
            import json

            async with await get_session() as session:
                poll_rec = ServerPoll(
                    guild_id=ctx.guild.id if ctx.guild else 0,
                    channel_id=real_msg.channel.id,
                    message_id=real_msg.id,
                    author_id=ctx.author.id,
                    question=question,
                    options_json=json.dumps(options),
                )
                session.add(poll_rec)
                await session.commit()
        except Exception as e:
            log.warning(f"  ⚠️  Poll DB       : Could not save poll to DB — {e}")

        log.info(f"{ctx.author} created a poll")

    # ── /reminder ─────────────────────────────────────────────

    @discord.slash_command(name="reminder", description="Set a personal reminder. The bot will DM you.")
    async def reminder(
        self,
        ctx: discord.ApplicationContext,
        duration: discord.Option(str, "When to remind you: 10m, 1h, 2h, 1d", required=True, max_length=16),
        message: discord.Option(str, "What to remind you about", required=True, max_length=1500),
    ) -> None:
        await ctx.defer(ephemeral=True)

        delta = parse_duration(duration, "mhd", timedelta(days=7))
        if not delta:
            await ctx.respond("❌ Invalid time. Use `10m`, `1h`, `2h` or `1d`, up to 7 days.", ephemeral=True)
            return

        remind_at = datetime.utcnow() + delta

        # Save Reminder to DB
        rem_id = None
        try:
            async with await get_session() as session:
                rem_rec = UserReminder(
                    guild_id=ctx.guild.id if ctx.guild else 0,
                    user_id=ctx.author.id,
                    message=message,
                    remind_at=remind_at,
                    status="PENDING",
                )
                session.add(rem_rec)
                await session.commit()
                rem_id = rem_rec.id
        except Exception as e:
            log.warning(f"  ⚠️  Reminder DB   : Could not save reminder to DB — {e}")

        await ctx.respond(
            f"✅ Reminder set! I'll DM you in **{duration}** about:\n> {message}",
            ephemeral=True,
        )

        # send_reminders sends it, also after a restart. Only one that could not be saved waits in memory.
        if rem_id is None:
            self.bot.loop.create_task(self._send_unsaved_reminder(ctx.author, delta, message, remind_at))
        log.info(f"Reminder set for {ctx.author} in {duration}")

    async def _send_reminder(self, user: discord.User, message: str, remind_at: datetime) -> None:
        embed = discord.Embed(
            title="⏰  Reminder — The Richmen's",
            description=f"You asked me to remind you about:\n\n> {message}",
            colour=0xC9A84C,
            timestamp=remind_at.replace(tzinfo=timezone.utc),
        )
        embed.set_footer(text="The Richmen's · Est. 2024")

        try:
            await user.send(embed=embed)
            log.info(f"Sent reminder to {user}")
        except discord.Forbidden:
            log.info(f"Could not DM reminder to {user} — DMs disabled")

    async def _send_unsaved_reminder(self, user: discord.User, delta: timedelta, message: str, remind_at: datetime) -> None:
        await asyncio.sleep(delta.total_seconds())
        try:
            await self._send_reminder(user, message, remind_at)
        except Exception as e:
            log.error(f"Could not send a reminder to {user}: {e}")

    @tasks.loop(seconds=30)
    async def send_reminders(self) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        try:
            async with await get_session() as session:
                due = (await session.scalars(
                    select(UserReminder).where(UserReminder.status == "PENDING", UserReminder.remind_at <= now)
                )).all()
        except Exception as e:
            log.error(f"Could not read the reminders: {e}")
            return

        for reminder in due:
            try:
                # Marked first: if saving fails, nobody gets the same reminder every 30 seconds.
                # More than a day late (Franklin was off) is no use any more.
                late = now - reminder.remind_at > timedelta(days=1)
                await self._set_reminder(reminder.id, "CANCELLED" if late else "SENT")
                if late:
                    continue
                try:
                    user = self.bot.get_user(reminder.user_id) or await self.bot.fetch_user(reminder.user_id)
                    await self._send_reminder(user, reminder.message, reminder.remind_at)
                except discord.NotFound:
                    log.info(f"Reminder {reminder.id} was not sent, the user no longer exists")
                except Exception as e:
                    if not (isinstance(e, discord.HTTPException) and e.status < 500):  # a refusal stays a refusal
                        await self._set_reminder(reminder.id, "PENDING")
                    raise
            except Exception as e:
                log.error(f"Reminder {reminder.id} failed: {e}")

    @send_reminders.before_loop
    async def before_send_reminders(self) -> None:
        await self.bot.wait_until_ready()

    async def _set_reminder(self, reminder_id: int, status: str) -> None:
        async with await get_session() as session:
            await session.execute(update(UserReminder).where(UserReminder.id == reminder_id).values(status=status))
            await session.commit()

    # ── /embed ────────────────────────────────────────────────

    @discord.slash_command(
        name="embed",
        description="Build and post a custom embed. Staff only.",
        default_member_permissions=discord.Permissions(manage_messages=True),
    )
    @is_staff()
    async def embed(
        self,
        ctx: discord.ApplicationContext,
        title: discord.Option(str, "Embed title", required=True, max_length=200),
        description: discord.Option(str, "Embed description", required=True, max_length=4000),
        colour: discord.Option(str, "Hex colour e.g. C9A84C", required=False, default="C9A84C", max_length=16),
        image_url: discord.Option(str, "Image URL (optional)", required=False, default=None, max_length=500),
        channel: discord.Option(discord.TextChannel, "Channel to post in (default: current)", required=False, default=None),
    ) -> None:
        await ctx.defer(ephemeral=True)

        target = channel or ctx.channel

        try:
            colour_int = int(colour.strip("#"), 16)
        except ValueError:
            colour_int = 0xC9A84C

        e = discord.Embed(title=title, description=description, colour=colour_int)
        e.set_footer(text="The Richmen's · Est. 2024")
        if image_url:
            if not re.fullmatch(r"https?://[^\s/]+\S*", image_url):
                await ctx.respond("❌ The picture must be a web address that starts with `https://`.", ephemeral=True)
                return
            e.set_image(url=image_url)

        try:
            await target.send(embed=e)
            await ctx.respond(f"✅ Embed posted to {target.mention}.", ephemeral=True)
        except discord.Forbidden as err:
            await ctx.respond(errors.report(f"Command Failed  : /embed could not post in #{target.name}", err).text, ephemeral=True)

    # ── /dm ───────────────────────────────────────────────────

    @discord.slash_command(
        name="dm",
        description="Send an official DM to a member from the bot. Staff only.",
        default_member_permissions=discord.Permissions(moderate_members=True),
    )
    @is_staff()
    async def dm(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member to DM", required=True),
        message: discord.Option(str, "Message to send", required=True, max_length=4000),
    ) -> None:
        await ctx.defer(ephemeral=True)

        embed = discord.Embed(
            title="📬  Message from The Richmen's Staff",
            description=message,
            colour=0xC9A84C,
        )
        embed.set_footer(text="The Richmen's · Est. 2024")

        try:
            await member.send(embed=embed)
            await ctx.respond(f"✅ DM sent to **{member.display_name}**.", ephemeral=True)
            log.info(f"{ctx.author} sent official DM to {member}")
        except discord.Forbidden as e:
            await ctx.respond(errors.report(f"Command Failed  : /dm could not reach {member}", e).text, ephemeral=True)

    # ── /pfp & /avatar ────────────────────────────────────────

    @discord.slash_command(
        name="pfp",
        description="Display a member's profile picture / avatar.",
    )
    async def pfp(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member whose PFP to view (default: yourself)", required=False, default=None),
    ) -> None:
        """Display high-resolution profile picture for a member."""
        await ctx.defer(ephemeral=False)

        target = member or ctx.author

        if not target.display_avatar:
            await ctx.respond("❌ Member does not have an avatar.", ephemeral=True)
            return

        avatar_url = target.display_avatar.with_size(1024).url

        embed = discord.Embed(
            title=f"🖼️  {target.display_name}'s Profile Picture",
            colour=0xC9A84C,
        )
        embed.set_image(url=avatar_url)

        png_url = target.display_avatar.with_format("png").with_size(1024).url
        jpg_url = target.display_avatar.with_format("jpeg").with_size(1024).url
        webp_url = target.display_avatar.with_format("webp").with_size(1024).url

        format_links = f"[PNG]({png_url}) • [JPG]({jpg_url}) • [WEBP]({webp_url})"
        if target.display_avatar.is_animated():
            gif_url = target.display_avatar.with_format("gif").with_size(1024).url
            format_links += f" • [GIF]({gif_url})"

        embed.description = f"**Download Formats:** {format_links}"
        embed.set_footer(text="The Richmen's Estate · Utility Core")

        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Open High-Res PFP", url=avatar_url, emoji="🖼️"))

        await ctx.respond(embed=embed, view=view)

    @discord.slash_command(
        name="avatar",
        description="Display a member's profile picture / avatar.",
    )
    async def avatar(
        self,
        ctx: discord.ApplicationContext,
        member: discord.Option(discord.Member, "Member whose avatar to view (default: yourself)", required=False, default=None),
    ) -> None:
        """Alias for /pfp command."""
        await self.pfp(ctx, member)


    # ── /squad ────────────────────────────────────────────────

    @discord.slash_command(
        name="squad",
        description="Launch LFG Squad Creation control panel to recruit teammates.",
    )
    async def squad_cmd(self, ctx: discord.ApplicationContext) -> None:
        """Open the interactive LFG Squad Setup Control Center."""
        view = SquadSetupView(host=ctx.author)
        header_text, embed = view.build_preview_response(ctx.guild)
        await ctx.respond(content=header_text, embed=embed, view=view, ephemeral=True)

    # ── /stage & /qna ─────────────────────────────────────────

    @discord.slash_command(
        name="stage",
        description="Announce or host a Live Stage broadcast event.",
    )
    async def stage_cmd(
        self,
        ctx: discord.ApplicationContext,
        topic: discord.Option(str, "Live Stage event topic or title", required=True, max_length=100),
        details: discord.Option(str, "Event description or schedule info", required=False, default="Join our live stage session!", max_length=900),
    ) -> None:
        """Post a Live Stage Announcement card."""
        await ctx.defer(ephemeral=False)

        embed = discord.Embed(
            title=f"🎙️  Live Stage — {topic}",
            description=(
                f"**Host:** {ctx.author.mention}\n"
                f"**Topic:** {topic}\n\n"
                f"📢 **Details:** {details}\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "Tune into the stage channel or raise your hand to participate!"
            ),
            colour=0xE74C3C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Stage Center")
        if ctx.guild and ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)

        await ctx.respond(embed=embed)

    @discord.slash_command(
        name="qna",
        description="Submit a question for Live Stage Q&A sessions.",
    )
    async def qna_cmd(
        self,
        ctx: discord.ApplicationContext,
        question: discord.Option(str, "Your question for the speaker/host", required=True, max_length=1000),
    ) -> None:
        """Submit a Q&A question card."""
        await ctx.defer(ephemeral=False)

        embed = discord.Embed(
            title="❓  Stage Q&A Question",
            description=f"**Speaker/Host Question from {ctx.author.mention}:**\n\n> {question}",
            colour=0x9B59B6,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Live Q&A")
        await ctx.respond(embed=embed)

    # ── /heist, /quests, /claim ────────────────────────────────

    @discord.slash_command(
        name="heist",
        description="Initiate a Syndicate Heist minigame event with fellow members!",
    )
    async def heist_cmd(
        self,
        ctx: discord.ApplicationContext,
        target: discord.Option(str, "Heist target location", required=False, default="Estate High Vault", max_length=100),
    ) -> None:
        """Start a Syndicate Heist minigame event."""
        await ctx.defer(ephemeral=False)

        embed = discord.Embed(
            title=f"🕵️  Syndicate Heist — {target}",
            description=(
                f"**Mastermind:** {ctx.author.mention}\n"
                f"**Target:** `{target}`\n"
                "**Estimated Payout:** `30 - 150 XP`\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "Click **💰 Join Crew** to participate in the raid!"
            ),
            colour=0xF1C40F,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Syndicate Operations")

        class HeistCrewView(discord.ui.View):
            def __init__(self, leader_id: int):
                super().__init__(timeout=300)
                self.leader_id = leader_id
                self.crew = [leader_id]

            @discord.ui.button(label="Join Crew 💰", style=discord.ButtonStyle.primary)
            async def join_heist(self, button: discord.ui.Button, interaction: discord.Interaction):
                if interaction.user.id in self.crew:
                    await interaction.response.send_message("✅ You are already in the heist crew!", ephemeral=True)
                    return
                self.crew.append(interaction.user.id)
                mentions = ", ".join([f"<@{uid}>" for uid in self.crew])
                embed.description = (
                    f"**Mastermind:** <@{self.leader_id}>\n"
                    f"**Target:** `{target}`\n"
                    f"**Crew Size:** `{len(self.crew)} Members`\n\n"
                    f"👥 **Heist Crew:** {mentions}\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Raid initiating..."
                )
                await interaction.message.edit(embed=embed, view=self)
                await interaction.response.send_message(f"💰 Joined the heist crew for `{target}`!", ephemeral=True)

        view = HeistCrewView(leader_id=ctx.author.id)
        await ctx.respond(content="🚨 **HEIST ALERT** 🚨", embed=embed, view=view)

    @discord.slash_command(
        name="quests",
        description="View active daily & weekly Syndicate Quests & bounties.",
    )
    async def quests_cmd(
        self,
        ctx: discord.ApplicationContext,
    ) -> None:
        """Display active Syndicate Quests."""
        await ctx.defer(ephemeral=True)

        embed = discord.Embed(
            title="📜  Active Syndicate Quests & Bounties",
            description=(
                "Complete daily and weekly quests to earn XP and rank up in The Richmen's Estate!\n\n"
                "**1. 💬 Estate Talker** — Send 25 chat messages in `#lounge` (`+15 XP`)\n"
                "**2. 🛒 Gear Connoisseur** — Post or recommend a gear pick using `/gear` (`+30 XP`)\n"
                "**3. 🎵 High Fidelity** — Listen to Franklin Records radio station for 15 minutes (`+20 XP`)\n"
                "**4. 🎮 Squad Leader** — Form a squad using `/squad` (`+25 XP`)\n\n"
                "💡 *Tip: Use `/claim` daily to collect your activity bonus!*"
            ),
            colour=0x2ECC71,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Quest Board")
        await ctx.respond(embed=embed, ephemeral=True)

    @discord.slash_command(
        name="claim",
        description="Claim your daily Syndicate quest activity reward.",
    )
    async def claim_cmd(
        self,
        ctx: discord.ApplicationContext,
    ) -> None:
        """Claim daily activity reward."""
        await ctx.defer(ephemeral=True)

        # Award XP in DB
        reward_xp = 25
        today = today_in_india().isoformat()
        try:
            async with self._claim_lock, await get_session() as session:
                last_claim = await session.scalar(
                    select(UserQuest).where(
                        UserQuest.guild_id == ctx.guild.id,
                        UserQuest.user_id == ctx.author.id,
                        UserQuest.quest_key == "daily_claim",
                    )
                )
                if last_claim and last_claim.date_key == today:
                    await ctx.respond(
                        "❌ You have already claimed today's reward. You can claim again after midnight, India time.",
                        ephemeral=True,
                    )
                    return
                if last_claim:
                    last_claim.date_key = today
                else:
                    session.add(UserQuest(
                        guild_id=ctx.guild.id, user_id=ctx.author.id, quest_key="daily_claim", title="Daily claim",
                        progress=1, target=1, completed=True, claimed=True, date_key=today,
                    ))

                stmt = select(MemberXP).where(MemberXP.guild_id == ctx.guild.id, MemberXP.user_id == ctx.author.id)
                res = await session.execute(stmt)
                record = res.scalar_one_or_none()
                if not record:
                    record = MemberXP(guild_id=ctx.guild.id, user_id=ctx.author.id, total_xp=reward_xp, last_xp_at=datetime.utcnow())
                    session.add(record)
                else:
                    record.total_xp += reward_xp
                await session.commit()
        except Exception as e:
            problem = errors.report(f"Command Failed  : /claim could not save the reward of user {ctx.author.id}", e)
            await ctx.respond(problem.text, ephemeral=True)
            return

        embed = discord.Embed(
            title="🎁  Daily Syndicate Reward Claimed",
            description=(
                f"Congratulations {ctx.author.mention}!\n\n"
                f"You have claimed your daily Estate Activity Reward:\n"
                f"✨ **+{reward_xp} XP**\n"
                "🔥 **Streak Maintained!**\n\n"
                "Check back tomorrow for your next claim!"
            ),
            colour=0xC9A84C,
            timestamp=datetime.utcnow(),
        )
        embed.set_footer(text="The Richmen's Estate · Rewards Center")
        await ctx.respond(embed=embed, ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(UtilityCog(bot))