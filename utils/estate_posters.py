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
    # Section 1: Top GIF Banner
    if config.RULES_TOP_GIF:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=config.RULES_TOP_GIF)
        await target.send(embed=top_embed)

    # Section 2: Constitution Rules list
    embed = discord.Embed(
        title="⚜️  THE CONSTITUTION  ⚜️",
        description=(
            "*Welcome to The Richmen's Estate. Our community operates under a strict code of conduct to preserve class, respect, and luxury. By entering the estate, you pledge to uphold these laws.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    rules = [
        ("💎  Ⅰ.  RESPECT ALL MEMBERS", "Treat every gentleman and lady with dignity. Harassment, discrimination, toxic behavior, and targeted abuse of any kind will not be tolerated."),
        ("🔇  Ⅱ.  NO SPAM & FLOODING", "Maintain refined conversation. Do not flood chat with repetitive messages, excessive emojis, images, or mass mentions."),
        ("🔞  Ⅲ.  NO NSFW / EXPLICIT CONTENT", "The Estate maintains a clean, sophisticated environment. Sharing explicit, graphic, or adult content of any form is strictly forbidden."),
        ("📢  Ⅳ.  NO SELF-PROMOTION", "No advertising of other servers, social media, products, or channels without formal approval from the Board of Directors."),
        ("🏷️  Ⅴ.  USE CHANNELS CORRECTLY", "Keep the Estate organized. Ensure your messages, media, and discussions are posted in their designated channels."),
        ("🎭  Ⅵ.  NO IMPERSONATION", "Do not assume the identity of staff members, other residents, or public figures. Authenticity is required here."),
        ("🌐  Ⅶ.  ENGLISH ONLY (MAIN CHANNELS)", "Keep discussions in English within our primary halls to ensure all residents can participate and interact seamlessly."),
        ("📜  Ⅷ.  FOLLOW DISCORD ToS", "All residents must adhere strictly to the Discord Terms of Service and Community Guidelines at all times."),
        ("⚖️  Ⅸ.  RESPECT STAFF DECISIONS", "Staff decisions are final and absolute. Any appeals or disagreements must be raised respectfully through our official ticketing system."),
        ("🛡️  Ⅹ.  NO ILLEGAL CONTENT", "Sharing or discussing pirated material, illegal activities, or malware violates the Estate code and will lead to an instant ban."),
    ]
    for name, value in rules:
        embed.add_field(name=name, value=value, inline=False)
    embed.add_field(
        name="━━━━━━━━━━━━━━━━━━━━━━",
        value="📜 *Ignorance of the laws is no excuse. Your presence in the server constitutes full agreement to these terms.*",
        inline=False,
    )
    embed.set_footer(text="The Richmen's · Est. 2024")
    await target.send(embed=embed)

    # Section 2.5: Middle Divider GIF Banner
    if config.RULES_MIDDLE_GIF:
        middle_embed = discord.Embed(colour=0xC9A84C)
        middle_embed.set_image(url=config.RULES_MIDDLE_GIF)
        await target.send(embed=middle_embed)

    # Section 2.6: About Roles embed
    about_roles_embed = discord.Embed(
        title="⚜️  THE ESTATE HIERARCHY & ROLES  ⚜️",
        description=(
            "*The Richmen's Estate operates under a highly organized structure of credentials, titles, and roles. Your rank represents your standing and activity in our community.*\n\n"
            "**━━━━━━━━━━━━━━━━━━━━━━**"
        ),
        colour=0xC9A84C,
    )
    about_roles_embed.add_field(
        name="👑  THE STAFF BOARD",
        value=(
            "• **The Godfather & Underboss:** Server Owner and Board of Directors.\n"
            "• **Consigliere & Lawyer:** Server Administrators.\n"
            "• **Enforcer & Soldier:** The moderation force keeping order in the Estate."
        ),
        inline=False,
    )
    about_roles_embed.add_field(
        name="🏆  THE PROGRESSION LEVELS",
        value=(
            "Gain XP by actively chatting in our primary halls to climb from a newcomer to a legendary resident:\n"
            "• **Castaway (Lvl 0) ➔ Deckhand (Lvl 1) ➔ Cabin Boy (Lvl 5)**\n"
            "• **Rookie (Lvl 10) ➔ Supernova (Lvl 15) ➔ Vice Admiral (Lvl 20)**\n"
            "• **Fleet Admiral (Lvl 25) ➔ Warlord (Lvl 30) ➔ Yonko (Lvl 35)**\n"
            "• **The King of The Richmen's (Lvl 40)** — *The absolute pinnacle of activity.*"
        ),
        inline=False,
    )
    about_roles_embed.add_field(
        name="💎  SELF-ASSIGNABLE PROFILE BADGES",
        value=(
            "Customize your resident credentials directly in `#claim-your-status` to unlock custom lounges and customize your mentions:\n"
            "• **Gaming Titles & Ranks:** Claim GTA, Valorant, or Minecraft roles and pick your exact button rank!\n"
            "• **Platforms & Regions:** Tag your active devices and your geographical residency group.\n"
            "• **Age & Gender Identity:** Personalize your maturity brackets and identity tags."
        ),
        inline=False,
    )
    about_roles_embed.add_field(
        name="━━━━━━━━━━━━━━━━━━━━━━",
        value="📜 *Make sure to claim your profile badges to personalize your credentials in our lounges!*",
        inline=False,
    )
    about_roles_embed.set_footer(text="The Richmen's · Est. 2024")
    await target.send(embed=about_roles_embed)

    # Section 3: Bottom GIF Banner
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
                return f"[#{ch.name}](https://discord.com/channels/{guild_id}/{ch.id})"
        for c in guild.text_channels:
            clean = "".join(x for x in c.name if x.isalnum() or x in ("-", "_")).lower()
            if fallback_name.replace("-", "").replace("_", "") in clean:
                return f"[#{c.name}](https://discord.com/channels/{guild_id}/{c.id})"
        return f"`#{fallback_name}`"

    rules_link = get_link(config.Channels.CONSTITUTION, "the-constitution")
    verify_link = get_link(config.Channels.VERIFY, "verify")
    roles_link = get_link(config.Channels.CLAIM_STATUS, "claim-your-status")
    guide_link = get_link(config.Channels.ESTATE_GUIDE, "estate-guide")
    lounge_link = get_link(config.Channels.LOUNGE, "the-lounge")

    # Banner Embed
    if config.WELCOME_GIF or config.RULES_TOP_GIF:
        banner = discord.Embed(colour=0xC9A84C)
        banner.set_image(url=config.WELCOME_GIF or config.RULES_TOP_GIF)
        await target.send(embed=banner)

    embed = discord.Embed(
        title="🏛️  THE GRAND ENTRANCE  🏛️",
        description=(
            "*Welcome to The Richmen's Estate — a premier luxury sanctuary custom-crafted "
            "for high-tier gamers, streamers, PC hardware builders, and elite content creators.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **THE ARRIVAL FOYER**\n"
            "You stand in the primary reception gates of the Estate. Every newcomer crossing "
            "our perimeter is formally recorded, announced, and welcomed into the realm right here.\n\n"
            "📜  **ONBOARDING CHECKLIST FOR RESIDENTS:**\n"
            f"• **1. Review The Law:** Read our bylaws and server etiquette in {rules_link}\n"
            f"• **2. Authenticate Residency:** Unlock access to our main halls in {verify_link}\n"
            f"• **3. Claim Your Credentials:** Choose gaming badges, region, and devices in {roles_link}\n"
            f"• **4. Consult The Handbook:** Review the full directory and hierarchy in {guide_link}\n"
            f"• **5. Greet The Citizens:** Step inside {lounge_link} to meet fellow residents!\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔗  **Permanent Server Invite:** {config.SERVER_INVITE}\n\n"
            "👑  *From Stranger to King — your ascension across the empire begins here.*"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's · Est. 2024")
    await target.send(embed=embed)


async def post_announcements_bulletin(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the official Estate Announcement transmission card to the target channel."""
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

    roles_link = get_link(config.Channels.CLAIM_STATUS, "claim-your-status")

    embed = discord.Embed(
        title="📣  ESTATE TRANSMISSION & ANNOUNCEMENTS  📣",
        description=(
            "*The official broadcast feed, dispatches, and transmission center of The Richmen's Estate.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **EXECUTIVE BULLETINS & DIRECT DISPATCHES**\n"
            "This channel is reserved exclusively for formal announcements, executive decrees, "
            "infrastructure upgrades, and high-stakes tournament schedules directly from **The Godfather** "
            "and the **Board of Directors**.\n\n"
            "📢  **WHAT YOU WILL RECEIVE HERE:**\n"
            "• **Imperial Decrees & Updates:** New bot systems, server architecture, and community expansions.\n"
            "• **Tournaments & Competitions:** Official schedules, rules, and entry registrations for high-tier competitions.\n"
            "• **Exclusive Giveaways:** Server-wide Nitro raffles, game keys, and hardware giveaway dispatches.\n"
            "• **Governance & Staff Notices:** Staff appointments, policy changes, and seasonal community milestones.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔔  **NOTIFICATION PREFERENCE:**\n"
            f"Make sure to claim the **Empire Announcements** ping role in {roles_link} to ensure you never miss critical updates!\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "🏛️  *Stay tuned to this frequency for the latest news from Estate Command.*"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's · Official Dispatches")
    await target.send(embed=embed)


async def post_estate_news_bulletin(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the official Estate Gazette & News Chronicle card to the target channel."""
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

    spotlight_mention = get_link(config.Channels.SPOTLIGHT, "spotlight-info")
    battlestations_mention = get_link(config.Channels.BATTLESTATION_SETUPS, "battlestation-setups")

    embed = discord.Embed(
        title="📰  THE ESTATE GAZETTE & CHRONICLE  📰",
        description=(
            "*The official community publication, milestone ledger, and live chronicle of The Richmen's Estate.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **THE LIVING CHRONICLE**\n"
            "Welcome to **The Estate Gazette**. Here we chronicle the most noteworthy milestones, "
            "highlights, and happenings across every corridor of our luxury community.\n\n"
            "🗞️  **REGULAR CHRONICLE FEATURES:**\n"
            "• 🏆 **Estate Milestones:** Server booster achievements, citizenship growth records, and community celebrations.\n"
            "• 🎮 **Gaming Floor Recaps:** Competitive match recaps and leader standings across our GTA, Valorant, and Minecraft sectors.\n"
            f"• 🖥️ **Setup Showcases:** Spotlighting the top desks from {battlestations_mention} and community setup reviews.\n"
            f"• 🌟 **Creator Highlights:** Special milestones and featured videos from our resident creators in {spotlight_mention}.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📜  *Published by The Estate Editorial Board · Check back regularly for community editions!*"
        ),
        colour=0xC9A84C,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's · Est. 2024")
    await target.send(embed=embed)


async def post_estate_guide_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send the complete 13-card Estate Directory & Guide to the target channel."""
    guild_id = guild.id

    defaults = {
        "verify": config.Channels.VERIFY,
        "roles": config.Channels.CLAIM_STATUS,
        "butler": config.Channels.BUTLER_COMMANDS,
        "support": config.Channels.SUPPORT,
        "rules": config.Channels.CONSTITUTION,
        "welcome": config.Channels.GRAND_ENTRANCE,
        "lounge": config.Channels.LOUNGE,
        "rich-memes": config.Channels.RICH_MEMES,
        "gallery": config.Channels.GALLERY,
        "off-the-record": config.Channels.OFF_THE_RECORD,
        "manket": config.YouTube.DISCORD_MANKET,
        "knownasdk": config.YouTube.DISCORD_KNOWNASDK,
        "theonlybaddy": config.YouTube.DISCORD_THEONLYBADDY,
        "on-air-chat": config.Channels.ON_AIR_CHAT,
        "production-chat": config.Channels.PRODUCTION_CHAT,
        "giveaway-info": config.Channels.GIVEAWAY_INFO,
        "active-giveaways": config.Channels.ACTIVE_GIVEAWAYS,
        "past-winners": config.Channels.PAST_WINNERS,
        "casino": config.Channels.CASINO,
        "owo": config.Channels.OWO,
        "ship": config.Channels.SHIP,
        "dank-memer": config.Channels.DANK_MEMER,
        "pokemon": config.Channels.POKEMON,
        "truth-or-dare": config.Channels.TRUTH_OR_DARE,
        "event-calendar": config.Channels.EVENT_CALENDAR,
        "tournaments": config.Channels.TOURNAMENTS,
        "game-nights": config.Channels.GAME_NIGHTS,
        "live-events": config.Channels.LIVE_EVENTS,
        "setup-wars": config.Channels.SETUP_WARS,
        "competition-results": config.Channels.COMPETITION_RESULTS,
        "polls-and-votes": config.Channels.POLLS_AND_VOTES,
        "faq": config.Channels.FAQ,
        "suggestions": config.Channels.SUGGESTIONS,
        "report-a-member": config.Channels.REPORT_A_MEMBER,
        "gaming-setups": config.Channels.GAMING_SETUPS,
        "office-setups": config.Channels.OFFICE_SETUPS,
        "creative-setups": config.Channels.CREATIVE_SETUPS,
        "potato-setups": config.Channels.POTATO_SETUPS,
        "battlestations": config.Channels.BATTLESTATION_SETUPS,
        "setup-chat": config.Channels.SETUP_CHAT,
        "setup-advice": config.Channels.SETUP_ADVICE,
        "setup-shopping": config.Channels.SETUP_SHOPPING,
        "free-loot": config.Channels.FREE_LOOT_PUBLIC,
        "deal-alerts": config.Channels.DEAL_ALERTS_PUBLIC,
        "new-releases": config.Channels.NEW_RELEASES_PUBLIC,
        "gaming-headlines": config.Channels.GAMING_HEADLINES_PUBLIC,
        "vault-chat": config.Channels.VAULT_CHAT,
        "vault-perks": config.Channels.VAULT_PERKS,
        "server-boosts": config.Channels.SERVER_BOOSTS,
        "rank-board": config.Channels.RANK_BOARD,
        "birthdays": config.Channels.BIRTHDAY,
        "spotlight-info": config.Channels.SPOTLIGHT,
        "estate-news": config.Channels.ESTATE_NEWS,
        "guide": config.Channels.ESTATE_GUIDE,
    }

    # Fallback to search by name if guide ID wasn't configured
    if not defaults["guide"]:
        for ch in guild.text_channels:
            clean_ch_name = "".join(c for c in ch.name if c.isalnum() or c in ("-", "_")).lower()
            if "estate-guide" in clean_ch_name or "estateguide" in clean_ch_name:
                defaults["guide"] = ch.id
                break

    def get_link(key: str) -> str:
        default_id = defaults.get(key)
        if not default_id:
            return f"`#{key}`"
        ch = guild.get_channel(default_id)
        if ch:
            return f"[#{ch.name}](https://discord.com/channels/{guild_id}/{ch.id})"
        for channel in guild.text_channels:
            clean_name = channel.name.lower().replace("-", "").replace("_", "")
            clean_key = key.lower().replace("-", "").replace("_", "")
            if clean_key in clean_name:
                return f"[#{channel.name}](https://discord.com/channels/{guild_id}/{channel.id})"
        return f"[#{key}](https://discord.com/channels/{guild_id}/{default_id})"

    # Compile links
    verify_link = get_link("verify")
    welcome_link = get_link("welcome")
    rules_link = get_link("rules")
    guide_link = get_link("guide")
    roles_link = get_link("roles")
    butler_link = get_link("butler")
    support_link = get_link("support")

    embeds = []

    # 1. Header Card
    header_embed = discord.Embed(
        title="🏰  WELCOME TO THE RICHMEN'S ESTATE",
        description=(
            "*Welcome to The Richmen's, the premier luxury-grade estate custom-built for "
            "high-tier gamers, streamers, hardware builders, and elite content creators. Our community is "
            "tailored to highlight visual excellence, clean server architecture, and high-status networking.*\n\n"
            "⚜️  **THE ESTATE CODES**\n"
            "This estate operates on a foundation of luxury, organization, and mutual respect. "
            "We do not support clutter, unorganized chatter, or generic gaming environments. Every channel, "
            "role, and system here is engineered to provide a premier experience.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "*Read through the sections below to understand the layout, standings, and rank mechanics of the Estate.*"
        ),
        colour=0xC9A84C,
    )
    if config.RULES_TOP_GIF:
        header_embed.set_image(url=config.RULES_TOP_GIF)
    embeds.append(header_embed)

    # 2. Channel Directory Card
    dir_embed = discord.Embed(
        title="🗺️  ESTATE DIRECTORY & PUBLIC GATEWAYS",
        description=(
            "*The public gateways are the primary entry corridors of the server. Every newcomer accesses these to transition into full citizenship:*\n\n"
            f"• {welcome_link}\n"
            "➔ **Grand Entrance.** Public log celebrating new arrivals and active announcements of online statuses.\n\n"
            f"• {rules_link}\n"
            "➔ **The Constitution.** The absolute legal code, rules of respect, and hygiene policies of the server.\n\n"
            f"• {guide_link}\n"
            "➔ **Estate Guide.** The central navigation directory and handbook you are reading right now.\n\n"
            f"• {verify_link}\n"
            "➔ **Verification Gate.** Unlocks entry into the main estate corridors by verifying you are not a bot."
        ),
        colour=0xC9A84C,
    )
    embeds.append(dir_embed)

    # 3. Citizen Standing & Roles Card
    roles_embed = discord.Embed(
        title="👥  CITIZEN STANDINGS & ROLE HIERARCHY",
        description=(
            "*Your role determines your standing and privileges within the Estate halls:*\n\n"
            "👤  **Stranger (Unverified)**\n"
            "*The default temporary role assigned to all newcomers crossing the gateway.*\n"
            "• Access is restricted solely to the public gateways.\n"
            "• Cannot send messages or view general text and voice halls.\n\n"
            "🤝  **Gentlemen (Verified)**\n"
            "*The standard verified citizen role.*\n"
            f"• Granted automatically upon successful verification in {verify_link}.\n"
            "• Full reading/writing rights in the general lounges, setups, and interactive bot channels.\n"
            "• Access to level-based roles and general voice lobbies.\n\n"
            "🚀  **Patron (Server Booster)**\n"
            "*Granted automatically to server investors who boost the Estate.*\n"
            "• Unlocks the elite **Patron** role, hoisted above general citizenry.\n"
            f"• Access to the private {get_link('vault-chat')} and Inner Sanctum Voice (384 Kbps high-fidelity).\n"
            "• Special permissions: Custom nicknames, external stickers/emojis, and rich media/link embedding.\n"
            "• Earn experience points at double the rate (**2x XP multiplier**)."
        ),
        colour=0xC9A84C,
    )
    embeds.append(roles_embed)

    # 4. Staff Governance Card
    staff_embed = discord.Embed(
        title="🛡️  STAFF GOVERNANCE & MODERATION ROLES",
        description=(
            "*The Administration is charged with maintaining decorum, server security, and compliance with the bylaws:*\n\n"
            "👑  **The Leadership Board**\n"
            "• **The Godfather** ➔ Server owner and executive commander. Oversees all community systems and administrative branches.\n"
            "• **The Underboss** ➔ Executive administrator. Manages daily moderation workflows, bot configurations, and staff operations.\n"
            "• **The Consigliere** ➔ Senior counselor. Responsible for legal advisory, staff coordination, and dispute arbitrations.\n\n"
            "💼  **The Administration Corp**\n"
            "• **The Lawyer** ➔ Senior moderator auditor. Handles severe user appeals, audits incident reports, and directs enforcement compliance.\n"
            "• **The Enforcer** ➔ Lead operations moderator. Conducts active security bans, kicks, server lockdowns, and ticket oversight.\n"
            "• **The Soldier** ➔ Frontline chat moderator. Maintains chat hygiene, moderates general lounges, and assists with citizen inquiries.\n"
            "• **The Associate** ➔ Apprentice moderator. Trial staff training under Soldiers, monitoring entry gateways and chat reports.\n"
            "• **The Prospect** ➔ Staff candidate. Active citizens recognized for maturity and community assistance, being evaluated for promotion."
        ),
        colour=0xC9A84C,
    )
    embeds.append(staff_embed)

    # 5. Profile Customization Tags Card
    tags_embed = discord.Embed(
        title="👾  CLAIMABLE PROFILE STATUS & TAGS",
        description=(
            f"*Personalize your citizen credentials and unlock specialized interest halls by selecting badges in {roles_link}:*\n\n"
            "🎮  **Game Badges**\n"
            "• Options: `Gamer`, `GTA`, `Valorant`, `Minecraft`\n"
            "• Unlocks the dedicated Game Floors and real-time alert feeds for your chosen titles.\n\n"
            "💻  **Platform Tags**\n"
            "• Options: `PC`, `PlayStation`, `Xbox`, `Nintendo`, `Mac`, `Linux`, `Mobile`, `Handheld`\n"
            "• Showcases your hardware layout on your profile.\n\n"
            "🎬  **Creator & Builder Badges**\n"
            "• `Broadcaster` ➔ For active streamers and content creators.\n"
            "• `Setup Baron` ➔ For PC builders and desk layout design enthusiasts.\n\n"
            "🌍  **Personal Identifiers**\n"
            "• **Geography:** `Eastern`, `Western`, `European`, `Southern`, `African`, `Middle Eastern`, `Pacific` regions.\n"
            "• **Maturity:** `18+` (Adult) or `18-` (Minor) brackets.\n"
            "• **Gender:** Gender identity tags."
        ),
        colour=0xC9A84C,
    )
    embeds.append(tags_embed)

    # 6. Citizenship Rank & Progression Card
    rank_embed = discord.Embed(
        title="⚔️  CITIZENSHIP RANK SYSTEM",
        description=(
            "*Active participation in the Estate's general text and voice halls yields experience points (XP), allowing you to ascend the ranks:*\n\n"
            "📈  **THE HIERARCHY OF ASCENSION**\n"
            "• **Castaway** (Lvl 0) ➔ **Deckhand** (Lvl 1) ➔ **Cabin Boy** (Lvl 5)\n"
            "• **Rookie** (Lvl 10) ➔ **Supernova** (Lvl 15) ➔ **Vice Admiral** (Lvl 20)\n"
            "• **Fleet Admiral** (Lvl 25) ➔ **Warlord** (Lvl 30) ➔ **Yonko** (Lvl 35)\n"
            "• 👑 **The King of The Richmen's** (Lvl 40)\n\n"
            "🎙️  **Voice Chat Rewards**\n"
            "Participating in voice channels grants passive XP periodically. Keep your microphone active to speed up your progression!\n\n"
            "📉  **Inactivity Decay Bylaw**\n"
            "Citizenship demands presence. Citizens who remain completely silent or inactive for more than **30 days** will receive a **2% weekly XP decay** on their total experience."
        ),
        colour=0xC9A84C,
    )
    embeds.append(rank_embed)

    # 7. Citizen Social Lobbies Card
    lobbies_embed = discord.Embed(
        title="🥂  CITIZEN SOCIAL LOBBIES & CHAT ROOMS",
        description=(
            "*The primary community areas where verified Gentlemen gather to talk, laugh, and share media:*\n\n"
            f"• {get_link('lounge')}\n"
            "➔ **The Main Lounge.** The general chat hall for socializing and discussing server affairs.\n\n"
            f"• {get_link('rich-memes')}\n"
            "➔ **Rich Memes.** Dedicated space for posting and sharing internet memes, comedy, and jokes.\n\n"
            f"• {get_link('gallery')}\n"
            "➔ **The Gallery.** Embed your custom photos, graphic art, and visual showcases.\n\n"
            f"• {get_link('off-the-record')}\n"
            "➔ **Off The Record.** A casual, off-topic space for random chatter outside general topics.\n\n"
            f"• {butler_link}\n"
            "➔ **Butler Commands.** Run commands for the interactive bots, mini-games, and statistics check.\n\n"
            f"• {get_link('rank-board')}\n"
            "➔ **Rank Leaderboard.** Compete in the server leaderboard to verify active chat listings.\n\n"
            f"• {get_link('birthdays')}\n"
            "➔ **Birthdays Lobby.** Active log displaying citizen anniversary dates and custom birthday wishes."
        ),
        colour=0xC9A84C,
    )
    embeds.append(lobbies_embed)

    # 8. Creator Hub & Spotlight Card
    creator_embed = discord.Embed(
        title="🔴  CREATOR HUB & SPOTLIGHT CHANNELS",
        description=(
            "*For broadcasting setups, creators, and community stars:*\n\n"
            f"• {get_link('spotlight-info')}\n"
            "➔ **Spotlight Info.** Explains how to enroll in the server live spotlight directory.\n\n"
            f"• {get_link('manket')} / {get_link('knownasdk')} / {get_link('theonlybaddy')}\n"
            "➔ **Live Alerts.** Automatic real-time notification cards posted directly when Manket, KnownasDK, or TheOnlyBaddy go live.\n\n"
            f"• {get_link('on-air-chat')}\n"
            "➔ **On-Air Chat.** Dedicated public discussion room to communicate with creators during active broadcasts.\n\n"
            f"• {get_link('production-chat')}\n"
            "➔ **Production Chat.** Connect with other creators to discuss video editing, streaming setups, and software configuration."
        ),
        colour=0xC9A84C,
    )
    embeds.append(creator_embed)

    # 9. Giveaways & Bot Gaming Card
    games_embed = discord.Embed(
        title="🎰  GIVEAWAYS & INTERACTIVE BOT ZONES",
        description=(
            "*Participate in our server rewards or play interactive text minigames:*\n\n"
            f"• {get_link('giveaway-info')} / {get_link('active-giveaways')} / {get_link('past-winners')}\n"
            "➔ **Giveaways Section.** Find requirements, participate in active Nitro/hardware draws, and review the history of winners.\n\n"
            f"• {get_link('casino')}\n"
            "➔ **Casino Gaming.** Bet points, play slot machines, and check your virtual bank standings.\n\n"
            f"• {get_link('owo')}\n"
            "➔ **OwO Bot Lobby.** Casual text games, pet collections, and leaderboard statistics.\n\n"
            f"• {get_link('ship')}\n"
            "➔ **Matchmaking Ship.** Run fun affinity reports and matches between server residents.\n\n"
            f"• {get_link('dank-memer')}\n"
            "➔ **Dank Memer.** Play visual currency minigames, perform heists, and buy virtual items.\n\n"
            f"• {get_link('pokemon')}\n"
            "➔ **Pokémon Catching.** Catch wild monsters, level up your team, and battle other trainers.\n\n"
            f"• {get_link('truth-or-dare')}\n"
            "➔ **Truth or Dare.** Interactive party questions to play dynamically with other residents."
        ),
        colour=0xC9A84C,
    )
    embeds.append(games_embed)

    # 10. Premier Hardware & Setup Showcases Card
    setup_embed = discord.Embed(
        title="🖥️  PREMIER HARDWARE & SETUP SHOWCASES",
        description=(
            "*For setup enthusiasts, builders, and PC hardware collectors, we host dedicated spaces to share and review workspaces:*\n\n"
            "📸  **Showcase Channels**\n"
            f"• {get_link('gaming-setups')} ➔ For neon-lit, battle-ready gaming setups.\n"
            f"• {get_link('office-setups')} ➔ For clean, minimalist, and productivity workspaces.\n"
            f"• {get_link('creative-setups')} ➔ For creator studios, streaming rigs, and audio suites.\n"
            f"• {get_link('battlestations')} ➔ For absolute god-tier custom desk builds.\n"
            f"• {get_link('potato-setups')} ➔ For budget builds, legacy rigs, and meme setups.\n\n"
            "💬  **Discussion & Sourcing**\n"
            f"• {get_link('setup-chat')} ➔ Chat about desk aesthetics, hardware components, and monitor arms.\n"
            f"• {get_link('setup-advice')} ➔ Get troubleshooting help, cable management advice, and component reviews.\n"
            f"• {get_link('setup-shopping')} ➔ Real-time deals, hardware recommendations, and product reviews."
        ),
        colour=0xC9A84C,
    )
    embeds.append(setup_embed)

    # 11. Dedicated Game Floors & Alerts Card
    game_embed = discord.Embed(
        title="🎮  DEDICATED GAME FLOORS & ALERTS",
        description=(
            "*We track game releases, deals, and announcements across the industry in real-time, delivering them directly to our citizens:*\n\n"
            "🎮  **Specialized Game Floors**\n"
            f"• {get_link('game-floor-general')} / {get_link('find-a-squad')} ➔ General gaming floors for looking-for-group (LFG) and team matchmaking lobbies.\n"
            f"• **GTA Floor:** {get_link('gta-news')}, {get_link('gta-weekly-update')}, and {get_link('gta-chat')}.\n"
            f"• **Valorant Floor:** {get_link('valorant-news')} and {get_link('valorant-chat')}.\n"
            f"• **Minecraft Floor:** {get_link('minecraft-news')} and {get_link('minecraft-chat')}.\n\n"
            "📢  **Public Feeds & Announcements**\n"
            f"• {get_link('free-loot')} ➔ Real-time alerts for active steam/epic store freebies, in-game rewards, and loot drops.\n"
            f"• {get_link('deal-alerts')} ➔ Automated monitoring of game bundle deals, hardware sales, and massive discounts.\n"
            f"• {get_link('new-releases')} ➔ Track upcoming releases, developer diaries, and official game trailers.\n"
            f"• {get_link('gaming-headlines')} ➔ Live RSS news headlines tracking major publisher updates and gaming industry news."
        ),
        colour=0xC9A84C,
    )
    embeds.append(game_embed)

    # 12. Events Arena & Support Services Card
    services_embed = discord.Embed(
        title="🏟️  EVENT ARENA & SUPPORT SERVICES",
        description=(
            "*Participate in server-wide events, vote, or contact the staff team for help:*\n\n"
            "📅  **Community Events Arena**\n"
            f"• {get_link('event-calendar')} / {get_link('tournaments')} ➔ Keep track of server-wide tournaments and schedules.\n"
            f"• {get_link('game-nights')} / {get_link('live-events')} ➔ Gather for multiplayer games, stages, and voice events.\n"
            f"• {get_link('setup-wars')} / {get_link('competition-results')} ➔ Vote in our setup wars and view competition results.\n"
            f"• {get_link('polls-and-votes')} ➔ Cast your vote on server suggestions, additions, and updates.\n\n"
            "🎫  **Resident Support & Feedback**\n"
            f"• {support_link} ➔ Open a private ticket thread to reach staff for help, moderation requests, or reports.\n"
            f"• {get_link('faq')} ➔ View detailed server guides and answers to frequently asked questions.\n"
            f"• {get_link('suggestions')} ➔ Propose new features, channels, or ideas to improve the Estate.\n"
            f"• {get_link('report-a-member')} ➔ Report citizens breaking bylaws or engaging in toxic conduct."
        ),
        colour=0xC9A84C,
    )
    embeds.append(services_embed)

    # 13. Important Links Card
    footer_embed = discord.Embed(
        title="🔗  IMPORTANT LINKS",
        description=(
            f"• **Permanent Server Invite:** {config.SERVER_INVITE}\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📜 *We recommend pinning this message for quick reference at any time. Welcome to the Estate!*"
        ),
        colour=0xC9A84C,
    )
    footer_embed.set_footer(text="The Richmen's · Est. 2024")
    if config.RULES_BOTTOM_GIF:
        footer_embed.set_image(url=config.RULES_BOTTOM_GIF)
    embeds.append(footer_embed)

    for embed in embeds:
        await target.send(embed=embed)
    # Send raw invite link at the bottom so Discord renders the invite embed card widget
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

    # Section 1: Top GIF Banner
    if config.BOOST_PERKS_GIF:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=config.BOOST_PERKS_GIF)
        await target.send(embed=top_embed)

    # Section 2: Header Embed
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

    # Header GIF
    if config.BOOST_PERKS_GIF:
        top_embed = discord.Embed(colour=0xFF73FA)
        top_embed.set_image(url=config.BOOST_PERKS_GIF)
        await target.send(embed=top_embed)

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

    welcome_embed = discord.Embed(
        title="✨  WELCOME TO THE RICHMEN'S ESTATE  ✨",
        description=(
            "*You stand at the gates of one of Discord's most refined, premier, and luxury communities.*\n\n"
            "**The Richmen's Estate** is an exclusive, high-end sanctuary tailored specifically for gamers, broadcasters, content creators, and hardware setup enthusiasts who appreciate class and quality.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚜️  **WHAT AWAITS YOU INSIDE:**\n\n"
            "🎮  `GAMING HUB` — Elite GTA, Valorant, and Minecraft lobbies\n"
            "🎙️  `CREATOR INITIATIVE` — Spotlight, broadcasting, & live support\n"
            "🖥️  `THE BARONY` — Premium hardware displays & tech showcases\n"
            "🏆  `EXCLUSIVE EVENTS` — High-stakes tournaments & epic giveaways\n"
            "📈  `XP ASCENSION` — Dynamic ranking system (Castaway ➔ King)\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "👇 *Please review the sacred laws below to unlock your entrance.*"
        ),
        colour=0xC9A84C,
    )
    welcome_embed.set_footer(text="The Richmen's · Est. 2024")

    rules_embed = discord.Embed(
        title="⚜️  THE CONSTITUTION  ⚜️",
        description=(
            "*Welcome to The Richmen's Estate. Our community operates under a strict code of conduct to preserve class, respect, and luxury. By verifying, you pledge to uphold these laws.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    rules = [
        ("💎  Ⅰ.  RESPECT ALL MEMBERS", "Treat every gentleman and lady with dignity. Harassment, discrimination, toxic behavior, and targeted abuse of any kind will not be tolerated."),
        ("🔇  Ⅱ.  NO SPAM & FLOODING", "Maintain refined conversation. Do not flood chat with repetitive messages, excessive emojis, images, or mass mentions."),
        ("🔞  Ⅲ.  NO NSFW / EXPLICIT CONTENT", "The Estate maintains a clean, sophisticated environment. Sharing explicit, graphic, or adult content of any form is strictly forbidden."),
        ("📢  Ⅳ.  NO SELF-PROMOTION", "No advertising of other servers, social media, products, or channels without formal approval from the Board of Directors."),
        ("📜  Ⅴ.  FOLLOW DISCORD ToS", "All residents must adhere strictly to the Discord Terms of Service and Community Guidelines at all times."),
    ]
    for name, value in rules:
        rules_embed.add_field(name=name, value=value, inline=False)
    rules_embed.add_field(
        name="━━━━━━━━━━━━━━━━━━━━━━",
        value="📜 *Full rules are available in 📜・the-constitution after verification.*",
        inline=False,
    )
    rules_embed.set_footer(text="The Richmen's · Est. 2024")

    claim_ch = guild.get_channel(config.Channels.CLAIM_STATUS)
    claim_mention = claim_ch.mention if claim_ch else "💎・claim-your-status"
    verify_embed = discord.Embed(
        title="🔐  SECURE PASSAGEWAY",
        description=(
            "*Click the button below to authenticate your residency and unlock all estate channels.*\n\n"
            "⚠️ *By clicking Verify, you formally pledge to uphold The Constitution and its guidelines.*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "📌 **IMPORTANT RESIDENT MEMO:**\n"
            f"Once verified, make sure to claim your profile interests, platforms, regions, and ranks in {claim_mention} to fully customize your experience!"
        ),
        colour=0xC9A84C,
    )
    verify_embed.set_footer(text="The Richmen's · Est. 2024")

    await target.send(embed=welcome_embed)
    await target.send(embed=rules_embed)
    await target.send(embed=verify_embed, view=VerifyButton())


async def post_role_selection_panels(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send luxury role registration hub and interactive toggle views."""
    from cogs.roles import PANELS

    if config.ROLES_TOP_GIF:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=config.ROLES_TOP_GIF)
        await target.send(embed=top_embed)

    header = discord.Embed(
        title="⚜️  THE RESIDENT REGISTRY  ⚜️",
        description=(
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "*Welcome to the Estate registry. Define your identity, interests, platforms, regions, and credentials below. Your selections will customize your access, profile tags, and notifications across our luxury lounges.*\n\n"
            "📌  **ESSENTIAL GUIDANCE FOR RESIDENTS:**\n"
            "• **Interactions:** All buttons act as toggles. Click once to claim a role, click again to remove it.\n"
            "• **Exclusivity:** You may only claim **one Region, one Age, and one Gender** role at a time.\n"
            "• **Ranks Menu:** Activating any game title will auto-grant you the general `Gamer` role and pop up a temporary rank claim dashboard.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    header.set_footer(text="The Richmen's · Est. 2024")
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
        title="⚜️  THE SPOTLIGHT DIRECTORY  ⚜️",
        description=(
            "*Welcome to The Richmen's Spotlight. The Estate is proud to feature our premier content "
            "creators, broadcasters, and gaming legends. Below is the official directory of our "
            "resident creators. Step into their worlds, check out their live stats, and show your support!*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    embeds.append(dir_embed)

    for yt_id, name, discord_ch_id in CREATORS:
        ch_mention = f"<#{discord_ch_id}>" if discord_ch_id else "Not Configured"
        yt_url = f"https://www.youtube.com/channel/{yt_id}"
        slogan = CREATOR_SLOGANS.get(name, "A brand new video has landed! Check it out below.")
        stats = creator_stats.get(name, {"avatar": None, "subscribers": "N/A", "videos": "N/A"})
        subs = stats.get("subscribers", "N/A")
        vids = stats.get("videos", "N/A")

        creator_embed = discord.Embed(
            title=f"🎥  {name.upper()}",
            description=(
                f"*{slogan}*\n\n"
                f"📊  **CHANNEL STATISTICS**\n"
                f"• **Subscribers:** `{subs}`\n"
                f"• **Total Uploads:** `{vids}`\n\n"
                f"🌐  **ESTATE INTERACTION**\n"
                f"• **Notification Logs:** {ch_mention}\n"
                f"• **Direct Link:** [YouTube Channel]({yt_url})"
            ),
            colour=0xC9A84C,
        )
        if stats.get("avatar"):
            creator_embed.set_thumbnail(url=stats["avatar"])
        embeds.append(creator_embed)

    await target.send(embeds=embeds)


async def post_support_concierge(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send ticket concierge panel with interactive ticket creation button."""
    from cogs.tickets import OpenTicketButton

    ticket_embed = discord.Embed(
        title="🎫  Support Concierge",
        description=(
            "Need assistance from the estate staff?\n\n"
            "Click the button below to open a private support ticket.\n"
            "A staff member will attend to you shortly.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "Please keep one ticket open at a time."
        ),
        colour=0xC9A84C,
    )
    ticket_embed.set_footer(text="The Richmen's · Est. 2024")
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
    music_ch = guild.get_channel(config.Channels.MUSIC_COMMANDS)
    alerts_ch = guild.get_channel(config.Channels.BROADCAST_ALERTS)

    v_mention = verify_ch.mention if verify_ch else "#verify"
    r_mention = roles_ch.mention if roles_ch else "#claim-your-status"
    t_mention = tickets_ch.mention if tickets_ch else "#open-a-request"
    b_mention = boosts_ch.mention if boosts_ch else "#server-boosts"
    m_mention = music_ch.mention if music_ch else "#music-commands"
    a_mention = alerts_ch.mention if alerts_ch else "#broadcast-alerts"

    faq_embed = discord.Embed(
        title="❓  𝐓𝐇𝐄 𝐄𝐒𝐓𝐀𝐓𝐄 𝐅𝐑𝐄𝐐𝐔𝐄𝐍𝐓𝐋𝐘 𝐀𝐒𝐊𝐄𝐃 𝐐𝐔𝐄𝐒𝐓𝐈𝐎𝐍𝐒  ❓",
        description=(
            "*Welcome to the official Knowledgebase & FAQ directory of The Richmen's Estate. Before submitting an inquiry to the staff concierge, please review the common inquiries below.* \n\n"
            "━━━━━━━━━━━━━━━━━━━━━━"
        ),
        colour=0xC9A84C,
    )
    faq_embed.add_field(
        name="🔐 How do I gain full access to all estate channels?",
        value=f"Head directly to {v_mention} and click the **Verify** button. Once authenticated, your initial resident access is activated immediately.",
        inline=False,
    )
    faq_embed.add_field(
        name="💎 Where do I select my game roles, platforms, and regions?",
        value=f"Visit {r_mention}. Click any button to claim or toggle roles for games (GTA, Valorant, Minecraft), hardware platforms, regions, ping alerts, and identity credentials.",
        inline=False,
    )
    faq_embed.add_field(
        name="⚔️ How does the XP & Leveling progression system work?",
        value="Earn XP naturally by participating in text discussions within our primary halls. You start as a **Castaway (Lvl 0)** and climb through Deckhand, Rookie, Supernova, Vice Admiral, Fleet Admiral, Warlord, Yonko, and finally **The King of The Richmen's (Lvl 40)**.",
        inline=False,
    )
    faq_embed.add_field(
        name="🚀 What exclusive privileges do Server Boosters receive?",
        value=f"Estate boosters receive the prestigious **Patron** role, a 2x leveling XP boost, access to the exclusive `#💎・vault-chat`, custom nickname colors, and recognition on our Wall of Investors. See {b_mention} for details.",
        inline=False,
    )
    faq_embed.add_field(
        name="🎥 How do content creators get featured in Spotlight?",
        value=f"Active YouTubers and streamers can apply through {t_mention}. Verified creators receive live stream alerts in {a_mention}, dedicated directory cards, and Green Room access.",
        inline=False,
    )
    faq_embed.add_field(
        name="🎫 How do I contact the Estate Board or Moderation Staff?",
        value=f"If you encounter an issue or have a private matter, navigate to {t_mention} and click **Open Ticket**. A private desk will be created with our executive team.",
        inline=False,
    )
    faq_embed.add_field(
        name="📻 How do I control music and 24/7 radio streams?",
        value=f"Join any voice channel and send commands in {m_mention}. Our high-fidelity radio bots and audio controllers operate 24/7.",
        inline=False,
    )
    faq_embed.set_footer(text="The Richmen's Estate · Concierge Desk")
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
    """Send The Game Floor master briefing, directory, and LFG rules."""
    top_gif = config.RULES_TOP_GIF
    if top_gif:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=top_gif)
        await target.send(embed=top_embed)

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
        name="🚗  Ⅳ.  DEDICATED FRANCHISE SANCTUARIES",
        value=(
            f"Deep-dive into our dedicated game communities:\n"
            f"• **Los Santos Syndicate:** {gta_m} — Heists, businesses, car meets & Rockstar updates.\n"
            f"• **Radiant Arena:** {val_m} — Comp lineups, scrim coordination & crosshair setups.\n"
            f"• **The Builder's Guild:** {mc_m} — Megabuild showcases, redstone contraptions & survival seeds.\n"
            f"• *Claim your game title & competitive skill ranks directly in {roles_m}!*"
        ),
        inline=False,
    )

    embed.add_field(
        name="🎧  Ⅴ.  GAMING VOICE ROOM ETIQUETTE",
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

    bot_gif = config.RULES_BOTTOM_GIF
    if bot_gif:
        bot_embed = discord.Embed(colour=0xC9A84C)
        bot_embed.set_image(url=bot_gif)
        await target.send(embed=bot_embed)


async def post_house_rules_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send The Arcade & Casino official house rules, bot guide, and fair-play bylaws."""
    top_gif = config.RULES_TOP_GIF
    if top_gif:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=top_gif)
        await target.send(embed=top_embed)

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

    bot_gif = config.RULES_BOTTOM_GIF
    if bot_gif:
        bot_embed = discord.Embed(colour=0xC9A84C)
        bot_embed.set_image(url=bot_gif)
        await target.send(embed=bot_embed)


async def post_competition_handbook_embeds(target: discord.abc.Messageable, guild: discord.Guild) -> None:
    """Send The Grand Hall competition handbook, event guidelines, and tournament rules."""
    top_gif = config.BOOST_PERKS_GIF or config.RULES_TOP_GIF
    if top_gif:
        top_embed = discord.Embed(colour=0xC9A84C)
        top_embed.set_image(url=top_gif)
        await target.send(embed=top_embed)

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

    bot_gif = config.RULES_BOTTOM_GIF
    if bot_gif:
        bot_embed = discord.Embed(colour=0xC9A84C)
        bot_embed.set_image(url=bot_gif)
        await target.send(embed=bot_embed)


