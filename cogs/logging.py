# ============================================================
#  THE ARCHITECT BOT — cogs/logging.py
#  Automated event logging for The Richmen's Records Room
#
#  Logs the following events:
#  ── incident-logs ──
#  Message delete, message edit (already in moderation.py)
#
#  ── estate-analytics ──
#  Member join, member leave (already in moderation.py)
#  Server boost / unboost
#
#  ── role-logs ──
#  Role assigned to member
#  Role removed from member
#  Role created
#  Role deleted
#  Role updated (name/colour/permissions)
#
#  ── voice-logs ──
#  Member joins voice channel
#  Member leaves voice channel
#  Member moves between voice channels
#  Member muted / unmuted / deafened / undeafened
#
#  ── invite-logs ──
#  Invite created
#  Invite deleted
#  Invite used (join tracked against known invites)
# ============================================================

import logging
from datetime import datetime

import discord
import config
from config import Channels, Roles
from discord.ext import commands
from utils.embeds import server_log

log = logging.getLogger("architect.logging")

async def post(guild: discord.Guild, attr_or_id, embed: discord.Embed) -> None:
    if not guild or guild.id != config.GUILD_ID:
        return
    channel = None
    if isinstance(attr_or_id, str):
        channel = config.get_log_channel(guild, attr_or_id)
    elif isinstance(attr_or_id, int) and attr_or_id > 0:
        channel = guild.get_channel(attr_or_id)

    if not channel and isinstance(attr_or_id, int):
        channel = config.get_incident_log_channel(guild)

    if channel:
        try:
            await channel.send(embed=embed)
        except discord.HTTPException as e:
            log.error(f"Failed to post log to #{channel.name}: {e}")


# ── Cog ───────────────────────────────────────────────────────

class LoggingCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # Invite cache: {guild_id: {code: uses}}
        self._invite_cache: dict[int, dict[str, int]] = {}

    # ── Cache Invites on Ready ────────────────────────────────

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Cache all invite use counts on startup for join tracking."""
        guild = self.bot.get_guild(config.GUILD_ID)
        if guild:
            try:
                invites = await guild.invites()
                self._invite_cache[guild.id] = {inv.code: inv.uses for inv in invites}
            except discord.Forbidden:
                log.warning(f"Cannot fetch invites for {guild.name} — missing permissions.")
        log.info("Invite cache populated.")

    # ── Role Logs ─────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        """Detect role updates and server boosts."""
        if after.guild.id != config.GUILD_ID:
            return
        # Detect server boosts and unboosts
        await self._check_boost(before, after)

        if before.roles == after.roles:
            return

        before_set = set(before.roles)
        after_set  = set(after.roles)

        added   = after_set - before_set
        removed = before_set - after_set

        for role in added:
            if role.name == "@everyone":
                continue
            embed = server_log(
                "Role Assigned",
                (
                    f"**Member:** {after.mention} (`{after.id}`)\n"
                    f"**Role Added:** {role.mention}\n"
                    f"**Total Roles:** {len(after.roles) - 1}"
                ),
                0x2ECC71,
            )
            await post(after.guild, "ROLE_LOGS", embed)

        for role in removed:
            if role.name == "@everyone":
                continue
            embed = server_log(
                "Role Removed",
                (
                    f"**Member:** {after.mention} (`{after.id}`)\n"
                    f"**Role Removed:** {role.mention}\n"
                    f"**Total Roles:** {len(after.roles) - 1}"
                ),
                0xE74C3C,
            )
            await post(after.guild, "ROLE_LOGS", embed)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        if role.guild.id != config.GUILD_ID:
            return
        embed = server_log(
            "Role Created",
            (
                f"**Role:** {role.mention} (`{role.id}`)\n"
                f"**Colour:** `#{role.colour.value:06X}`\n"
                f"**Mentionable:** {role.mentionable}\n"
                f"**Hoisted:** {role.hoist}"
            ),
            0x2ECC71,
        )
        await post(role.guild, "ROLE_LOGS", embed)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        if role.guild.id != config.GUILD_ID:
            return
        embed = server_log(
            "Role Deleted",
            (
                f"**Role:** {role.name} (`{role.id}`)\n"
                f"**Colour:** `#{role.colour.value:06X}`"
            ),
            0xE74C3C,
        )
        await post(role.guild, "ROLE_LOGS", embed)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role) -> None:
        if after.guild.id != config.GUILD_ID:
            return
        changes = []
        if before.name != after.name:
            changes.append(f"**Name:** `{before.name}` → `{after.name}`")
        if before.colour != after.colour:
            changes.append(f"**Colour:** `#{before.colour.value:06X}` → `#{after.colour.value:06X}`")
        if before.hoist != after.hoist:
            changes.append(f"**Hoisted:** `{before.hoist}` → `{after.hoist}`")
        if before.mentionable != after.mentionable:
            changes.append(f"**Mentionable:** `{before.mentionable}` → `{after.mentionable}`")
        if before.permissions != after.permissions:
            changes.append("**Permissions updated**")

        if not changes:
            return

        embed = server_log(
            "Role Updated",
            f"**Role:** {after.mention}\n\n" + "\n".join(changes),
            0xF39C12,
        )
        await post(after.guild, "ROLE_LOGS", embed)

RADIO_BOT_IDS = {
    1545484643179036723,  # Radio Los Santos
    1545487662281134151,  # West Coast Classics
    1545488172186607656,  # Non-Stop-Pop FM
}

def is_247_radio_bot(member: discord.Member, channel: discord.VoiceChannel = None) -> bool:
    """Check if a member is one of the dedicated 24/7 GTA V radio station bots or in a radio VC."""
    if not member.bot:
        return False

    # 1. Exact Bot IDs
    if member.id in RADIO_BOT_IDS:
        return True

    # 2. Check active RadioStationBot instances
    try:
        from radio.manager import ALL_RADIO_BOTS
        for r_bot in ALL_RADIO_BOTS:
            if r_bot.user and r_bot.user.id == member.id:
                return True
    except Exception:
        pass

    # 3. Check station names & keywords
    try:
        bot_name_clean = member.display_name.lower().replace("-", " ").replace("_", " ")
        bot_username_clean = member.name.lower().replace("-", " ").replace("_", " ")

        for st in getattr(config.RadioStations, "ALL_STATIONS", []):
            st_name_clean = st.get("name", "").lower().replace("-", " ").replace("_", " ")
            if st_name_clean and (st_name_clean in bot_name_clean or st_name_clean in bot_username_clean):
                return True

        radio_keywords = ["radio los santos", "west coast classics", "non stop pop", "pop fm"]
        for kw in radio_keywords:
            if kw in bot_name_clean or kw in bot_username_clean:
                return True
    except Exception:
        pass

    # 4. Check dedicated 24/7 radio VCs
    if channel:
        radio_vcs = {
            getattr(config.Channels, "VC_LOUNGE_BEATS", 0),
            getattr(config.Channels, "VC_DROP_ZONE", 0),
            getattr(config.Channels, "VC_SOLO_BOOTH", 0),
        }
        if channel.id in radio_vcs:
            return True

    return False


    # ── Voice Logs ────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.guild.id != config.GUILD_ID:
            return

        # Skip logging for 24/7 radio station bots to prevent log spam
        if is_247_radio_bot(member, before.channel) or is_247_radio_bot(member, after.channel):
            return

        # Join / Connect
        if before.channel is None and after.channel is not None:
            title = "🤖 Bot Voice Connect" if member.bot else "Voice Join"
            label = "**Bot:**" if member.bot else "**Member:**"
            colour = 0x9B59B6 if member.bot else 0x2ECC71
            embed = server_log(
                title,
                (
                    f"{label} {member.mention} (`{member.id}`)\n"
                    f"**Channel:** {after.channel.name} (<#{after.channel.id}>)"
                ),
                colour,
            )
            await post(member.guild, "VOICE_LOGS", embed)

        # Leave / Disconnect
        elif before.channel is not None and after.channel is None:
            title = "🤖 Bot Voice Disconnect" if member.bot else "Voice Leave"
            label = "**Bot:**" if member.bot else "**Member:**"
            colour = 0xE74C3C
            embed = server_log(
                title,
                (
                    f"{label} {member.mention} (`{member.id}`)\n"
                    f"**Channel:** {before.channel.name} (<#{before.channel.id}>)"
                ),
                colour,
            )
            await post(member.guild, "VOICE_LOGS", embed)

        # Move / Channel Switch
        elif before.channel != after.channel and before.channel and after.channel:
            title = "🤖 Bot Voice Move" if member.bot else "Voice Move"
            label = "**Bot:**" if member.bot else "**Member:**"
            colour = 0x3498DB
            embed = server_log(
                title,
                (
                    f"{label} {member.mention} (`{member.id}`)\n"
                    f"**From:** {before.channel.name} (<#{before.channel.id}>)\n"
                    f"**To:** {after.channel.name} (<#{after.channel.id}>)"
                ),
                colour,
            )
            await post(member.guild, "VOICE_LOGS", embed)

        # Mute / Unmute (Members only to avoid bot audio stream toggle noise)
        elif not member.bot and before.self_mute != after.self_mute:
            state = "Self-Muted" if after.self_mute else "Self-Unmuted"
            embed = server_log(
                state,
                f"**Member:** {member.mention}\n**Channel:** {after.channel.name if after.channel else 'N/A'}",
                0xF39C12,
            )
            await post(member.guild, "VOICE_LOGS", embed)

        # Server mute
        elif not member.bot and before.mute != after.mute:
            state = "Server Muted" if after.mute else "Server Unmuted"
            embed = server_log(
                state,
                f"**Member:** {member.mention}\n**Channel:** {after.channel.name if after.channel else 'N/A'}",
                0xF39C12,
            )
            await post(member.guild, "VOICE_LOGS", embed)

        # Deafen
        elif not member.bot and before.self_deaf != after.self_deaf:
            state = "Self-Deafened" if after.self_deaf else "Self-Undeafened"
            embed = server_log(
                state,
                f"**Member:** {member.mention}\n**Channel:** {after.channel.name if after.channel else 'N/A'}",
                0xF39C12,
            )
            await post(member.guild, "VOICE_LOGS", embed)

    # ── Invite Logs ───────────────────────────────────────────

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite) -> None:
        if not invite.guild or invite.guild.id != config.GUILD_ID:
            return
        # Update cache
        cache = self._invite_cache.setdefault(invite.guild.id, {})
        cache[invite.code] = invite.uses or 0

        expires = (
            f"<t:{int(invite.expires_at.timestamp())}:R>"
            if invite.expires_at else "Never"
        )
        embed = server_log(
            "Invite Created",
            (
                f"**Code:** `{invite.code}`\n"
                f"**Created By:** {invite.inviter.mention if invite.inviter else 'Unknown'}\n"
                f"**Channel:** {invite.channel.mention if invite.channel else 'Unknown'}\n"
                f"**Max Uses:** {invite.max_uses or 'Unlimited'}\n"
                f"**Expires:** {expires}"
            ),
            0x2ECC71,
        )
        await post(invite.guild, "INVITE_LOGS", embed)

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite) -> None:
        if not invite.guild or invite.guild.id != config.GUILD_ID:
            return
        cache = self._invite_cache.get(invite.guild.id, {})
        cache.pop(invite.code, None)

        embed = server_log(
            "Invite Deleted",
            (
                f"**Code:** `{invite.code}`\n"
                f"**Channel:** {invite.channel.mention if invite.channel else 'Unknown'}"
            ),
            0xE74C3C,
        )
        await post(invite.guild, "INVITE_LOGS", embed)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        """
        Detect which invite was used when a member joins
        by comparing current invite uses against the cache.
        """
        if member.guild.id != config.GUILD_ID:
            return
        guild = member.guild
        try:
            current_invites = await guild.invites()
        except discord.Forbidden:
            return

        cache = self._invite_cache.get(guild.id, {})
        used_invite = None

        for invite in current_invites:
            cached_uses = cache.get(invite.code, 0)
            if invite.uses > cached_uses:
                used_invite = invite
                cache[invite.code] = invite.uses
                break

        self._invite_cache[guild.id] = {inv.code: inv.uses for inv in current_invites}

        if used_invite:
            embed = server_log(
                "Invite Used",
                (
                    f"**New Member:** {member.mention} (`{member.id}`)\n"
                    f"**Invite Code:** `{used_invite.code}`\n"
                    f"**Invite By:** {used_invite.inviter.mention if used_invite.inviter else 'Unknown'}\n"
                    f"**Total Uses:** {used_invite.uses}"
                ),
                0x3498DB,
            )
            await post(guild, "INVITE_LOGS", embed)

    # ── Boost Logs ────────────────────────────────────────────

    async def _check_boost(self, before: discord.Member, after: discord.Member) -> None:
        # Detect boost
        if before.premium_since is None and after.premium_since is not None:
            # 1. Log to analytics
            embed = server_log(
                "Server Boosted ✨",
                (
                    f"**Member:** {after.mention} (`{after.id}`)\n"
                    f"**Total Boosts:** {after.guild.premium_subscription_count}\n"
                    f"**Boost Level:** {after.guild.premium_tier}"
                ),
                0xFF73FA,
            )
            await post(after.guild, "ESTATE_ANALYTICS", embed)

            # Auto-assign the custom Patron role if configured!
            patron_role = after.guild.get_role(Roles.PATRON)
            if patron_role:
                try:
                    await after.add_roles(patron_role, reason="Automated: Member boosted the server, auto-assigning Patron role")
                    log.info(f"Auto-assigned custom Patron role to booster {after}")
                except discord.Forbidden:
                    log.error(f"Missing permissions to auto-assign custom Patron role to {after}")

            # 2. Post dynamic, gorgeous praise and thank you in #🚀・server-boosts!
            boost_channel = None
            for ch in after.guild.text_channels:
                clean_ch_name = "".join(c for c in ch.name if c.isalnum() or c in ("-", "_")).lower()
                if "server-boost" in clean_ch_name or "serverboost" in clean_ch_name:
                    boost_channel = ch
                    break

            if boost_channel:
                congrats = discord.Embed(
                    title="✨  𝐍𝐄𝐖 𝐄𝐒𝐓𝐀𝐓𝐄 𝐈𝐍𝐕𝐄𝐒𝐓𝐎𝐑  ✨",
                    description=(
                        f"**A grand salute to our newest server investor, {after.mention}!**\n\n"
                        f"Thank you so much for boosting **The Richmen's Estate**! Your premium support directs vital power to our visuals, slots, and features, elevating the entire community.\n\n"
                        f"**━━━━━━━━━━━━━━━━━━━━━━**\n"
                        f"💎  **YOUR VALUED PRIVILEGES ARE NOW UNLOCKED:**\n"
                        f"• Gain entry to our exclusive **Vault Chat** and **Inner Sanctum voice channel**.\n"
                        f"• Speed up your ranking with a permanent **2x experience points (XP) multiplier**!\n"
                        f"• Personalize your presence with custom nicknames, hoisted badges, and premium media sharing.\n"
                        f"**━━━━━━━━━━━━━━━━━━━━━━**\n\n"
                        f"*Thank you for keeping this server premier! Wear your golden badge with pride.*"
                    ),
                    colour=0xFF73FA,
                    timestamp=datetime.utcnow(),
                )
                congrats.set_thumbnail(url=after.display_avatar.url if after.display_avatar else "")
                
                gif_url = config.BOOST_PERKS_GIF
                congrats.set_image(url=gif_url)
                congrats.set_footer(text="The Richmen's · Est. 2024")
                
                try:
                    await boost_channel.send(content=f"🚀 {after.mention} has boosted the server! Thank you!", embed=congrats)
                except Exception as e:
                    log.error(f"Failed to send boost congrats message: {e}")

                # 3. Send a gorgeous, luxury-themed DM thank you embed to the booster!
                vault_chat = None
                for ch in after.guild.text_channels:
                    clean_ch_name = "".join(c for c in ch.name if c.isalnum() or c in ("-", "_")).lower()
                    if "vault-chat" in clean_ch_name or "vaultchat" in clean_ch_name:
                        vault_chat = ch
                        break
                        
                vault_voice = None
                for ch in after.guild.voice_channels:
                    clean_ch_name = ch.name.lower()
                    if "inner sanctum" in clean_ch_name or "innersanctum" in clean_ch_name or "inner-sanctum" in clean_ch_name:
                        vault_voice = ch
                        break
                        
                vault_chat_mention = vault_chat.mention if vault_chat else "`#💎・vault-chat`"
                vault_voice_mention = vault_voice.mention if vault_voice else "`💎 The Inner Sanctum`"

                try:
                    dm_embed = discord.Embed(
                        title="💎  𝐀𝐒𝐂𝐄𝐍𝐒𝐈𝐎𝐍 𝐓𝐎 𝐄𝐋𝐈𝐓𝐄 𝐂𝐈𝐓𝐈𝐙𝐄𝐍𝐒𝐇𝐈𝐏  💎",
                        description=(
                            f"Congratulations **{after.display_name}**,\n\n"
                            f"We are deeply honored by your decision to boost **The Richmen's Estate**. Your investment directly supports our operations and keeps our sanctuary premier.\n\n"
                            f"**━━━━━━━━━━━━━━━━━━━━━━**\n"
                            f"👑  **YOUR VALUED PRIVILEGES ARE NOW UNLOCKED:**\n\n"
                            f"🏆  **Ⅰ. The Booster Emblem:** Gold hoisted directory listing.\n"
                            f"🔑  **Ⅱ. Vault Chat Access:** Click here to enter: {vault_chat_mention}.\n"
                            f"🔊  **Ⅲ. Inner Sanctum Voice Suite:** Click here to join: {vault_voice_mention}.\n"
                            f"🎭  **Ⅳ. Profile Personalization:** Custom nickname & external emojis.\n"
                            f"🖼️  **Ⅴ. Bespoke Media Rights:** Rich attachments & link embeds.\n"
                            f"🎟️  **Ⅵ. Vault Giveaways:** Automatic entry to VIP-only raffles.\n"
                            f"📈  **Ⅶ. 2x XP Multiplier:** Speed up progression & rank badges.\n"
                            f"🚀  **Ⅷ. Hall of Celebration:** Listed in public honor {boost_channel.mention}.\n\n"
                            f"**━━━━━━━━━━━━━━━━━━━━━━**\n\n"
                            f"*Thank you for your generous support of The Estate. We hope you enjoy your premium standing across our lounges.*"
                        ),
                        colour=0xFF73FA,
                        timestamp=datetime.utcnow(),
                    )
                    dm_embed.set_thumbnail(url=after.guild.icon.url if after.guild.icon else "")
                    
                    dm_gif = config.BOOST_PERKS_GIF
                    dm_embed.set_image(url=dm_gif)
                    dm_embed.set_footer(text="The Richmen's · Est. 2024")
                    
                    await after.send(embed=dm_embed)
                    log.info(f"Successfully sent booster thank you DM to {after}")
                except discord.Forbidden:
                    log.warning(f"Could not send booster thank you DM to {after} — DMs disabled.")
                except Exception as e:
                    log.error(f"Error sending booster thank you DM to {after}: {e}")

        # Detect unboost
        elif before.premium_since is not None and after.premium_since is None:
            embed = server_log(
                "Boost Removed",
                (
                    f"**Member:** {after.mention} (`{after.id}`)\n"
                    f"**Total Boosts:** {after.guild.premium_subscription_count}\n"
                    f"**Boost Level:** {after.guild.premium_tier}"
                ),
                0xF39C12,
            )
            await post(after.guild, "ESTATE_ANALYTICS", embed)

            # Auto-remove the custom Patron role if configured!
            patron_role = after.guild.get_role(Roles.PATRON)
            if patron_role and patron_role in after.roles:
                try:
                    await after.remove_roles(patron_role, reason="Automated: Member stopped boosting, auto-removing Patron role")
                    log.info(f"Auto-removed custom Patron role from {after} due to unboost")
                except discord.Forbidden:
                    log.error(f"Missing permissions to auto-remove custom Patron role from {after}")


def setup(bot: discord.Bot):
    bot.add_cog(LoggingCog(bot))