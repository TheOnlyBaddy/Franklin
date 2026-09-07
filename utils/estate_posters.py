# ============================================================
#  THE ARCHITECT BOT — utils/estate_posters.py
#  Luxury embed builders and dispatchers for the 5 channels
#  in the 🏛️ THE ESTATE category:
#    1. 👏・grand-entrance
#    2. 📜・the-constitution
#    3. 📣・announcement
#    4. 📰・estate-news
#    5. 🗺️・estate-guide
# ============================================================

import logging
import asyncio
import aiohttp
import discord
import config

log = logging.getLogger("architect.estate_posters")


async def post_constitution_embeds(target: discord.abc.Messageable) -> None:
    """Send the full Constitution & Rules embeds with luxury banners to the target channel."""
    if config.RULES_TOP_GIF:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=config.RULES_TOP_GIF)
        await target.send(embed=top_embed)

    embed = discord.Embed(
        title="📜  THE SUPREME CONSTITUTION — ESTATE LEGAL CODEX",
        description=(
            "Welcome to **The Richmen's Estate**. Our community operates under an unyielding standard "
            "of class, mutual respect, and luxury. By entering and residing within the estate, you formally "
            "pledge to honor and uphold these foundational bylaws.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    rules = [
        ("💎  ARTICLE I — UNCOMPROMISING RESPECT", "Treat every gentleman and lady with dignity. Harassment, discrimination, hate speech, toxic behavior, and targeted abuse of any kind will not be tolerated under any circumstance."),
        ("🔇  ARTICLE II — CHAT HYGIENE & ANTI-SPAM", "Maintain refined conversation. Do not flood chat with repetitive messages, excessive emojis, ASCII copypastas, wall-of-text spam, or unsolicited mass mentions."),
        ("🔞  ARTICLE III — CLEAN SOPHISTICATION (NO NSFW)", "The Estate maintains a clean, sophisticated environment. Sharing explicit, graphic, sexually suggestive, or adult content of any form is strictly forbidden across all channels and profiles."),
        ("📢  ARTICLE IV — ZERO UNLICENSED ADVERTISING", "No advertising of external servers, social media platforms, products, or commercial ventures without formal written decree from Estate Command."),
        ("🏷️  ARTICLE V — WING DISCIPLINE & ORGANIZATION", "Keep the Estate organized. Ensure your messages, media, and bot queries are executed strictly within their designated channels and category wings."),
        ("🎭  ARTICLE VI — AUTHENTICITY & ANTI-IMPERSONATION", "Do not assume the identity of staff members, fellow residents, bots, or public figures. Authenticity and personal honor are required here."),
        ("🌐  ARTICLE VII — PRIMARY LANGUAGE STANDARDS", "All communication within public estate lounges and game floors must be in English to ensure seamless community moderation and universal understanding."),
        ("📜  ARTICLE VIII — LEGAL COMPLIANCE & ToS", "All residents must adhere strictly to the Discord Terms of Service and Community Guidelines at all times. Sharing pirated media, malware, or dox threats leads to instant banishment."),
        ("⚖️  ARTICLE IX — STAFF ARBITRATION & JURISDICTION", "Staff decisions are authoritative and final. Any formal appeals or grievances must be submitted respectfully through the official Concierge ticket desk (#open-a-request)."),
        ("🔒  ARTICLE X — VOICE SUITE INTEGRITY", "Maintain clean microphone etiquette in voice lounges. Soundboard abuse, screaming, voice changers, unauthorized recording, and audio disruption are strictly prohibited."),
    ]
    for name, value in rules:
        embed.add_field(name=name, value=value, inline=False)
    embed.add_field(
        name="━━━━━━━━━━━━━━━━━━━━━━",
        value="📜 *Ignorance of the laws is no excuse. Your presence in the server constitutes full agreement to these terms.*",
        inline=False,
    )
    embed.set_footer(text="The Richmen's Estate · Supreme Legal Codex")
    await target.send(embed=embed)

    if config.RULES_MIDDLE_GIF:
        middle_embed = discord.Embed(colour=0xC9A84C)
        middle_embed.set_image(url=config.RULES_MIDDLE_GIF)
        await target.send(embed=middle_embed)

    judicial_embed = discord.Embed(
        title="⚖️  JUDICIAL PROTOCOL & ENFORCEMENT ESCALATION",
        description=(
            "The Estate Administration enforces a structured disciplinary escalation matrix to preserve decorum, "
            "security, and community harmony across all wings:\n\n"
            "**━━━━━━━━━━━━━━━━━━━━━━**"
        ),
        colour=0xC9A84C,
    )
    judicial_embed.add_field(
        name="⚠️  STRIKE 1 — FORMAL WARNING",
        value="A formal disciplinary warning is logged in the permanent audit ledger and delivered via luxury private dispatch. Serves as an official advisory notice.",
        inline=False,
    )
    judicial_embed.add_field(
        name="🔇  STRIKE 2 — 1-HOUR TIMEOUT",
        value="Second infraction warrants an immediate 1-hour voice and chat timeout across all estate wings to restore calm.",
        inline=False,
    )
    judicial_embed.add_field(
        name="⏳  STRIKE 3 — 24-HOUR SOLITARY TIMEOUT",
        value="Repeated misconduct results in a full 24-hour timeout. The member is stripped of all communication rights across the estate.",
        inline=False,
    )
    judicial_embed.add_field(
        name="👢  STRIKE 4 — ESTATE EXPULSION (KICK)",
        value="Severe non-compliance results in removal from the server. The individual may re-enter only by re-authenticating through the verification gate.",
        inline=False,
    )
    judicial_embed.add_field(
        name="🔨  STRIKE 5 — PERMANENT BANISHMENT (BAN)",
        value="Final disciplinary decree. Permanent ban with comprehensive message purge. Irreversible except via executive decree from The Godfather.",
        inline=False,
    )
    judicial_embed.add_field(
        name="━━━━━━━━━━━━━━━━━━━━━━",
        value="🏛️ *Estate Staff reserve the authority to escalate directly to higher penalties for egregious infractions (e.g. raiding, slurs, doxxing, malware).* \n\n*For private appeals, submit an official ticket in #open-a-request.*",
        inline=False,
    )
    judicial_embed.set_footer(text="The Richmen's Estate · Disciplinary Matrix")
    await target.send(embed=judicial_embed)

    if config.RULES_BOTTOM_GIF:
        bottom_embed = discord.Embed(colour=0xC9A84C)
        bottom_embed.set_image(url=config.RULES_BOTTOM_GIF)
        await target.send(embed=bottom_embed)


async def post_grand_entrance_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the luxury Grand Entrance welcome & reception card to the target channel."""
    guild_id = guild.id

    def get_link(ch_id: int | None, fallback_name: str) -> str:
        if ch_id:
            ch = guild.get_channel(ch_id)
            if ch:
                return f"{ch.mention} (`#{ch.name}`)"
            return f"<#{ch_id}>"
        return f"`#{fallback_name}`"

    rules_link = get_link(config.Channels.CONSTITUTION, "the-constitution")
    verify_link = get_link(config.Channels.VERIFY, "verify")
    roles_link = get_link(config.Channels.CLAIM_STATUS, "claim-your-status")
    guide_link = get_link(config.Channels.ESTATE_GUIDE, "estate-guide")
    lounge_link = get_link(config.Channels.LOUNGE, "the-lounge")

    if config.WELCOME_GIF or config.RULES_TOP_GIF:
        banner = discord.Embed(colour=0xC9A84C)
        banner.set_image(url=config.WELCOME_GIF or config.RULES_TOP_GIF)
        await target.send(embed=banner)

    embed = discord.Embed(
        title="🏛️  THE GRAND ENTRANCE — ESTATE FOYER & RECEPTION",
        description=(
            "Welcome to **The Richmen's Estate** — a premier luxury sanctuary custom-crafted "
            "for high-tier gamers, streamers, PC hardware architects, and digital creators.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **THE ARRIVAL FOYER**\n"
            "You stand in the primary reception gates of the Estate. Every newcomer crossing "
            "our perimeter is formally recorded, announced, and welcomed into the realm right here.\n\n"
            "📜  **ONBOARDING CHECKLIST FOR RESIDENTS:**\n"
            f"• **1. Review The Law:** Consult our decorum bylaws and legal code in {rules_link}\n"
            f"• **2. Authenticate Residency:** Unlock full access to our main halls in {verify_link}\n"
            f"• **3. Claim Citizen Badges:** Personalize gaming titles, platforms, and tags in {roles_link}\n"
            f"• **4. Master Navigation:** Read the comprehensive directory & compass in {guide_link}\n"
            f"• **5. Greet The Citizens:** Step inside {lounge_link} to meet fellow residents!\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔗  **Permanent Server Invite:** {config.SERVER_INVITE}\n\n"
            "👑  *From Stranger to King — your ascension across the empire begins here.*"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Formal Reception", icon_url=guild.icon.url if guild.icon else None)
    await target.send(embed=embed)


async def post_announcements_bulletin(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the official Estate Announcement transmission card to the target channel."""
    guild_id = guild.id

    def get_link(ch_id: int | None, fallback_name: str) -> str:
        if ch_id:
            ch = guild.get_channel(ch_id)
            if ch:
                return f"{ch.mention} (`#{ch.name}`)"
            return f"<#{ch_id}>"
        return f"`#{fallback_name}`"

    roles_link = get_link(config.Channels.CLAIM_STATUS, "claim-your-status")

    embed = discord.Embed(
        title="📣  EXECUTIVE BULLETINS & IMPERIAL DISPATCHES",
        description=(
            "*The official broadcast feed, dispatches, and transmission center of The Richmen's Estate.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **EXECUTIVE BULLETINS & DIRECT DISPATCHES**\n"
            "This channel is reserved exclusively for formal decrees, infrastructure upgrades, "
            "championship tournament schedules, and seasonal initiatives directly from **The Godfather** "
            "and **Estate Command**.\n\n"
            "📢  **DISPATCH SCOPE & TRANSMISSIONS:**\n"
            "• **🏛️ Governance Decrees:** New bot architectures, server expansions, and constitutional updates.\n"
            "• **🏆 Championships & Arena Events:** Official tournament schedules, brackets, and prize pool distributions.\n"
            "• **🎁 Imperial Giveaways:** Server-wide Nitro raffles, hardware drops, and verified game key draws.\n"
            "• **👑 Staff Appointments & Honors:** Administrative promotions, staff announcements, and citizen milestones.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "🔔  **NOTIFICATION PREFERENCE:**\n"
            f"Make sure to claim the **Empire Announcements** ping role in {roles_link} to ensure you never miss critical updates!\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "🏛️  *Stay tuned to this frequency for the latest news from Estate Command.*"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Executive Communications", icon_url=guild.icon.url if guild.icon else None)
    await target.send(embed=embed)


async def post_estate_news_bulletin(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the official Estate Gazette & News Chronicle card to the target channel."""
    guild_id = guild.id

    def get_link(ch_id: int | None, fallback_name: str) -> str:
        if ch_id:
            ch = guild.get_channel(ch_id)
            if ch:
                return f"{ch.mention} (`#{ch.name}`)"
            return f"<#{ch_id}>"
        return f"`#{fallback_name}`"

    spotlight_mention = get_link(config.Channels.SPOTLIGHT, "spotlight-info")
    battlestations_mention = get_link(config.Channels.BATTLESTATION_SETUPS, "battlestation-setups")

    embed = discord.Embed(
        title="📰  THE ESTATE GAZETTE & MONTHLY CHRONICLE",
        description=(
            "*The official community publication, milestone ledger, and live chronicle of The Richmen's Estate.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **THE LIVING CHRONICLE**\n"
            "Welcome to **The Estate Gazette**. Here we chronicle the most noteworthy milestones, "
            "community achievements, and happenings across every corridor of our luxury community.\n\n"
            "🗞️  **REGULAR CHRONICLE FEATURES:**\n"
            "• 🏆 **Estate Milestones:** Server booster achievements, citizenship growth records, and community celebrations.\n"
            "• 🎮 **Gaming Floor Recaps:** Competitive match highlights, GTA heist crew standings, and Valorant leaderboards.\n"
            f"• 🖥️ **Setup Showcases:** Spotlighting the weekly Setup Champion chosen from {battlestations_mention}.\n"
            f"• 🌟 **Creator Highlights:** Special milestones, viral drops, and featured videos from our resident creators in {spotlight_mention}.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📜  *Published by The Estate Editorial Board · Check back regularly for community editions!*"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Editorial Press", icon_url=guild.icon.url if guild.icon else None)
    await target.send(embed=embed)



async def post_estate_guide_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the official master Estate Directory & Compass to #estate-guide, pointing directly to all category guides."""
    guild_id = guild.id

    defaults = {
        "constitution": config.Channels.CONSTITUTION,
        "verify": config.Channels.VERIFY,
        "claim-status": config.Channels.CLAIM_STATUS,
        "vault-perks": config.Channels.VAULT_PERKS,
        "the-playbook": config.Channels.MUSIC_COMMANDS_INFO,
        "the-briefing": config.Channels.GAME_BRIEFING,
        "house-rules": config.Channels.ARCADE_HOUSE_RULES,
        "setup-directory": config.Channels.SETUP_LOUNGE_INFO,
        "competition-handbook": config.Channels.COMPETITION_HANDBOOK,
        "spotlight-info": config.Channels.SPOTLIGHT,
        "broadcast-alerts": config.Channels.BROADCAST_ALERTS,
        "giveaway-info": config.Channels.GIVEAWAY_INFO,
        "butler-commands": config.Channels.BUTLER_COMMANDS,
        "rank-board": config.Channels.RANK_BOARD,
        "faq": config.Channels.FAQ,
        "support": config.Channels.SUPPORT,
        "welcome": config.Channels.GRAND_ENTRANCE,
        "guide": config.Channels.ESTATE_GUIDE,
    }

    def get_link(key: str) -> str:
        ch_id = defaults.get(key)
        if ch_id:
            ch = guild.get_channel(ch_id)
            if ch:
                return f"{ch.mention} (`#{ch.name}`)"
            return f"<#{ch_id}>"
        for channel in guild.text_channels:
            clean_name = channel.name.lower().replace("-", "").replace("_", "")
            clean_key = key.lower().replace("-", "").replace("_", "")
            if clean_key in clean_name:
                return f"{channel.mention} (`#{channel.name}`)"
        return f"`#{key}`"

    embeds = []

    # 1. Master Compass Header Card
    header_embed = discord.Embed(
        title="🏰  THE RICHMEN'S ESTATE — MASTER COMPASS & DIRECTORY",
        description=(
            "Welcome to **The Richmen's Estate**, the premier luxury-grade sanctuary engineered exclusively for "
            "high-tier gamers, hardware architects, content creators, and streamers.\n\n"
            "⚜️  **THE ESTATE ARCHITECTURE**\n"
            "Our community operates on a standard of visual excellence, clean organization, and high-status camaraderie. "
            "To prevent clutter and maintain pristine decorum, **every category wing across the Estate is governed by its own official Guide & Codex channel**.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "🧭 *Use this Master Compass to navigate through the Estate wings. Click on any category guide below for complete room protocols, command manuals, and guidelines.*"
        ),
        colour=0xC9A84C,
    )
    if config.RULES_TOP_GIF:
        header_embed.set_image(url=config.RULES_TOP_GIF)
    if guild.icon:
        header_embed.set_thumbnail(url=guild.icon.url)
    header_embed.set_footer(text="The Richmen's Estate · Master Navigation Hub", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(header_embed)

    # 2. Executive Gateways & Identity Card
    gateways_embed = discord.Embed(
        title="🏛️  EXECUTIVE GATEWAYS, IDENTITY & SANCTUM",
        description=(
            "*The foundational wings governing server entry, citizen credentials, and patron privileges:*\n\n"
            f"📜 **The Estate Bylaws & Decorum** ➔ {get_link('constitution')}\n"
            "• **The Supreme Constitution.** Master legal codex, zero-tolerance anti-toxicity charter, hygiene policies, and staff enforcement mandates. All citizens are bound by this code.\n\n"
            f"🔐 **Identity Gateways & Registries** ➔ {get_link('verify')} & {get_link('claim-status')}\n"
            "• **Verification & Role Registry.** Cross the automated security gate to unlock the estate halls, then visit the registry to select your gaming titles, platform tags, geographical regions, and notification pings.\n\n"
            f"💎 **The Booster Sanctum & VIP Perks** ➔ {get_link('vault-perks')}\n"
            "• **The Patron Benefits Codex.** Dedicated catalog for server boosters and investors. Details **2x XP multipliers**, custom hoisted roles, 384kbps lossless voice lounges, and private salon access in `#vault-chat`."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        gateways_embed.set_thumbnail(url=guild.icon.url)
    gateways_embed.set_footer(text="The Richmen's Estate · Gateways & Identity", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(gateways_embed)

    # 3. Social Commons & Entertainment Wings
    social_embed = discord.Embed(
        title="🥂  SOCIAL COMMONS, CASINO & PRIZES",
        description=(
            "*The premier gathering corridors for conversation, minigames, and luxury giveaways:*\n\n"
            f"🤖 **Social Parlor & Ascension** ➔ {get_link('butler-commands')} & {get_link('rank-board')}\n"
            "• **The Butler's Quarters & Leaderboard.** Run all bot commands, queries, and minigames in Butler Commands to keep general lounges clean. Monitor the real-time server ascension leaderboard in Rank Board.\n\n"
            f"🎲 **The Arcade & High-Stakes Casino** ➔ {get_link('house-rules')}\n"
            "• **The House Rules & Bot Codex.** Complete wagering guidelines, command manuals for OwO, Dank Memer, Pokémon, Ship, Truth or Dare, and the community birthday registry.\n\n"
            f"📋 **Imperial Giveaways & Draws** ➔ {get_link('giveaway-info')}\n"
            "• **Imperial Prize Protocol.** Transparent giveaway regulations, verified entry requirements, 48-hour prize claim protocols via Concierge, and the permanent Hall of Fortune."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        social_embed.set_thumbnail(url=guild.icon.url)
    social_embed.set_footer(text="The Richmen's Estate · Social & Entertainment", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(social_embed)

    # 4. Gaming, Audio & Hardware Wings
    gaming_embed = discord.Embed(
        title="🎮  GAME FLOORS, AUDIO NETWORK & HARDWARE LAB",
        description=(
            "*Dedicated suites engineered for competitive players, audiophiles, and PC builders:*\n\n"
            f"🎮 **Game Floor Operations & LFG** ➔ {get_link('the-briefing')}\n"
            "• **The Briefing Room.** Cross-platform LFG squad recruitment protocols, matchmaking standards, dedicated floors for **GTA**, **Valorant**, and **Minecraft**, plus automated radars for 100% free games, sales, and news.\n\n"
            f"🎵 **The Music Locker & Radio Network** ➔ {get_link('the-playbook')}\n"
            "• **The Audio Playbook.** Official DJ command manual for **Franklin Records** (`/music`), playback queues in `#the-deck`, and interactive tuner for the 24/7 GTA V Radio Stations (Los Santos, West Coast Classics, Non-Stop Pop).\n\n"
            f"📐 **The Setup Lounge & Battlestations** ➔ {get_link('setup-directory')}\n"
            "• **The Setup Directory.** Photography submission standards for Gaming, Office, and Creator workspaces, PC part-picking advisory, cable management reviews, and the weekly Setup Champion honor roll."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        gaming_embed.set_thumbnail(url=guild.icon.url)
    gaming_embed.set_footer(text="The Richmen's Estate · Gaming & Hardware", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(gaming_embed)

    # 5. Competitions, Broadcasts & Concierge
    arenas_embed = discord.Embed(
        title="🏆  TOURNAMENT ARENA, BROADCASTS & SUPPORT",
        description=(
            "*Official competitive stages, partner broadcast suites, and administrative support desks:*\n\n"
            f"🏆 **Championships & Live Events** ➔ {get_link('competition-handbook')}\n"
            "• **The Competition Handbook.** Official tournament rulebook, bracket registrations, cash/nitro prize distribution policies, community game night schedules, and the permanent Hall of Champions.\n\n"
            f"📌 **Creator Spotlight & Broadcast House** ➔ {get_link('spotlight-info')} & {get_link('broadcast-alerts')}\n"
            "• **Creator Hub & Live Alerts.** Partner creator broadcast suites for **Manket**, **KnownasDK**, and **TheOnlyBaddy**, real-time live dispatches, on-air audience chat, and production studio green rooms.\n\n"
            f"❓ **Concierge Services & Resident Inquiries** ➔ {get_link('faq')} & {get_link('support')}\n"
            "• **Knowledge Base & Support Desk.** Comprehensive FAQ covering roles, permissions, and estate systems. Open confidential support tickets for billing, reports, or administrative assistance."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        arenas_embed.set_thumbnail(url=guild.icon.url)
    arenas_embed.set_footer(text="The Richmen's Estate · Competitions & Concierge", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(arenas_embed)

    # 6. Citizen Standing & Roles Card
    roles_embed = discord.Embed(
        title="👥  CITIZEN STANDINGS & ROLE PRIVILEGES",
        description=(
            "*Your standing reflects your progression, trust, and privileges within the Estate:*\n\n"
            f"👤  **Stranger (Unverified)**\n"
            f"• Temporary admission holding status upon joining.\n"
            f"• Access strictly limited to public entry gates. Complete verification in {get_link('verify')} to unlock.\n\n"
            f"🤝  **Gentlemen (Verified Citizen)**\n"
            f"• The recognized baseline citizenship of the Estate.\n"
            f"• Full reading and speaking rights across all general lounges, gaming floors, bot chambers, and voice lobbies.\n\n"
            f"🚀  **Patron (Server Booster)**\n"
            f"• The elite benefactor tier awarded to residents boosting the server.\n"
            f"• Hoisted role standing, custom color selection, media & sticker embedding rights.\n"
            f"• Exclusive access to private Vault channels and high-fidelity 384kbps voice suites.\n"
            f"• Earn experience points at twice the speed (**2x XP Multiplier**)."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        roles_embed.set_thumbnail(url=guild.icon.url)
    roles_embed.set_footer(text="The Richmen's Estate · Citizen Standings", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(roles_embed)

    # 7. Citizenship Rank & Progression Card
    rank_embed = discord.Embed(
        title="⚔️  CITIZENSHIP RANK SYSTEM & ASCENSION",
        description=(
            "*Active participation across the Estate's text and voice suites earns experience points (XP), advancing your standing:*\n\n"
            "📈  **THE HIERARCHY OF ASCENSION**\n"
            "• **Castaway** (Lvl 0) ➔ **Deckhand** (Lvl 1) ➔ **Cabin Boy** (Lvl 5)\n"
            "• **Rookie** (Lvl 10) ➔ **Supernova** (Lvl 15) ➔ **Vice Admiral** (Lvl 20)\n"
            "• **Fleet Admiral** (Lvl 25) ➔ **Warlord** (Lvl 30) ➔ **Yonko** (Lvl 35)\n"
            "• 👑 **The King of The Richmen's** (Lvl 40)\n\n"
            "🎙️  **Voice Suite Telemetry**\n"
            "Active time in voice lounges generates passive XP periodically. Streaming or socializing accelerates your ascent!\n\n"
            "📉  **Inactivity Decay Bylaw**\n"
            "Citizenship demands active presence. Residents remaining completely silent or inactive for more than **30 days** are assessed a **2% weekly XP decay**."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        rank_embed.set_thumbnail(url=guild.icon.url)
    rank_embed.set_footer(text="The Richmen's Estate · Progression System", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(rank_embed)

    # 8. Staff Governance & Administration Card
    staff_embed = discord.Embed(
        title="🛡️  ESTATE COMMAND & GOVERNANCE HIERARCHY",
        description=(
            "*The Estate Administration is charged with maintaining decorum, server security, and compliance with the bylaws:*\n\n"
            "👑  **The Executive Command**\n"
            "• **The Godfather** ➔ Server Founder & Supreme Commander. Oversees community architecture and supreme estate governance.\n"
            "• **The Underboss** ➔ Executive Administrator. Directs operational workflows, bot networks, and staff management.\n"
            "• **The Consigliere** ➔ Senior Counselor & Advisor. Directs legal mediation, dispute arbitration, and staff ethics.\n\n"
            "💼  **The Administration & Security Corp**\n"
            "• **The Lawyer** ➔ Senior Auditor & Appeals Magistrate. Conducts disciplinary audits and formal punishment appeals.\n"
            "• **The Enforcer** ➔ Lead Security Operations. Manages incident responses, security enforcement, kicks, and server lockdowns.\n"
            "• **The Soldier** ➔ Frontline Moderation. Enforces chat hygiene, assists residents, and moderates social lobbies.\n"
            "• **The Associate** ➔ Apprentice Moderator. Staff in active training under senior officers.\n"
            "• **The Prospect** ➔ Staff Candidate. Exemplary residents being evaluated for appointment to the administration."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        staff_embed.set_thumbnail(url=guild.icon.url)
    staff_embed.set_footer(text="The Richmen's Estate · Governance Hierarchy", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(staff_embed)

    # 9. Important Links & Estate Gateway Card
    footer_embed = discord.Embed(
        title="🔗  ESTATE CITIZENSHIP & PERMANENT GATEWAYS",
        description=(
            f"• **Permanent Server Invitation:** {config.SERVER_INVITE}\n"
            f"• **Supreme Legal Code:** {get_link('constitution')}\n"
            f"• **Resident Inquiries & Help:** {get_link('support')}\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📜 *We recommend pinning this directory for reference. Welcome to luxury, citizen!*"
        ),
        colour=0xC9A84C,
    )
    footer_embed.set_footer(text="The Richmen's Estate · Est. 2024", icon_url=guild.icon.url if guild.icon else None)
    if config.RULES_BOTTOM_GIF:
        footer_embed.set_image(url=config.RULES_BOTTOM_GIF)
    embeds.append(footer_embed)

    for embed in embeds:
        await target.send(embed=embed)
    if config.SERVER_INVITE:
        await target.send(config.SERVER_INVITE)



async def post_vault_perks_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the luxury Server Booster Perks panel to #vault-perks."""
    guild_id = guild.id

    def get_link(ch_id: int | None, fallback_name: str) -> str:
        if ch_id:
            ch = guild.get_channel(ch_id)
            if ch:
                return f"[#{ch.name}](https://discord.com/channels/{guild_id}/{ch.id})"
        for c in guild.text_channels:
            clean = "".join(x for x in c.name if x.isalnum() or x in ("-", "_")).lower()
            if fallback_name.replace("-", "").replace("_", "") in clean:
                return f"[#{c.name}](https://discord.com/channels/{guild_id}/{c.id})"
        return f"`#{fallback_name}`"

    vault_chat_mention = get_link(config.Channels.VAULT_CHAT, "vault-chat")
    server_boosts_mention = get_link(config.Channels.SERVER_BOOSTS, "server-boosts")
    
    vault_voice_mention = "`💎 The Inner Sanctum`"
    for vc in guild.voice_channels:
        if "inner sanctum" in vc.name.lower():
            vault_voice_mention = f"**{vc.name}**"
            break

    # Header Embed
    header_embed = discord.Embed(
        title="💎  𝐓𝐇𝐄 𝐕𝐀𝐔𝐋𝐓 𝐈𝐍𝐕𝐄𝐒𝐓𝐎𝐑𝐒  💎",
        description=(
            "*Welcome to The Vault of The Richmen's Estate. When you boost the server, you become a valued server investor, "
            "unlocking prestigious status, bespoke profile enhancements, and exclusive access.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **WHAT IS A SERVER INVESTOR?**\n"
            "By boosting the server, you direct Discord's premium resources to support the growth, features, and visual standing "
            "of our community. In appreciation, you are granted elite standing across all halls."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        header_embed.set_thumbnail(url=guild.icon.url)
    header_embed.set_footer(text="The Richmen's · Est. 2024")
    await target.send(embed=header_embed)

    # Section 3: Detailed Perks Embed
    perks_embed = discord.Embed(
        title="👑  𝐄𝐋𝐈𝐓𝐄 𝐒𝐄𝐑𝐕𝐄𝐑 𝐁𝐎𝐎𝐒𝐓 𝐏𝐄𝐑𝐊𝐒",
        description=(
            "*Every boost directly unlocks the following premium privileges inside the Estate:*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "🏆  **Ⅰ. THE BOOSTER EMBLEM (ROLE & HOIST)**\n"
            "Unlock the exclusive **Patron** role, hoisting your profile above the general citizenry in the member directory, clad in our royal gold branding role.\n\n"
            f"🔑  **Ⅱ. PRIVATE PASSAGE TO THE VAULT CHAT**\n"
            f"Gain exclusive access to {vault_chat_mention}, an elite private text suite reserved strictly for our boosters, VIPs, and the Board of Directors.\n\n"
            f"🔊  **Ⅲ. THE INNER SANCTUM VOICE SUITE**\n"
            f"Unlock exclusive entry to {vault_voice_mention}, equipped with crystal-clear 384 Kbps high-fidelity audio, ultra HD screen-sharing (up to 1080p 60FPS), and private room bypass.\n\n"
            "🎭  **Ⅳ. EXCLUSIVE PROFILE PERSONALIZATION**\n"
            "• **Custom Nickname:** Change your nickname at will to show off your style.\n"
            "• **External Stickers & Emojis:** Express yourself using custom emojis and animated stickers from any Discord server.\n\n"
            "🖼️  **Ⅴ. BESPOKE EMBEDDED MEDIA RIGHTS**\n"
            "Unlock direct permissions to attach files, embed rich links, and share high-resolution media in channels normally restricted to text-only communication.\n\n"
            "🎟️  **Ⅵ. VAULT RAFFLES & CURATED GIVEAWAYS**\n"
            "Automatic entry into exclusive VIP-only giveaways, including Discord Nitro, high-tier gift cards, and prestigious custom server badges.\n\n"
            "📈  **Ⅶ. 2x EXPONENTIAL ASCENSION (XP MULTIPLIER)**\n"
            "Earn double experience points (**2x XP multiplier**) for all active chats in our primary halls, speeding up your level progression to unlock high-tier rank badges!\n\n"
            f"🚀  **Ⅷ. GRAND HALL OF CELEBRATION & THANKS**\n"
            f"Receive formal public recognition, praise, and custom gold-embed congratulatory announcements inside {server_boosts_mention} as soon as you boost, celebrating your investment!"
        ),
        colour=0xC9A84C,
    )
    perks_embed.set_footer(text="The Richmen's · Est. 2024")
    await target.send(embed=perks_embed)

    # Section 4: Footer CTA Callout Embed
    footer_embed = discord.Embed(
        title="💖  𝐒𝐔𝐏𝐏𝐎𝐑𝐓 𝐓𝐇𝐄 𝐄𝐒𝐓𝐀𝐓𝐄",
        description=(
            "*Ready to ascend to elite citizenship?*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "🚀  **HOW TO BOOST:**\n"
            "1. Click the Server Name at the top left (`The Richmen's`).\n"
            "2. Select **Server Boost** from the drop-down menu.\n"
            "3. Choose your boost quantity and confirm.\n"
            "4. Your **Patron** role and all Vault perks will be granted automatically!\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "💎  *Every boost directly elevates audio fidelity and custom asset capacity for all members.*"
        ),
        colour=0xC9A84C,
    )
    footer_embed.set_footer(text="The Richmen's · Est. 2024")
    await target.send(embed=footer_embed)


async def post_server_boosts_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the live Server Boost Status & Tier Tracker board to #server-boosts."""
    guild_id = guild.id

    def get_link(ch_id: int | None, fallback_name: str) -> str:
        if ch_id:
            ch = guild.get_channel(ch_id)
            if ch:
                return f"[#{ch.name}](https://discord.com/channels/{guild_id}/{ch.id})"
        for c in guild.text_channels:
            clean = "".join(x for x in c.name if x.isalnum() or x in ("-", "_")).lower()
            if fallback_name.replace("-", "").replace("_", "") in clean:
                return f"[#{c.name}](https://discord.com/channels/{guild_id}/{c.id})"
        return f"`#{fallback_name}`"

    vault_perks_mention = get_link(config.Channels.VAULT_PERKS, "vault-perks")

    tier = guild.premium_tier
    boost_count = guild.premium_subscription_count or 0
    subscribers = guild.premium_subscribers or []

    # Calculate next tier requirement
    if tier == 0:
        needed = 2 - boost_count
        next_target = f"Level 1 ({needed} more boost{'s' if needed != 1 else ''} needed)"
    elif tier == 1:
        needed = 7 - boost_count
        next_target = f"Level 2 ({needed} more boost{'s' if needed != 1 else ''} needed)"
    elif tier == 2:
        needed = 14 - boost_count
        next_target = f"Level 3 ({needed} more boost{'s' if needed != 1 else ''} needed)"
    else:
        next_target = "🎉 Maximum Level 3 Reached!"

    # Header Embed
    header_embed = discord.Embed(
        title="🚀  𝐄𝐒𝐓𝐀𝐓𝐄 𝐒𝐄𝐑𝐕𝐄𝐑 𝐁𝐎𝐎𝐒𝐓 𝐇𝐔𝐁  🚀",
        description=(
            "*Welcome to the official Server Boost Dispatches & Progression Hub of The Richmen's Estate.*\n\n"
            "This channel serves as our community milestone ledger: celebrating newly arrived server investors, "
            "tracking tier unlocks, and documenting our collective ascent.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📋  *Check out {vault_perks_mention} for a complete breakdown of every exclusive privilege unlocked with a boost.*"
        ),
        colour=0xFF73FA,
    )
    if guild.icon:
        header_embed.set_thumbnail(url=guild.icon.url)
    await target.send(embed=header_embed)

    # Status Board
    status_embed = discord.Embed(
        title="📊  𝐋𝐈𝐕𝐄 𝐁𝐎𝐎𝐒𝐓 𝐓𝐄𝐋𝐄𝐌𝐄𝐓𝐑𝐘",
        description="Current server boost standing and milestone targets:",
        colour=0xC9A84C,
    )
    status_embed.add_field(
        name="💎  Current Tier",
        value=f"**Level {tier}**",
        inline=True,
    )
    status_embed.add_field(
        name="🚀  Active Boosts",
        value=f"**{boost_count} Boosts**",
        inline=True,
    )
    status_embed.add_field(
        name="🎯  Next Milestone",
        value=f"**{next_target}**",
        inline=True,
    )
    await target.send(embed=status_embed)

    # Roadmap Embed
    roadmap_embed = discord.Embed(
        title="🏆  𝐄𝐒𝐓𝐀𝐓𝐄 𝐓𝐈𝐄𝐑 𝐔𝐍𝐋𝐎𝐂𝐊 𝐑𝐎𝐀𝐃𝐌𝐀𝐏",
        description="Features unlocked across the entire server as our boost count grows:\n\n━━━━━━━━━━━━━━━━━━━━━━",
        colour=0xC9A84C,
    )
    roadmap_embed.add_field(
        name=f"{'✅' if tier >= 1 else '🔒'}  LEVEL 1 (2 BOOSTS)",
        value=(
            "• **128 Kbps Voice Audio** — Enhanced speech clarity.\n"
            "• **+50 Custom Emojis** — (100 total slots).\n"
            "• **720p 60fps Go Live Streams**.\n"
            "• **Custom Server Invite Background**."
        ),
        inline=False,
    )
    roadmap_embed.add_field(
        name=f"{'✅' if tier >= 2 else '🔒'}  LEVEL 2 (7 BOOSTS)",
        value=(
            "• **256 Kbps High-Fidelity Audio** — Studio-grade quality.\n"
            "• **+50 Custom Server Stickers** — (30 total slots).\n"
            "• **50 MB File Upload Limit** for all members.\n"
            "• **1080p 60fps HD Go Live Streams**.\n"
            "• **Custom Server Banner**."
        ),
        inline=False,
    )
    roadmap_embed.add_field(
        name=f"{'✅' if tier >= 3 else '🔒'}  LEVEL 3 (14 BOOSTS)",
        value=(
            "• **384 Kbps Maximum Audio Bitrate**.\n"
            "• **100 MB File Upload Limit** for all members.\n"
            "• **Custom Vanity Invite URL** (`discord.gg/richmens`).\n"
            "• **Animated Server Banner & Icon**."
        ),
        inline=False,
    )
    await target.send(embed=roadmap_embed)

    # Active Investors / Hall of Fame
    if subscribers:
        investor_list = "\n".join(f"• {m.mention} (`{m.display_name}`)" for m in subscribers)
    else:
        investor_list = "*No active boosters recorded yet. Be the very first investor to claim your place in the Hall of Fame!*"

    investors_embed = discord.Embed(
        title="👑  𝐓𝐇𝐄 𝐄𝐒𝐓𝐀𝐓𝐄 𝐈𝐍𝐕𝐄𝐒𝐓𝐎𝐑𝐒 𝐑𝐎𝐋𝐋",
        description=(
            "Distinguished citizens currently empowering the Estate with active server boosts:\n\n"
            f"{investor_list}\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "💎  *Every booster receives the hoisted **Patron** role, 2x XP, VIP lounge access, and permanent honor.*"
        ),
        colour=0xFF73FA,
    )
    investors_embed.set_footer(text="The Richmen's · Server Boosters")
    await target.send(embed=investors_embed)


# ── Additional Estate Panels & Guides ─────────────────────────────

async def post_verification_panels(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send luxury verification entrance panel with interactive authentication button."""
    from cogs.verification import VerifyButton

    if config.VERIFY_TOP_GIF:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=config.VERIFY_TOP_GIF)
        await target.send(embed=top_embed)

    claim_ch = guild.get_channel(config.Channels.CLAIM_STATUS)
    claim_mention = claim_ch.mention if claim_ch else "💎・claim-your-status"
    rules_ch = guild.get_channel(config.Channels.CONSTITUTION)
    rules_mention = rules_ch.mention if rules_ch else "📜・the-constitution"

    welcome_embed = discord.Embed(
        title="✨  WELCOME TO THE RICHMEN'S ESTATE  ✨",
        description=(
            "*You stand at the gateway of Discord's premier luxury-grade gaming and creator sanctuary.*\n\n"
            "**The Richmen's Estate** is an exclusive, high-status community engineered specifically for "
            "gamers, broadcasters, content creators, and hardware enthusiasts who appreciate visual excellence, "
            "clean organization, and high-tier camaraderie.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **WHAT AWAITS YOU BEHIND THE GATES:**\n\n"
            "🎮  `THE GAME FLOOR` — Cross-platform squad lobbies & free loot radar\n"
            "🎙️  `CREATOR HUB` — Spotlight broadcasting suites & live stage alerts\n"
            "🖥️  `THE SETUP LOUNGE` — World-class battlestation showcases & hardware advice\n"
            "🏆  `THE GRAND HALL` — High-stakes tournaments, cash/nitro draws & game nights\n"
            "🎵  `THE MUSIC LOCKER` — 24/7 lossless GTA radio streams & DJ audio networks\n"
            "📈  `XP ASCENSION` — Dynamic ranking ladder (Castaway ➔ King of The Richmen's)\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        welcome_embed.set_thumbnail(url=guild.icon.url)
    welcome_embed.set_footer(text="The Richmen's Estate · Est. 2024", icon_url=guild.icon.url if guild.icon else None)

    verify_embed = discord.Embed(
        title="🔐  SECURE PASSAGEWAY & RESIDENT OATH",
        description=(
            "To preserve an authentic, bot-free, and sophisticated environment, all arriving residents "
            "must authenticate their identity before gaining access to the estate halls.\n\n"
            f"⚖️  **THE RESIDENT PLEDGE:**\n"
            f"By clicking **Verify Residency** below, you formally pledge to uphold {rules_mention}, "
            "treat every citizen with dignity, maintain chat hygiene, and respect staff arbitration.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📌 **NEXT STEP UPON VERIFICATION:**\n"
            f"Once verified, head directly to {claim_mention} to select your game titles, hardware platforms, "
            "geographical region, and notification preferences!\n\n"
            "👇 *Click the button below to unlock your citizenship.*"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        verify_embed.set_thumbnail(url=guild.icon.url)
    verify_embed.set_footer(text="The Richmen's Estate · Gatekeeper Terminal", icon_url=guild.icon.url if guild.icon else None)

    await target.send(embed=welcome_embed)
    await target.send(embed=verify_embed, view=VerifyButton())


async def post_role_selection_panels(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send luxury role registration hub and interactive toggle views."""
    from cogs.roles import PANELS

    if config.ROLES_TOP_GIF:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=config.ROLES_TOP_GIF)
        await target.send(embed=top_embed)

    header = discord.Embed(
        title="💎  THE RESIDENT ROLE REGISTRY & IDENTITY HUB",
        description=(
            "Welcome to the official status registry of **The Richmen's Estate**. Define your identity, "
            "gaming passions, platforms, regional badges, and notification credentials below.\n\n"
            "Your selections will customize your permissions, profile badges, and notifications across our luxury halls.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📌  **ESSENTIAL GUIDANCE FOR RESIDENTS:**\n"
            "• **Instant Toggles:** All buttons act as toggles. Click once to claim a role, click again to remove it.\n"
            "• **Single-Select Categories:** You may only claim **one Region, one Age Bracket, and one Gender** tag at a time.\n"
            "• **Game Floors & Ranks:** Selecting any game title (GTA, Valorant, Minecraft) unlocks its dedicated category wing and prompts an interactive rank selector.\n"
            "• **Notification Alerts:** Opt-in to announcements, free game loot drops, and creator live alerts.\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        header.set_thumbnail(url=guild.icon.url)
    header.set_footer(text="The Richmen's Estate · Identity Registry", icon_url=guild.icon.url if guild.icon else None)
    await target.send(embed=header)

    for p_embed, view_builder in PANELS:
        await target.send(embed=p_embed, view=view_builder())
        await asyncio.sleep(0.5)

    if config.ROLES_BOTTOM_GIF:
        bottom_embed = discord.Embed(colour=0xC9A84C)
        bottom_embed.set_image(url=config.ROLES_BOTTOM_GIF)
        await target.send(embed=bottom_embed)


async def post_spotlight_directory(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send live creator spotlight directory with telemetry stats and profiles."""
    import aiohttp
    from cogs.youtube import CREATORS, CREATOR_SLOGANS, fetch_youtube_channel_stats

    if config.SPOTLIGHT_TOP_GIF:
        banner_embed = discord.Embed(colour=0xC9A84C)
        banner_embed.set_image(url=config.SPOTLIGHT_TOP_GIF)
        await target.send(embed=banner_embed)

    creator_stats = {}
    async with aiohttp.ClientSession() as session:
        tasks = [fetch_youtube_channel_stats(session, yt_id) for yt_id, _, _ in CREATORS]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for (yt_id, name, _), res in zip(CREATORS, results):
            if isinstance(res, dict):
                creator_stats[name] = res
            else:
                creator_stats[name] = {"avatar": None, "subscribers": "N/A", "videos": "N/A"}

    embeds = []
    dir_embed = discord.Embed(
        title="📌  THE CREATOR SPOTLIGHT — DIRECTORY & CRITERIA",
        description=(
            "Welcome to **The Richmen's Spotlight**. The Estate is proud to feature our premier digital creators, "
            "broadcasters, and gaming personalities.\n\n"
            "Below is the official directory of our resident creators. Explore their channels, check their live statistics, "
            "and join their live broadcast chats!\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "🎥  **CREATOR WING HIGHLIGHTS:**\n"
            "• **Live Stream Alerts:** Automated real-time dispatches whenever partners commence broadcasts.\n"
            "• **On-Air Chat:** Dedicated listener lounge (#on-air-chat) for stream discussions and live audience reactions.\n"
            "• **Green Room Access:** Private voice staging suites for pre-stream audio tests and co-op coordination.\n"
            "• **Partner Applications:** Active creators can apply for Spotlight partnership via #open-a-request.\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        dir_embed.set_thumbnail(url=guild.icon.url)
    dir_embed.set_footer(text="The Richmen's Estate · Creator Spotlight Hub", icon_url=guild.icon.url if guild.icon else None)
    embeds.append(dir_embed)

    for yt_id, name, discord_ch_id in CREATORS:
        ch_mention = f"<#{discord_ch_id}>" if discord_ch_id else "Not Configured"
        yt_url = f"https://www.youtube.com/channel/{yt_id}"
        slogan = CREATOR_SLOGANS.get(name, "A brand new video has landed! Check it out below.")
        stats = creator_stats.get(name, {"avatar": None, "subscribers": "N/A", "videos": "N/A"})
        subs = stats.get("subscribers", "N/A")
        vids = stats.get("videos", "N/A")

        creator_embed = discord.Embed(
            title=f"🎥  {name.upper()} — OFFICIAL PARTNER",
            description=(
                f"*{slogan}*\n\n"
                f"📊  **CHANNEL TELEMETRY**\n"
                f"• **Subscribers:** `{subs}`\n"
                f"• **Total Uploads:** `{vids}`\n\n"
                f"🌐  **ESTATE INTEGRATION**\n"
                f"• **Alert Channel:** {ch_mention}\n"
                f"• **YouTube Channel:** [Visit Channel]({yt_url})"
            ),
            colour=0xC9A84C,
        )
        if stats.get("avatar"):
            creator_embed.set_thumbnail(url=stats["avatar"])
        creator_embed.set_footer(text="The Richmen's Estate · Spotlight Partner", icon_url=guild.icon.url if guild.icon else None)
        embeds.append(creator_embed)

    await target.send(embeds=embeds)


async def post_support_concierge(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send ticket concierge panel with interactive ticket creation button."""
    from cogs.tickets import OpenTicketButton

    ticket_embed = discord.Embed(
        title="🎟️  THE CONCIERGE DESK — PRIVATE SUPPORT PORTAL",
        description=(
            "Welcome to the official administrative support and dispute resolution portal of **The Richmen's Estate**.\n\n"
            "If you require assistance from **The Administration**, need to report an incident privately, "
            "or have a partnership/billing inquiry, click the button below to open a private ticket.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📋  **SUPPORT MATTERS HANDLED:**\n"
            "• **🛡️ General Assistance:** Questions regarding verification, role badges, or server navigation.\n"
            "• **⚖️ Disciplinary Appeals:** Formal appeals for warnings, timeouts, or infractions with The Lawyer.\n"
            "• **🐛 Confidential Reports:** Privately report rule violations, harassment, or security vulnerabilities.\n"
            "• **💎 Patron & VIP Inquiries:** Inquiries regarding Server Booster perks, custom roles, or partnerships.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📌  **CONCIERGE PROTOCOLS:**\n"
            "• Opening a ticket spawns a private channel visible exclusively to you and Estate Command.\n"
            "• Please state your request clearly and attach relevant screenshots or user IDs.\n"
            "• Residents may maintain **one active ticket at a time**. Ticket abuse or spam is penalized."
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        ticket_embed.set_thumbnail(url=guild.icon.url)
    ticket_embed.set_footer(text="The Richmen's Estate · 24/7 Concierge Administration", icon_url=guild.icon.url if guild.icon else None)
    await target.send(embed=ticket_embed, view=OpenTicketButton())



async def post_setup_lounge_guide(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the Setup Lounge directory and submission guidelines."""
    from cogs.setups import build_setup_lounge_info_embed
    lounge_embed = build_setup_lounge_info_embed()
    await target.send(embed=lounge_embed)


async def post_music_commands_guide(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send Franklin Records & 24/7 radio command documentation."""
    from cogs.music import build_music_commands_info_embed
    music_embed = build_music_commands_info_embed()
    await target.send(embed=music_embed)


async def post_faq_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send comprehensive estate FAQ knowledgebase embeds."""
    if config.RULES_TOP_GIF:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=config.RULES_TOP_GIF)
        await target.send(embed=top_embed)

    verify_ch = guild.get_channel(config.Channels.VERIFY)
    roles_ch = guild.get_channel(config.Channels.CLAIM_STATUS)
    tickets_ch = guild.get_channel(config.Channels.SUPPORT)
    boosts_ch = guild.get_channel(config.Channels.SERVER_BOOSTS)
    vault_ch = guild.get_channel(config.Channels.VAULT_PERKS)
    music_info_ch = guild.get_channel(config.Channels.MUSIC_COMMANDS_INFO)
    deck_ch = guild.get_channel(config.Channels.MUSIC_COMMANDS)
    setups_ch = guild.get_channel(config.Channels.SETUP_LOUNGE_INFO)
    comp_ch = guild.get_channel(config.Channels.COMPETITION_HANDBOOK)
    rank_ch = guild.get_channel(config.Channels.RANK_BOARD)

    v_mention = verify_ch.mention if verify_ch else "#verify"
    r_mention = roles_ch.mention if roles_ch else "#claim-your-status"
    t_mention = tickets_ch.mention if tickets_ch else "#open-a-request"
    b_mention = boosts_ch.mention if boosts_ch else "#server-boosts"
    vp_mention = vault_ch.mention if vault_ch else "#vault-perks"
    mi_mention = music_info_ch.mention if music_info_ch else "#the-playbook"
    md_mention = deck_ch.mention if deck_ch else "#the-deck"
    s_mention = setups_ch.mention if setups_ch else "#setup-directory"
    c_mention = comp_ch.mention if comp_ch else "#competition-handbook"
    rk_mention = rank_ch.mention if rank_ch else "#rank-board"

    faq_embed = discord.Embed(
        title="❓  THE ESTATE KNOWLEDGE BASE & RESIDENT FAQ",
        description=(
            "Welcome to the official self-help encyclopedia and FAQ directory of **The Richmen's Estate**.\n\n"
            "Before submitting an inquiry to the Concierge desk, please review the curated solutions below to resolve common questions instantly.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    faq_embed.add_field(
        name="🔐 Q1: How do I unlock access to all estate channels?",
        value=f"Head to {v_mention} and click the green **Verify Residency** button. Once authenticated, your initial Gentlemen citizenship is granted immediately, unlocking all public lounges and voice suites.",
        inline=False,
    )
    faq_embed.add_field(
        name="💎 Q2: Where do I select my game roles, platforms, and regions?",
        value=f"Visit {r_mention}. Click any button to claim or toggle roles for games (GTA, Valorant, Minecraft), hardware platforms, regions, ping alerts, and identity credentials.",
        inline=False,
    )
    faq_embed.add_field(
        name="⚔️ Q3: How does the Citizenship Rank & XP Leveling system work?",
        value=f"Earn XP naturally by participating in text discussions within our primary halls and speaking in voice lounges. You start as a **Castaway (Lvl 0)** and climb through Deckhand, Rookie, Supernova, Vice Admiral, Fleet Admiral, Warlord, Yonko, and finally **The King of The Richmen's (Lvl 40)**. Track live standings in {rk_mention}.",
        inline=False,
    )
    faq_embed.add_field(
        name="🚀 Q4: What exclusive privileges do Server Boosters receive?",
        value=f"Estate boosters receive the prestigious **Patron** role, hoisted status, custom color roles, a **2x XP multiplier**, access to private `#vault-chat`, and high-fidelity 384kbps voice lounges. Review full benefits in {vp_mention} and honors in {b_mention}.",
        inline=False,
    )
    faq_embed.add_field(
        name="🎵 Q5: How do I play music and tune into 24/7 Radio Stations?",
        value=f"Join any voice channel and run `/music` (Franklin Records) or `/play` (24/7 GTA V Radio). Use {md_mention} to manage queues and read the full command codex in {mi_mention}.",
        inline=False,
    )
    faq_embed.add_field(
        name="🖥️ Q6: How do I submit my PC setup and compete for Setup Champion?",
        value=f"Review the photography and submission criteria in {s_mention}, then share your desk photos and specs in the setup showcase channels. Community voting takes place in `#setup-wars`.",
        inline=False,
    )
    faq_embed.add_field(
        name="🏆 Q7: How do tournaments, game nights, and giveaways work?",
        value=f"Tournaments and brackets are managed in {c_mention} and `#tournaments`. Community giveaways are announced in `#active-giveaways` under the rules defined in `#giveaway-info`.",
        inline=False,
    )
    faq_embed.add_field(
        name="🎫 Q8: How do I contact the Estate Administration for assistance?",
        value=f"If you have an unaddressed issue or require private administrative support, navigate to {t_mention} and click **Open Support Ticket**. A private desk will be created with our executive team.",
        inline=False,
    )
    if guild.icon:
        faq_embed.set_thumbnail(url=guild.icon.url)
    faq_embed.set_footer(text="The Richmen's Estate · Concierge Desk", icon_url=guild.icon.url if guild.icon else None)
    await target.send(embed=faq_embed)

    if config.RULES_BOTTOM_GIF:
        bot_embed = discord.Embed(colour=0xC9A84C)
        bot_embed.set_image(url=config.RULES_BOTTOM_GIF)
        await target.send(embed=bot_embed)



async def post_giveaway_info_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send official Estate Giveaway codex, rules, and claiming guidelines."""
    top_gif = config.BOOST_PERKS_GIF or config.RULES_TOP_GIF
    if top_gif:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=top_gif)
        await target.send(embed=top_embed)

    active_gw_ch = guild.get_channel(config.Channels.ACTIVE_GIVEAWAYS)
    winners_ch = guild.get_channel(config.Channels.PAST_WINNERS)
    active_mention = active_gw_ch.mention if active_gw_ch else "#active-giveaways"
    winners_mention = winners_ch.mention if winners_ch else "#past-winners"

    gw_embed = discord.Embed(
        title="🎁  𝐓𝐇𝐄 𝐄𝐒𝐓𝐀𝐓𝐄 𝐆𝐈𝐕𝐄𝐀𝐖𝐀𝐘 𝐂𝐎𝐃𝐄𝐗  🎁",
        description=(
            "*Welcome to The Prize Room. The Richmen's Estate regularly hosts exclusive giveaways, game keys, hardware drops, Discord Nitro, and luxury perks for our active community members.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    gw_embed.add_field(
        name="📜  Ⅰ. ELIGIBILITY & RESIDENCY",
        value="All verified residents who adhere to The Constitution are eligible to enter community giveaways. Certain high-tier events may require specific leveling ranks (e.g. Deckhand+) or active Server Booster credentials.",
        inline=False,
    )
    gw_embed.add_field(
        name="🎉  Ⅱ. WHERE TO PARTICIPATE",
        value=f"All active giveaways are hosted exclusively in {active_mention}. Simply click the entry button or reaction on the active giveaway bulletin before the countdown timer expires.",
        inline=False,
    )
    gw_embed.add_field(
        name="⏳  Ⅲ. CLAIMING YOUR PRIZE",
        value="Winners have exactly **48 hours** from the moment the winner is announced to claim their prize via our staff concierge. If unclaimed within 48 hours, a re-roll will be conducted.",
        inline=False,
    )
    gw_embed.add_field(
        name="🛡️  Ⅳ. FAIR PLAY & MULTI-ACCOUNT POLICY",
        value="The use of alternate accounts, automated giveaway bots, or unfair advantage methods is strictly forbidden and results in an immediate permanent server ban.",
        inline=False,
    )
    gw_embed.add_field(
        name="🏆  Ⅴ. HALL OF RECIPIENTS",
        value=f"Every verified winner and completed prize distribution is transparently documented in {winners_mention}.",
        inline=False,
    )
    gw_embed.set_footer(text="The Richmen's Estate · The Prize Room")
    await target.send(embed=gw_embed)


async def post_game_briefing_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send The Game Floor master briefing, directory, and LFG rules (No GIFs)."""
    general_ch = guild.get_channel(config.Channels.GAME_FLOOR_GENERAL)
    lfg_ch = guild.get_channel(config.Channels.FIND_A_SQUAD)
    loot_ch = guild.get_channel(config.Channels.FREE_LOOT_PUBLIC)
    deals_ch = guild.get_channel(config.Channels.DEAL_ALERTS_PUBLIC)
    releases_ch = guild.get_channel(config.Channels.NEW_RELEASES_PUBLIC)
    headlines_ch = guild.get_channel(config.Channels.GAMING_HEADLINES_PUBLIC)
    gta_ch = guild.get_channel(config.Channels.GTA_CHAT)
    val_ch = guild.get_channel(config.Channels.VALORANT_CHAT)
    mc_ch = guild.get_channel(config.Channels.MINECRAFT_CHAT)
    roles_ch = guild.get_channel(config.Channels.CLAIM_STATUS)

    gen_m = general_ch.mention if general_ch else "#game-floor-general"
    lfg_m = lfg_ch.mention if lfg_ch else "#find-a-squad"
    loot_m = loot_ch.mention if loot_ch else "#free-loot"
    deals_m = deals_ch.mention if deals_ch else "#deal-alerts"
    rel_m = releases_ch.mention if releases_ch else "#new-releases"
    head_m = headlines_ch.mention if headlines_ch else "#gaming-headlines"
    gta_m = gta_ch.mention if gta_ch else "#gta-chat"
    val_m = val_ch.mention if val_ch else "#valorant-chat"
    mc_m = mc_ch.mention if mc_ch else "#minecraft-chat"
    roles_m = roles_ch.mention if roles_ch else "#claim-your-status"

    embed = discord.Embed(
        title="🎮  𝐓𝐇𝐄 𝐆𝐀𝐌𝐄 𝐅𝐋𝐎𝐎𝐑 𝐁𝐑𝐈𝐄𝐅𝐈𝐍𝐆  🎮",
        description=(
            "*Welcome to the central tactical briefing room of The Richmen's Game Floor. "
            "Whether you deploy on high-FPS desktop rigs, living room consoles, or portable handhelds, "
            "this wing is your cross-platform hub for squads, free loot alerts, and gaming discourse.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )

    embed.add_field(
        name="🕹️  Ⅰ.  CROSS-PLATFORM CULTURE",
        value=(
            f"The Game Floor unites players across all ecosystems:\n"
            f"• **Platforms Welcomed:** PC Master Race, PlayStation, Xbox, Nintendo Switch & Handhelds.\n"
            f"• **Main Discussion:** Join {gen_m} for casual gameplay chatter, setups, theorycrafting, and game reviews.\n"
            f"• **Zero Platform Elitism:** Console war toxicity and hardware elitism are strictly prohibited under estate bylaws."
        ),
        inline=False,
    )

    embed.add_field(
        name="🎯  Ⅱ.  SQUAD RECRUITMENT (LFG) PROTOCOL",
        value=(
            f"Need teammates for raids, ranked climb, or co-op sessions? Post in {lfg_m} using this standard format:\n"
            f"```\n"
            f"[Game Name] · [Platform] · [Region/Server]\n"
            f"Slots Needed: 2/4 · Mic: Required · Rank/Goal: Casual / Comp\n"
            f"```\n"
            f"• **No Ghosting:** If your lobby is full or session has ended, update or delete your post."
        ),
        inline=False,
    )

    embed.add_field(
        name="🆓  Ⅲ.  FREE LOOT & DEAL DISPATCHES",
        value=(
            f"Never pay full price for games again:\n"
            f"• **100% Free Games:** Automated feeds in {loot_m} broadcast verified 100% free drops (Epic Games, Steam, GOG, Prime Gaming).\n"
            f"• **Curated Price Drops:** {deals_m} alerts the estate to historic price drops, Humble Bundles, and hardware sales.\n"
            f"• **Upcoming Radar:** Track launch countdowns in {rel_m} and breaking industry scoops in {head_m}."
        ),
        inline=False,
    )

    embed.add_field(
        name="🎧  Ⅳ.  GAMING VOICE ROOM ETIQUETTE",
        value=(
            "• **Competitive Suite:** Low-latency voice room reserved strictly for ranked scrims and tournament comms. Keep callouts clean.\n"
            "• **The Private Booth & Card Table:** Ideal for small squads (2–6 players) grinding multiplayer lobbies.\n"
            "• **Audio Etiquette:** Use push-to-talk or configure noise suppression to keep background keyboard clatter to a minimum."
        ),
        inline=False,
    )

    embed.set_footer(text="The Richmen's Estate · The Game Floor Command")
    await target.send(embed=embed)

    gta_news_ch = guild.get_channel(config.Channels.GTA_NEWS)
    gta_weekly_ch = guild.get_channel(config.Channels.GTA_WEEKLY_UPDATE)
    gta_chat_ch = guild.get_channel(config.Channels.GTA_CHAT)
    val_news_ch = guild.get_channel(config.Channels.VALORANT_NEWS)
    val_chat_ch = guild.get_channel(config.Channels.VALORANT_CHAT)
    mc_news_ch = guild.get_channel(config.Channels.MINECRAFT_PUBLIC)
    mc_chat_ch = guild.get_channel(config.Channels.MINECRAFT_CHAT)

    gta_news_m = gta_news_ch.mention if gta_news_ch else "#gta-news"
    gta_weekly_m = gta_weekly_ch.mention if gta_weekly_ch else "#gta-weekly-update"
    gta_chat_m = gta_chat_ch.mention if gta_chat_ch else "#gta-chat"
    val_news_m = val_news_ch.mention if val_news_ch else "#valorant-news"
    val_chat_m = val_chat_ch.mention if val_chat_ch else "#valorant-chat"
    mc_news_m = mc_news_ch.mention if mc_news_ch else "#minecraft-news"
    mc_chat_m = mc_chat_ch.mention if mc_chat_ch else "#minecraft-chat"

    franchise_embed = discord.Embed(
        title="👑  𝐓𝐇𝐄 𝐅𝐑𝐀𝐍𝐂𝐇𝐈𝐒𝐄 𝐒𝐀𝐍𝐂𝐓𝐔𝐀𝐑𝐈𝐄𝐒  👑",
        description=(
            "*Beyond general gaming, The Richmen's Estate maintains three dedicated, fully-automated franchise wings. "
            "Each wing features official studio news feeds, community chat halls, weekly update digests, and custom skill rank roles.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )

    franchise_embed.add_field(
        name="🚗  Ⅰ.  LOS SANTOS UNDERGROUND (GTA)",
        value=(
            f"Dedicated to Grand Theft Auto Online, modding, and GTA VI developments:\n"
            f"• **News Wire ({gta_news_m}):** Verified Rockstar Games dispatches, Title Updates, and GTA VI news.\n"
            f"• **Weekly Event Dispatches ({gta_weekly_m}):** Automated weekly breakdown of Podium Cars, Prize Rides, 2x/3x payouts, and discounts (updated every Thursday).\n"
            f"• **Heists & Syndicate Chat ({gta_chat_m}):** Coordinate Cayo Perico / Casino heists, recruit for crews, showcase car builds, and organize car meets.\n"
            f"• **In-Game Ranks:** Claim in {roles_m}: `Noob` ➔ `Rookie` ➔ `Street Racer` ➔ `Hustler` ➔ `Gangster` ➔ `Kingpin` ➔ `Crime Lord` ➔ `Veteran`."
        ),
        inline=False,
    )

    franchise_embed.add_field(
        name="🎯  Ⅱ.  THE RADIANT PROTOCOL (VALORANT)",
        value=(
            f"Dedicated to Riot Games' tactical competitive shooter:\n"
            f"• **Riot Protocol Wire ({val_news_m}):** Official patch notes, agent balance adjustments, map pool rotations, and VCT esports alerts.\n"
            f"• **Radiant Arena ({val_chat_m}):** Agent lineups, crosshair settings, competitive scrims, match highlights, and duo/trio comp queue calls.\n"
            f"• **In-Game Ranks:** Claim in {roles_m}: `Plastic` ➔ `Iron` ➔ `Bronze` ➔ `Silver` ➔ `Gold` ➔ `Platinum` ➔ `Diamond` ➔ `Ascendant` ➔ `Immortal` ➔ `Radiant`."
        ),
        inline=False,
    )

    franchise_embed.add_field(
        name="⛏️  Ⅲ.  THE BUILDER'S GUILD (MINECRAFT)",
        value=(
            f"Dedicated to sandbox survival, megabuilds, and technical engineering:\n"
            f"• **Mojang Chronicles ({mc_news_m}):** Snapshot releases, major vanilla version drops, Bedrock updates, and developer insights.\n"
            f"• **The Overworld Commons ({mc_chat_m}):** Megabuild showcases, redstone contraption designs, survival adventures, seed sharing, and estate realms.\n"
            f"• **Mastery Titles:** Claim in {roles_m}: `Woodcutter` ➔ `Miner` ➔ `Smelter` ➔ `Fighter` ➔ `Farmer` ➔ `Builder` ➔ `Enchanter` ➔ `Diamond Lord` ➔ `Overlord`."
        ),
        inline=False,
    )

    franchise_embed.add_field(
        name="━━━━━━━━━━━━━━━━━━━━━━",
        value=(
            f"🏷️ *Equip your game notifications and skill badges in {roles_m} to unlock private pings and display your gaming pedigree!*"
        ),
        inline=False,
    )
    franchise_embed.set_footer(text="The Richmen's Estate · Franchise Operations")
    await target.send(embed=franchise_embed)


async def post_house_rules_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send The Arcade & Casino official house rules, bot guide, and fair-play bylaws (No GIFs)."""
    casino_ch = guild.get_channel(config.Channels.CASINO)
    owo_ch = guild.get_channel(config.Channels.OWO)
    ship_ch = guild.get_channel(config.Channels.SHIP)
    dank_ch = guild.get_channel(config.Channels.DANK_MEMER)
    poke_ch = guild.get_channel(config.Channels.POKEMON)
    tod_ch = guild.get_channel(config.Channels.TRUTH_OR_DARE)
    bday_ch = guild.get_channel(config.Channels.BIRTHDAY)

    cas_m = casino_ch.mention if casino_ch else "#casino"
    owo_m = owo_ch.mention if owo_ch else "#owo"
    ship_m = ship_ch.mention if ship_ch else "#ship"
    dank_m = dank_ch.mention if dank_ch else "#dank-memer"
    poke_m = poke_ch.mention if poke_ch else "#pokemon"
    tod_m = tod_ch.mention if tod_ch else "#truth-or-dare"
    bday_m = bday_ch.mention if bday_ch else "#birthdays"

    embed = discord.Embed(
        title="🎲  𝐓𝐇𝐄 𝐀𝐑𝐂𝐀𝐃𝐄  ·  𝐓𝐇𝐄 𝐇𝐎𝐔𝐒𝐄 𝐑𝐔𝐋𝐄𝐒  🎲",
        description=(
            "*Welcome to The Arcade & Casino at The Richmen's Estate. "
            "Our entertainment wing features high-stakes betting games, pet simulators, economy bots, and social party games. "
            "To preserve the prestige of the estate, all residents must abide by the house rules below.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )

    embed.add_field(
        name="🎰  Ⅰ.  THE HIGH-STAKES CASINO",
        value=(
            f"Test your fortune in {cas_m}:\n"
            f"• **Games Available:** Blackjack, Roulette, Coinflips, and Slot Machines.\n"
            f"• **Wagering Etiquette:** Play responsibly. Bot currency is for fun and estate bragging rights.\n"
            f"• **Command Etiquette:** Keep all casino commands inside this room — never in general social lounges."
        ),
        inline=False,
    )

    embed.add_field(
        name="🌿  Ⅱ.  DANK MEMER UNDERWORLD",
        value=(
            f"Build your empire in {dank_m}:\n"
            f"• **Core Commands:** `/daily`, `/work`, `/beg`, `/deposit`, `/inventory`.\n"
            f"• **Stealing & Heists:** Robbery settings follow server bylaws. Enable passive mode if you prefer secure bank accounts.\n"
            f"• **Fair Trading:** Scamming during item trades will result in an immediate estate ban."
        ),
        inline=False,
    )

    embed.add_field(
        name="🐾  Ⅲ.  POKÉMON LEAGUE & OWO SAFARI",
        value=(
            f"Catch, battle, and trade in our wildlife chambers:\n"
            f"• **Pokémon League ({poke_m}):** Wild spawns appear as chat flows! Catch rare shinies, level up your team, and challenge trainers.\n"
            f"• **OwO Safari ({owo_m}):** Hunt beasts (`owo hunt`), battle bosses (`owo battle`), and collect zoo species.\n"
            f"• **Zero Spam:** Do not spam single letters or gibberish to trigger spawns."
        ),
        inline=False,
    )

    embed.add_field(
        name="🚢  Ⅳ.  PARTY GAMES & BIRTHDAYS",
        value=(
            f"Casual fun and relationship chemistry:\n"
            f"• **Compatibility Lab ({ship_m}):** Calculate love and friendship affinity scores between residents.\n"
            f"• **Truth or Dare ({tod_m}):** Spin the bottle for daring challenges. All prompts must remain SFW and respectful.\n"
            f"• **Birthday Registry ({bday_m}):** Set your birthday using `/birthday set` to receive automated server celebrations and the `@Celebrated` role on your special day!"
        ),
        inline=False,
    )

    embed.add_field(
        name="⚖️  Ⅴ.  HOUSE BYLAWS & ZERO-TOLERANCE EXPLOITS",
        value=(
            "• **No Automated Farming:** Using auto-clickers, macros, or selfbots to farm currency or spawns is strictly forbidden.\n"
            "• **No Alt Account Abuse:** Multi-accounting to funnel bot coins, bypass cooldowns, or abuse giveaways will trigger a permanent ban.\n"
            "• **Keep Bot Spam Contained:** All commands must stay within The Arcade. Never invoke casino or game bots in conversational halls."
        ),
        inline=False,
    )

    embed.set_footer(text="The Richmen's Estate · The Arcade Pit Boss")
    await target.send(embed=embed)


async def post_competition_handbook_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send The Grand Hall competition handbook, event guidelines, and tournament rules (No GIFs)."""
    cal_ch = guild.get_channel(config.Channels.EVENT_CALENDAR)
    tourn_ch = guild.get_channel(config.Channels.TOURNAMENTS)
    nights_ch = guild.get_channel(config.Channels.GAME_NIGHTS)
    live_ch = guild.get_channel(config.Channels.LIVE_EVENTS)
    wars_ch = guild.get_channel(config.Channels.SETUP_WARS)
    results_ch = guild.get_channel(config.Channels.COMPETITION_RESULTS)
    polls_ch = guild.get_channel(config.Channels.POLLS_AND_VOTES)
    tickets_ch = guild.get_channel(config.Channels.SUPPORT)

    cal_m = cal_ch.mention if cal_ch else "#event-calendar"
    tourn_m = tourn_ch.mention if tourn_ch else "#tournaments"
    nights_m = nights_ch.mention if nights_ch else "#game-nights"
    live_m = live_ch.mention if live_ch else "#live-events"
    wars_m = wars_ch.mention if wars_ch else "#setup-wars"
    res_m = results_ch.mention if results_ch else "#competition-results"
    polls_m = polls_ch.mention if polls_ch else "#polls-and-votes"
    t_m = tickets_ch.mention if tickets_ch else "#open-a-request"

    embed = discord.Embed(
        title="🏆  𝐓𝐇𝐄 𝐆𝐑𝐀𝐍𝐃 𝐇𝐀𝐋𝐋  ·  𝐂𝐎𝐌𝐏𝐄𝐓𝐈𝐓𝐈𝐎𝐍 𝐇𝐀𝐍𝐃𝐁𝐎𝐎𝐊  🏆",
        description=(
            "*Welcome to The Grand Hall, the official competitive arena and assembly theater of The Richmen's Estate. "
            "From high-stakes esports tournaments and battlestation showdowns to community game nights and executive town halls, "
            "this codex outlines our official competitive bylaws and event schedules.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )

    embed.add_field(
        name="📅  Ⅰ.  MASTER EVENT TIMELINE & RSVPS",
        value=(
            f"Never miss an estate gathering:\n"
            f"• **Event Calendar ({cal_m}):** Features scheduled dates, start times, and direct Discord Event RSVPs for upcoming activities.\n"
            f"• **Automatic Pings:** Opt-in to the `@Event Notifications` or `@Tournament Notifications` role in `#claim-your-status` to receive reminders 1 hour before showtime."
        ),
        inline=False,
    )

    embed.add_field(
        name="🎮  Ⅱ.  CASUAL COMMUNITY GAME NIGHTS",
        value=(
            f"Weekend entertainment for all residents:\n"
            f"• **Room ({nights_m}):** Features casual party lobbies including Jackbox Party Packs, Among Us, Skribbl.io, Gartic Phone, and party games.\n"
            f"• **Zero Rank Pressure:** Everyone is invited regardless of gaming skill. Jump into the voice room and enjoy the banter!"
        ),
        inline=False,
    )

    embed.add_field(
        name="⚔️  Ⅲ.  CHAMPIONSHIP ESPORTS TOURNAMENTS",
        value=(
            f"High-stakes competition across GTA, Valorant, and major titles in {tourn_m}:\n"
            f"• **Registrations:** Sign-up announcements specify team caps, formats (Single/Double Elimination), and check-in windows.\n"
            f"• **Sportsmanship:** Cheating, smurfing, toxicity, or delaying bracket matches results in an immediate disqualification and competitive ban.\n"
            f"• **Check-In Mandate:** Captains must check in 15 minutes prior to match launch."
        ),
        inline=False,
    )

    embed.add_field(
        name="🖥️  Ⅳ.  SETUP WARS & RIG SHOWDOWNS",
        value=(
            f"Battle of the aesthetic battlestations in {wars_m}:\n"
            f"• **Submission Windows:** Submit your setup photos following the monthly criteria.\n"
            f"• **Democratic Voting:** The entire community casts votes via emoji reactions or poll ballots.\n"
            f"• **The Prize:** Victor earns the prestigious `@Champion` role and permanent enshrinement in {res_m}!"
        ),
        inline=False,
    )

    embed.add_field(
        name="🏅  Ⅴ.  PRIZE CLAIMS & REFERENDUMS",
        value=(
            f"• **Hall of Champions ({res_m}):** Immutable victory archive celebrating tournament victors and historical standings.\n"
            f"• **Claim Window:** Tournament prize winners must open a ticket in {t_m} within 48 hours to claim rewards.\n"
            f"• **Citizen Referendums ({polls_m}):** Direct community ballots deciding new server events, game hubs, and rule adjustments."
        ),
        inline=False,
    )

    embed.set_footer(text="The Richmen's Estate · The Grand Hall Board")
    await target.send(embed=embed)


