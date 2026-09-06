# ============================================================
#  THE ARCHITECT BOT — cogs/channel_guide.py
#  /new — Channel Onboarding, Purpose Guide & Master Directory
#  Detailed welcoming guides for all public text & voice channels
# ============================================================

import logging
import asyncio
from datetime import datetime, timezone
import discord
from discord.ext import commands
import config
from config import Channels, Roles, Colours
from utils.checks import is_staff

log = logging.getLogger("architect")

# ── Master Catalog of Estate Public Categories, Text & Voice Channels ──

CATEGORIES = {
    "social_club": {
        "title": "The Social Club",
        "emoji": "🥂",
        "color": 0xC9A84C,
        "description": "The primary public gathering halls and casual voice parlours of the estate.",
        "text_channels": [
            {
                "id": Channels.LOUNGE,
                "name": "the-lounge",
                "emoji": "🥂",
                "purpose": "General socializing, introductions, daily conversation, and earning Rank XP.",
                "guidelines": "Keep conversations respectful and engaging. All verified citizens are welcome.",
            },
            {
                "id": Channels.RICH_MEMES,
                "name": "rich-memes",
                "emoji": "😂",
                "purpose": "Sharing internet humor, satirical memes, funny clips, and comedy.",
                "guidelines": "Humor only. Avoid political debates or toxic content.",
            },
            {
                "id": Channels.GALLERY,
                "name": "gallery",
                "emoji": "📸",
                "purpose": "High-resolution photography, creative visual art, travel shots, and aesthetic media.",
                "guidelines": "Visual media only. Include brief captions or equipment details where desired.",
            },
            {
                "id": Channels.OFF_THE_RECORD,
                "name": "off-the-record",
                "emoji": "🌍",
                "purpose": "Casual, unfiltered banter and side-discussions outside core server topics.",
                "guidelines": "Relaxed atmosphere, but estate conduct bylaws still apply.",
            },
            {
                "id": Channels.BUTLER_COMMANDS,
                "name": "butler-commands",
                "emoji": "🤖",
                "purpose": "Executing bot commands, economy checks, utility lookups, and leveling queries.",
                "guidelines": "Dedicated to bot interactions to keep general lounges clean from command spam.",
            },
            {
                "id": Channels.RANK_BOARD,
                "name": "rank-board",
                "emoji": "📊",
                "purpose": "Tracking citizen XP rankings, server leaderboards, and rank ascension milestones.",
                "guidelines": "Automated leaderboard notifications and rank status checks.",
            },
        ],
        "voice_channels": [
            {
                "id": Channels.VC_GRAND_LOUNGE,
                "name": "Grand Lounge",
                "emoji": "🔊",
                "purpose": "Large, open voice hall for group conversations, community hangouts, and general banter.",
                "capacity": "Unlimited capacity · Open to all citizens",
            },
            {
                "id": Channels.VC_AFTER_HOURS,
                "name": "After Hours",
                "emoji": "🔊",
                "purpose": "Late-night voice room for relaxed, low-key conversations after dark.",
                "capacity": "Open capacity · Chill nighttime vibe",
            },
            {
                "id": Channels.VC_SOLITARY_CHAIR,
                "name": "The Solitary Chair",
                "emoji": "🪑",
                "purpose": "Private individual focus room for listening to music, solo studying, or solitude.",
                "capacity": "Capacity: 1 user (Exclusive Focus)",
            },
            {
                "id": Channels.VC_CORNER_TABLE,
                "name": "The Corner Table",
                "emoji": "👥",
                "purpose": "Intimate duo voice table for 1-on-1 private conversations and pair hangouts.",
                "capacity": "Capacity: 2 users (Duo Booth)",
            },
            {
                "id": Channels.VC_CARD_TABLE,
                "name": "The Card Table",
                "emoji": "🎯",
                "purpose": "Small group voice room for gaming trios, quartets, or casual table talk.",
                "capacity": "Capacity: 4 users (Small Party)",
            },
            {
                "id": Channels.VC_PRIVATE_BOOTH,
                "name": "The Private Booth",
                "emoji": "🎲",
                "purpose": "Squad booth for medium parties, tabletop gaming, or co-op lobbies.",
                "capacity": "Capacity: 6 users (Squad Booth)",
            },
            {
                "id": Channels.VC_FAMILY_TABLE,
                "name": "The Family Table",
                "emoji": "👨‍👩‍👧‍👦",
                "purpose": "Medium-to-large community table for friendly multi-member discussions.",
                "capacity": "Capacity: 10 users (Community Table)",
            },
        ],
    },
    "vault": {
        "title": "The Vault",
        "emoji": "💎",
        "color": 0x9B59B6,
        "description": "Exclusive private sanctuary reserved for Server Boosters (Patrons) & VIP investors.",
        "text_channels": [
            {
                "id": Channels.VAULT_CHAT,
                "name": "vault-chat",
                "emoji": "💎",
                "purpose": "Private luxury lounge for Server Boosters, patrons, and high-tier contributors.",
                "guidelines": "High-fidelity discussion, custom role perks, and direct executive interactions.",
            },
            {
                "id": Channels.VAULT_PERKS,
                "name": "vault-perks",
                "emoji": "🎁",
                "purpose": "Detailed catalog of perks, multipliers, hoisted roles, and benefits unlocked by boosting.",
                "guidelines": "Informational guide for boosting benefits & 2x XP multipliers.",
            },
            {
                "id": Channels.SERVER_BOOSTS,
                "name": "server-boosts",
                "emoji": "🚀",
                "purpose": "Automated celebration bulletin honoring residents who invest boosts into the estate.",
                "guidelines": "Public recognition feed.",
            },
        ],
        "voice_channels": [
            {
                "id": Channels.VC_INNER_SANCTUM,
                "name": "The Inner Sanctum",
                "emoji": "💎",
                "purpose": "Ultra high-fidelity (384 Kbps) private voice sanctuary reserved for Server Boosters.",
                "capacity": "Booster / Patron Exclusive · Studio Quality Audio",
            },
        ],
    },
    "game_floor": {
        "title": "The Game Floor",
        "emoji": "🎮",
        "color": 0x3498DB,
        "description": "The central hub for gamers, squad coordination, industry news, and free game drops.",
        "text_channels": [
            {
                "id": Channels.GAME_FLOOR_GENERAL,
                "name": "game-floor-general",
                "emoji": "🎮",
                "purpose": "Multi-game discussions, sharing game clips, gaming gear, and general gaming chatter.",
                "guidelines": "All game platforms welcome (PC, Console, Mobile, Handheld).",
            },
            {
                "id": Channels.FIND_A_SQUAD,
                "name": "find-a-squad",
                "emoji": "🎯",
                "purpose": "Looking-For-Group (LFG) matchmaking to assemble parties, squads, and raid groups.",
                "guidelines": "Specify your game, platform, region, and team slots when posting.",
            },
            {
                "id": Channels.NEW_RELEASES_PUBLIC,
                "name": "new-releases",
                "emoji": "🆕",
                "purpose": "Automated real-time tracker for upcoming video game releases, trailers, and dates.",
                "guidelines": "Automated feed with discussions encouraged.",
            },
            {
                "id": Channels.GAMING_HEADLINES_PUBLIC,
                "name": "gaming-headlines",
                "emoji": "📰",
                "purpose": "Breaking news across the gaming industry, patch updates, and studio announcements.",
                "guidelines": "Real-time industry feeds from major publications.",
            },
            {
                "id": Channels.FREE_LOOT_PUBLIC,
                "name": "free-loot",
                "emoji": "🆓",
                "purpose": "Instant alerts for 100% free PC/console games (Epic Games, Steam giveaways, Prime Gaming).",
                "guidelines": "Never miss a free game claim — grab titles before promotional windows close.",
            },
            {
                "id": Channels.DEAL_ALERTS_PUBLIC,
                "name": "deal-alerts",
                "emoji": "💸",
                "purpose": "Curated tracker for major price drops, Humble Bundles, Steam sales, and hardware discounts.",
                "guidelines": "Verified discounts and price-tracking alerts.",
            },
        ],
        "voice_channels": [
            {
                "id": Channels.VC_GAME_FLOOR_LOUNGE,
                "name": "Game Floor Lounge",
                "emoji": "🔊",
                "purpose": "Open voice lounge for parties jumping between various games.",
                "capacity": "Open capacity · General Gaming",
            },
            {
                "id": Channels.VC_COMPETITIVE_SUITE,
                "name": "Competitive Suite",
                "emoji": "🎯",
                "purpose": "Low-latency voice room dedicated to ranked, scrims, and competitive matchmaking.",
                "capacity": "Low latency · Clear communication required",
            },
            {
                "id": Channels.VC_CASUAL_CORNER,
                "name": "Casual Corner",
                "emoji": "🕹️",
                "purpose": "Cozy voice room for party games, chill multiplayer, and casual gaming.",
                "capacity": "Casual & relaxed vibe",
            },
        ],
    },
    "setups": {
        "title": "The Setup Lounge",
        "emoji": "🖥️",
        "color": 0x1ABC9C,
        "description": "Showcase your battlestation, get build advice, and explore curated hardware shopping.",
        "text_channels": [
            {
                "id": Channels.SETUP_LOUNGE_INFO,
                "name": "setup-directory",
                "emoji": "📐",
                "purpose": "Overview and command manual for showcasing your battlestation using `/setup`.",
                "guidelines": "Review the submission rules before uploading your hardware workspace.",
            },
            {
                "id": Channels.GAMING_SETUPS,
                "name": "gaming-setups",
                "emoji": "🎮",
                "purpose": "Showcases of battle-ready, RGB-infused gaming rigs and immersive gaming stations.",
                "guidelines": "Include photos, specs, and display peripherals.",
            },
            {
                "id": Channels.OFFICE_SETUPS,
                "name": "office-setups",
                "emoji": "💼",
                "purpose": "Minimalist, ergonomic, productivity-focused home office and workstation layouts.",
                "guidelines": "Showcase cable management, monitor arms, and productivity accessories.",
            },
            {
                "id": Channels.CREATIVE_SETUPS,
                "name": "creative-setups",
                "emoji": "🎨",
                "purpose": "Content creator workstations, music studios, audio suites, and editing desks.",
                "guidelines": "Highlight microphones, studio monitors, cameras, and creative tools.",
            },
            {
                "id": Channels.POTATO_SETUPS,
                "name": "potato-setups",
                "emoji": "🥔",
                "purpose": "Budget workstations, retro setups, hilarious makeshift desks, and meme rigs.",
                "guidelines": "A lighthearted space celebrating creative budget builds.",
            },
            {
                "id": Channels.BATTLESTATION_SETUPS,
                "name": "battlestation-setups",
                "emoji": "🖥️",
                "purpose": "God-tier, custom water-cooled, ultra-premium battlestation masterpieces.",
                "guidelines": "Enthusiast-grade builds only. Highlight custom loops and architecture.",
            },
            {
                "id": Channels.SETUP_CHAT,
                "name": "setup-chat",
                "emoji": "💬",
                "purpose": "General chat discussing PC components, desk ergonomics, monitors, and peripherals.",
                "guidelines": "Discuss desk layouts, chair ergonomics, and upcoming hardware.",
            },
            {
                "id": Channels.SETUP_ADVICE,
                "name": "setup-advice",
                "emoji": "💡",
                "purpose": "Troubleshooting assistance, PC build part-lists, upgrade reviews, and cable routing tips.",
                "guidelines": "Ask hardware questions and get recommendations from community builders.",
            },
            {
                "id": Channels.SETUP_SHOPPING,
                "name": "setup-shopping-list",
                "emoji": "🛒",
                "purpose": "Curated hardware deals, community wishlists, monitor discounts, and component links.",
                "guidelines": "Share verified product links and discounted hardware.",
            },
        ],
        "voice_channels": [],
    },
    "music": {
        "title": "The Music Locker",
        "emoji": "🎵",
        "color": 0xE67E22,
        "description": "High-fidelity audio streaming, 24/7 themed radios, and Franklin Records music bot.",
        "text_channels": [
            {
                "id": Channels.MUSIC_COMMANDS_INFO,
                "name": "music-commands-info",
                "emoji": "🎵",
                "purpose": "Guide and cheat-sheet for Franklin Records (`/music`) and 24/7 radio bots.",
                "guidelines": "Read-only guide channel. Use `#music-commands` to execute playback requests.",
            },
            {
                "id": Channels.MUSIC_COMMANDS,
                "name": "music-commands",
                "emoji": "🎼",
                "purpose": "Jukebox command terminal to queue, skip, loop, and control music playback.",
                "guidelines": "Keep all music queue commands inside this channel.",
            },
        ],
        "voice_channels": [
            {
                "id": Channels.VC_LOUNGE_BEATS,
                "name": "Lounge Beats",
                "emoji": "🎶",
                "purpose": "24/7 curated chill and lofi radio station streaming non-stop relaxing beats.",
                "capacity": "24/7 Lofi Stream · Self-deafened bot",
            },
            {
                "id": Channels.VC_DROP_ZONE,
                "name": "The Drop Zone",
                "emoji": "🔊",
                "purpose": "24/7 high-octane electronic, hip-hop, and bass music radio.",
                "capacity": "24/7 Energetic Stream · Open Lounge",
            },
            {
                "id": Channels.VC_SOLO_BOOTH,
                "name": "Solo Booth",
                "emoji": "🎧",
                "purpose": "Private acoustic booth for solo listening or summoning Franklin Records privately.",
                "capacity": "Private Booth",
            },
        ],
    },
    "arcade": {
        "title": "The Arcade",
        "emoji": "🎰",
        "color": 0xF1C40F,
        "description": "Interactive bot minigames, virtual economy, anime RPG, and birthday celebrations.",
        "text_channels": [
            {
                "id": Channels.CASINO,
                "name": "casino",
                "emoji": "🎰",
                "purpose": "Virtual economy betting, slot machines, blackjack, and bankroll standings.",
                "guidelines": "Play virtual casino minigames without spamming public chat rooms.",
            },
            {
                "id": Channels.OWO,
                "name": "owo",
                "emoji": "👾",
                "purpose": "OwO bot animal collection, daily quests, zoo battling, and trading.",
                "guidelines": "Dedicated OwO commands room.",
            },
            {
                "id": Channels.SHIP,
                "name": "ship",
                "emoji": "🚢",
                "purpose": "Fun server affinity checks, matchmaking simulations, and couple compatibility tests.",
                "guidelines": "Playful compatibility commands.",
            },
            {
                "id": Channels.DANK_MEMER,
                "name": "dank-memer",
                "emoji": "🌿",
                "purpose": "Dank Memer virtual coin heists, item shop hunting, and meme currency minigames.",
                "guidelines": "Dedicated Dank Memer commands room.",
            },
            {
                "id": Channels.POKEMON,
                "name": "pokemon",
                "emoji": "🐾",
                "purpose": "Pokétwo wilderness catching, trading, leveling up your party, and gym battles.",
                "guidelines": "Catch spawning Pokémon and battle fellow trainers.",
            },
            {
                "id": Channels.TRUTH_OR_DARE,
                "name": "truth-or-dare",
                "emoji": "🎯",
                "purpose": "Interactive party game questions, icebreakers, and dares with other residents.",
                "guidelines": "Keep dares fun, respectful, and compliant with server rules.",
            },
            {
                "id": Channels.BIRTHDAY,
                "name": "birthdays",
                "emoji": "🎂",
                "purpose": "Community birthday registry, milestone announcements, and celebratory wishes.",
                "guidelines": "Register your birthday via `/birthday set` to receive estate birthday wishes.",
            },
        ],
        "voice_channels": [],
    },
    "franchises": {
        "title": "Game Franchises",
        "emoji": "🚗",
        "color": 0xE74C3C,
        "description": "Dedicated headquarters for GTA, Valorant, and Minecraft with dedicated feeds and VCs.",
        "text_channels": [
            {
                "id": Channels.GTA_NEWS,
                "name": "gta-news",
                "emoji": "📰",
                "purpose": "Automated Rockstar Games bulletins, GTA VI updates, and official announcements.",
                "guidelines": "Rockstar Games official news feed.",
            },
            {
                "id": Channels.GTA_WEEKLY_UPDATE,
                "name": "gta-weekly-update",
                "emoji": "📅",
                "purpose": "Weekly GTA Online bonus events, podium vehicle rotations, discounts, and multipliers.",
                "guidelines": "Updated every Thursday with the weekly Los Santos event.",
            },
            {
                "id": Channels.GTA_CHAT,
                "name": "gta-chat",
                "emoji": "💬",
                "purpose": "Los Santos heist coordination, car meets, vehicle showcases, and GTA discussions.",
                "guidelines": "Coordinate lobbies and crew operations.",
            },
            {
                "id": Channels.VALORANT_NEWS,
                "name": "valorant-news",
                "emoji": "📰",
                "purpose": "Riot Games patch notes, new agent drops, skin bundle reveals, and VCT esports alerts.",
                "guidelines": "Official Valorant news updates.",
            },
            {
                "id": Channels.VALORANT_CHAT,
                "name": "valorant-chat",
                "emoji": "💬",
                "purpose": "Valorant agent lineups, rank grind discussions, crosshair codes, and clips.",
                "guidelines": "Discuss matches and find duo/trio partners.",
            },
            {
                "id": Channels.MINECRAFT_PUBLIC,
                "name": "minecraft-news",
                "emoji": "📰",
                "purpose": "Mojang update logs, snapshot patch notes, and official Minecraft announcements.",
                "guidelines": "Official Minecraft version changelogs.",
            },
            {
                "id": Channels.MINECRAFT_CHAT,
                "name": "minecraft-chat",
                "emoji": "💬",
                "purpose": "Survival builds, redstone contraptions, server SMP coordination, and seeds.",
                "guidelines": "Share base coordinates and architectural designs.",
            },
        ],
        "voice_channels": [
            {
                "id": Channels.VC_GTA_ROOM,
                "name": "GTA Room",
                "emoji": "🔊",
                "purpose": "Dedicated voice room for GTA Online heists, missions, and open-world cruising.",
                "capacity": "Heist Comms",
            },
            {
                "id": Channels.VC_VALORANT_ROOM,
                "name": "Valorant Room",
                "emoji": "🔊",
                "purpose": "Low-ping tactical voice room for Valorant competitive 5-stacks and unrated lobbies.",
                "capacity": "Tactical Comms",
            },
            {
                "id": Channels.VC_MINECRAFT_ROOM,
                "name": "Minecraft Room",
                "emoji": "🔊",
                "purpose": "Relaxed voice lounge for survival sessions, building projects, and mining expeditions.",
                "capacity": "SMP Builders Lounge",
            },
        ],
    },
    "broadcast": {
        "title": "Broadcast House",
        "emoji": "🎙️",
        "color": 0x9B59B6,
        "description": "Creator studio facilities, live stream notifications, production chat, and recording booths.",
        "text_channels": [
            {
                "id": Channels.BROADCAST_ALERTS,
                "name": "broadcast-alerts",
                "emoji": "📡",
                "purpose": "Live stream bulletins automatically dispatched when estate creators go live.",
                "guidelines": "Catch Manket, KnownasDK, and TheOnlyBaddy whenever broadcasts commence.",
            },
            {
                "id": Channels.ON_AIR_CHAT,
                "name": "on-air-chat",
                "emoji": "💬",
                "purpose": "Live audience chat room to converse with creators during active streaming sessions.",
                "guidelines": "Real-time viewer discussion during ongoing streams.",
            },
            {
                "id": Channels.PRODUCTION_CHAT,
                "name": "production-chat",
                "emoji": "💬",
                "purpose": "Creator collaboration room for video editors, thumbnail designers, OBS, and gear.",
                "guidelines": "Discuss editing software, audio interfaces, lighting, and creator workflows.",
            },
        ],
        "voice_channels": [
            {
                "id": Channels.STREAM_GREEN_ROOM,
                "name": "Stream Green Room",
                "emoji": "⏳",
                "purpose": "Pre-stream staging voice room for creators and guests before going live.",
                "capacity": "Host & Guest Staging",
            },
            {
                "id": Channels.VC_LIVE_STAGE,
                "name": "Live Stage",
                "emoji": "🔴",
                "purpose": "Main public stage for community podcasts, guest AMAs, and broadcasted events.",
                "capacity": "Public Broadcast Stage",
            },
            {
                "id": Channels.VC_RECORDING_GREEN_ROOM,
                "name": "Recording Green Room",
                "emoji": "⏳",
                "purpose": "Pre-recording coordination lounge for audio/video project participants.",
                "capacity": "Pre-recording Coordination",
            },
            {
                "id": Channels.VC_RECORDING_BOOTH,
                "name": "Recording Booth",
                "emoji": "🎙️",
                "purpose": "Soundproof, high-bitrate voice channel for clean podcast and commentary capture.",
                "capacity": "Studio Recording Quality",
            },
        ],
    },
    "grand_hall": {
        "title": "The Grand Hall",
        "emoji": "🎉",
        "color": 0xC9A84C,
        "description": "Server-wide community tournaments, competitive games, stage events, and setup wars.",
        "text_channels": [
            {
                "id": Channels.EVENT_CALENDAR,
                "name": "event-calendar",
                "emoji": "📅",
                "purpose": "Master schedule of upcoming estate gaming nights, tournaments, and community stages.",
                "guidelines": "Check dates and times for upcoming server events.",
            },
            {
                "id": Channels.TOURNAMENTS,
                "name": "tournaments",
                "emoji": "🏆",
                "purpose": "Competitive tournament brackets, team registrations, rules, and prize pools.",
                "guidelines": "Official tournament announcements and match fixtures.",
            },
            {
                "id": Channels.GAME_NIGHTS,
                "name": "game-nights",
                "emoji": "🎮",
                "purpose": "Casual server party games (Among Us, Skribbl, Jackbox, Fall Guys, Roblox).",
                "guidelines": "Join community party game sessions every weekend.",
            },
            {
                "id": Channels.LIVE_EVENTS,
                "name": "live-events",
                "emoji": "🎙️",
                "purpose": "Announcements and summaries for estate stage shows, AMAs, and special ceremonies.",
                "guidelines": "Major server-wide gatherings.",
            },
            {
                "id": Channels.SETUP_WARS,
                "name": "setup-wars",
                "emoji": "🖥️",
                "purpose": "Community voting competitions to crown the finest battlestations of the month.",
                "guidelines": "Vote for your favorite battlestation builds.",
            },
            {
                "id": Channels.COMPETITION_RESULTS,
                "name": "competition-results",
                "emoji": "🏅",
                "purpose": "Official winners hall recording champions, trophy holders, and prize distributions.",
                "guidelines": "Permanent hall of fame.",
            },
            {
                "id": Channels.POLLS_AND_VOTES,
                "name": "polls-and-votes",
                "emoji": "📊",
                "purpose": "Community democracy polls on new server features, bot additions, and rule suggestions.",
                "guidelines": "Cast your vote to shape the future of the estate.",
            },
        ],
        "voice_channels": [
            {
                "id": Channels.VC_GRAND_HALL_STAGE,
                "name": "Grand Hall Stage",
                "emoji": "🎉",
                "purpose": "Massive community stage for server ceremonies, awards, and event broadcasts.",
                "capacity": "Audience Stage with Speaker Controls",
            },
        ],
    },
    "concierge": {
        "title": "Concierge & Gateways",
        "emoji": "🎫",
        "color": 0x16A085,
        "description": "Resident support, ticket creation, server FAQ, suggestions, and verification gates.",
        "text_channels": [
            {
                "id": Channels.SUPPORT,
                "name": "open-a-request",
                "emoji": "🎟️",
                "purpose": "Interactive portal to open a private ticket with estate staff for support.",
                "guidelines": "Click the button to spawn a private confidential ticket room.",
            },
            {
                "id": Channels.FAQ,
                "name": "faq",
                "emoji": "❓",
                "purpose": "Frequently Asked Questions covering roles, bots, levels, and estate navigation.",
                "guidelines": "Quick answers to common inquiries.",
            },
            {
                "id": Channels.SUGGESTIONS,
                "name": "suggestions",
                "emoji": "💡",
                "purpose": "Submit feature ideas, bot suggestions, and improvements for community voting.",
                "guidelines": "Use `/suggest` to create an official community suggestion card.",
            },
            {
                "id": Channels.REPORT_A_MEMBER,
                "name": "report-a-member",
                "emoji": "🐛",
                "purpose": "Confidential gateway to report rule violations or disruptive behavior directly to staff.",
                "guidelines": "Submit reports securely and privately.",
            },
            {
                "id": Channels.VERIFY,
                "name": "verify",
                "emoji": "🔐",
                "purpose": "Security checkpoint where newcomers authenticate to gain full citizen access.",
                "guidelines": "Click the green button to verify your account and unlock the server.",
            },
            {
                "id": Channels.CLAIM_STATUS,
                "name": "claim-your-status",
                "emoji": "💎",
                "purpose": "Select your notification pings, gaming titles, hardware platforms, and regional roles.",
                "guidelines": "Interactive dropdowns to customize your citizen profile.",
            },
        ],
        "voice_channels": [],
    },
}


# ── Embed Builders ──────────────────────────────────────────

def build_master_welcome_embed(guild: discord.Guild) -> discord.Embed:
    """Builds the primary welcome header embed for the /new master directory."""
    embed = discord.Embed(
        title="🏰  WELCOME TO THE RICHMEN'S ESTATE — MASTER DIRECTORY",
        description=(
            "👋 **Greetings and welcome to The Richmen's Estate!**\n\n"
            "Whether you have just crossed through the estate gates or are an established resident, "
            "this directory outlines every public text hall and voice lounge across our sanctuary, "
            "explaining exactly what each channel is designed for.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "### 🧭  How to Explore\n"
            "• Use the **dropdown selector below** to inspect any wing of the estate.\n"
            "• Learn where to chat, share media, play bot minigames, coordinate squads, or relax in voice.\n"
            "• Every channel has been engineered for organized, luxury community interaction.\n\n"
            "👑  *From Stranger to King — your journey through the empire begins here.*"
        ),
        colour=Colours.GOLD,
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="The Richmen's Estate · Onboarding & Navigation", icon_url=guild.icon.url if guild.icon else None)
    return embed


def build_category_embed(guild: discord.Guild, cat_key: str) -> discord.Embed:
    """Builds a luxury breakdown embed for a specific category showing its text & VC channels."""
    cat = CATEGORIES.get(cat_key)
    if not cat:
        return discord.Embed(title="Category Not Found", colour=Colours.DANGER)

    embed = discord.Embed(
        title=f"{cat['emoji']}  {cat['title'].upper()}",
        description=f"*{cat['description']}*\n\n━━━━━━━━━━━━━━━━━━━━━━",
        colour=cat.get("color", Colours.GOLD),
        timestamp=datetime.now(timezone.utc),
    )

    # 1. Text Channels Section
    text_channels = cat.get("text_channels", [])
    if text_channels:
        text_lines = []
        for ch_data in text_channels:
            ch_id = ch_data["id"]
            ch_obj = guild.get_channel(ch_id)
            link_str = f"<#{ch_id}>" if ch_obj else f"`#{ch_data['name']}`"
            text_lines.append(
                f"• {link_str} ➔ **{ch_data['purpose']}**\n"
                f"  *Etiquette: {ch_data['guidelines']}*"
            )
        embed.add_field(
            name="💬  Public Text Halls",
            value="\n\n".join(text_lines),
            inline=False,
        )

    # 2. Voice Lounges Section
    voice_channels = cat.get("voice_channels", [])
    if voice_channels:
        vc_lines = []
        for vc_data in voice_channels:
            vc_id = vc_data["id"]
            vc_obj = guild.get_channel(vc_id)
            vc_mention = f"<#{vc_id}>" if vc_obj else f"🔊 **{vc_data['name']}**"
            vc_lines.append(
                f"• {vc_mention} (`{vc_data['capacity']}`)\n"
                f"  ➔ *{vc_data['purpose']}*"
            )
        embed.add_field(
            name="🎙️  Voice Lounges & Parlours",
            value="\n\n".join(vc_lines),
            inline=False,
        )

    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text=f"The Richmen's Estate · {cat['title']} Directory", icon_url=guild.icon.url if guild.icon else None)
    return embed


def build_channel_intro_embed(guild: discord.Guild, channel: discord.abc.GuildChannel) -> discord.Embed:
    """Builds a dedicated luxury welcome & purpose card specifically for the given channel."""
    # Find metadata in catalog
    matched_data = None
    matched_cat = None
    for cat_key, cat in CATEGORIES.items():
        for ch in cat.get("text_channels", []):
            if ch["id"] == channel.id or ch["name"] == channel.name.lower().replace("・", ""):
                matched_data = ch
                matched_cat = cat
                break
        if matched_data:
            break

    if not matched_data:
        # Generic fallback based on channel properties
        purpose_str = channel.topic if getattr(channel, "topic", None) else "Public discussion and community engagement."
        guidelines_str = "Keep conversation respectful, constructive, and compliant with The Constitution."
        cat_title = channel.category.name if channel.category else "The Estate"
        emoji = "💬"
    else:
        purpose_str = matched_data["purpose"]
        guidelines_str = matched_data["guidelines"]
        cat_title = matched_cat["title"]
        emoji = matched_data["emoji"]

    embed = discord.Embed(
        title=f"{emoji}  Welcome to #{channel.name}!",
        description=(
            f"👋 **Hi and welcome to {channel.mention}!**\n\n"
            f"This room is an official public wing of **{cat_title}** inside **The Richmen's Estate**.\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "### 📌  What This Channel Is For\n"
            f"➔ **{purpose_str}**\n\n"
            "### 📜  Room Guidelines & Etiquette\n"
            f"• *{guidelines_str}*\n"
            "• For overall estate conduct, refer to [#the-constitution](https://discord.com/channels/"
            f"{guild.id}/{Channels.CONSTITUTION}).\n"
            "• To execute bot commands, head over to [#butler-commands](https://discord.com/channels/"
            f"{guild.id}/{Channels.BUTLER_COMMANDS}).\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "👑  *Enjoy your stay and make yourself at home in the estate!*"
        ),
        colour=Colours.GOLD,
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text=f"The Richmen's Estate · #{channel.name}", icon_url=guild.icon.url if guild.icon else None)
    return embed


# ── Interactive UI Components ───────────────────────────────

class ChannelDirectoryDropdown(discord.ui.Select):

    def __init__(self, guild: discord.Guild):
        options = [
            discord.SelectOption(
                label="Master Overview",
                value="master",
                description="Return to the main estate welcome overview",
                emoji="🏰",
                default=True,
            )
        ]
        for key, cat in CATEGORIES.items():
            options.append(
                discord.SelectOption(
                    label=cat["title"][:100],
                    value=key,
                    description=cat["description"][:100],
                    emoji=cat["emoji"],
                )
            )

        super().__init__(
            placeholder="Select an Estate Wing / Category to inspect...",
            min_values=1,
            max_values=1,
            options=options,
        )
        self.guild = guild

    async def callback(self, interaction: discord.Interaction):
        selected = self.values[0]
        # Update defaults
        for opt in self.options:
            opt.default = (opt.value == selected)

        if selected == "master":
            embed = build_master_welcome_embed(self.guild)
        else:
            embed = build_category_embed(self.guild, selected)

        await interaction.response.edit_message(embed=embed, view=self.view)


class ChannelDirectoryView(discord.ui.View):

    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=600)
        self.add_item(ChannelDirectoryDropdown(guild))


# ── Slash Command Cog ───────────────────────────────────────

class ChannelGuideCog(commands.Cog):

    def __init__(self, bot: discord.Bot):
        self.bot = bot

    new_group = discord.SlashCommandGroup(
        name="new",
        description="Estate channel onboarding, directories, and welcoming guides.",
    )

    @new_group.command(
        name="directory",
        description="Display the Master Estate Directory detailing all public text and voice channels.",
    )
    async def directory(
        self,
        ctx: discord.ApplicationContext,
        category: discord.Option(
            str,
            "Specific category to display immediately",
            choices=[
                discord.OptionChoice(name="Master Welcome Overview", value="master"),
                discord.OptionChoice(name="🥂 The Social Club", value="social_club"),
                discord.OptionChoice(name="💎 The Vault (Boosters)", value="vault"),
                discord.OptionChoice(name="🎮 The Game Floor", value="game_floor"),
                discord.OptionChoice(name="🖥️ The Setup Lounge", value="setups"),
                discord.OptionChoice(name="🎵 The Music Locker", value="music"),
                discord.OptionChoice(name="🎰 The Arcade (Minigames)", value="arcade"),
                discord.OptionChoice(name="🚗 Franchises (GTA/Valo/MC)", value="franchises"),
                discord.OptionChoice(name="🎙️ Broadcast House", value="broadcast"),
                discord.OptionChoice(name="🎉 The Grand Hall (Events)", value="grand_hall"),
                discord.OptionChoice(name="🎫 Concierge & Gateways", value="concierge"),
            ],
            required=False,
            default="master",
        ),
        mode: discord.Option(
            str,
            "Interactive dropdown or post all categories at once",
            choices=["Interactive Dropdown", "Post All Categories"],
            required=False,
            default="Interactive Dropdown",
        ),
        ephemeral: discord.Option(
            bool,
            "Whether only you can see this message (default: False)",
            required=False,
            default=False,
        ),
    ) -> None:
        await ctx.defer(ephemeral=ephemeral)

        if mode == "Post All Categories":
            # Send master welcome header first
            master_embed = build_master_welcome_embed(ctx.guild)
            await ctx.respond(embed=master_embed, ephemeral=ephemeral)

            # Send each category embed sequentially
            for cat_key in CATEGORIES.keys():
                cat_embed = build_category_embed(ctx.guild, cat_key)
                await ctx.followup.send(embed=cat_embed, ephemeral=ephemeral)
                await asyncio.sleep(0.4)
        else:
            # Interactive dropdown mode
            if category == "master":
                embed = build_master_welcome_embed(ctx.guild)
            else:
                embed = build_category_embed(ctx.guild, category)

            view = ChannelDirectoryView(ctx.guild)
            # Pre-select category if specified
            for opt in view.children[0].options:
                opt.default = (opt.value == category)

            await ctx.respond(embed=embed, view=view, ephemeral=ephemeral)

    @new_group.command(
        name="channel",
        description="Post a welcoming introduction card explaining what this channel is used for.",
    )
    async def channel_welcome(
        self,
        ctx: discord.ApplicationContext,
        target_channel: discord.Option(
            discord.TextChannel,
            "Channel to introduce (default: current channel)",
            required=False,
        ),
        ephemeral: discord.Option(
            bool,
            "Whether only you can see this message (default: False)",
            required=False,
            default=False,
        ),
    ) -> None:
        target = target_channel or ctx.channel
        await ctx.defer(ephemeral=ephemeral)

        embed = build_channel_intro_embed(ctx.guild, target)

        if target_channel and target_channel.id != ctx.channel.id:
            # Post directly into target channel if staff wants to deploy it there
            try:
                await target_channel.send(embed=embed)
                await ctx.respond(f"✅ Welcoming introduction card successfully posted to {target.mention}.", ephemeral=True)
            except discord.Forbidden:
                await ctx.respond(f"❌ Missing permissions to send message in {target.mention}.", ephemeral=True)
        else:
            await ctx.respond(embed=embed, ephemeral=ephemeral)

    @new_group.command(
        name="refresh",
        description="Purge and republish the welcoming introduction card or directory for a channel. Staff only.",
    )
    @is_staff()
    async def channel_refresh(
        self,
        ctx: discord.ApplicationContext,
        target_channel: discord.Option(
            discord.TextChannel,
            "Channel to purge and re-post introduction in (default: current channel)",
            required=False,
        ),
    ) -> None:
        target = target_channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            await ctx.respond("❌ This command must be executed targeting a text channel.", ephemeral=True)
            return

        await ctx.defer(ephemeral=True)

        try:
            await target.purge(limit=100)
            await asyncio.sleep(1.0)

            guide_ch_id = Channels.GUIDE
            if target.id == guide_ch_id:
                master_embed = build_master_welcome_embed(ctx.guild)
                view = ChannelDirectoryView(ctx.guild)
                await target.send(embed=master_embed, view=view)
            else:
                embed = build_channel_intro_embed(ctx.guild, target)
                await target.send(embed=embed)

            await ctx.respond(f"✅ Successfully refreshed channel guide in {target.mention}.", ephemeral=True)
        except discord.Forbidden:
            await ctx.respond(f"❌ Missing permissions to purge or post in {target.mention}.", ephemeral=True)
        except Exception as e:
            await ctx.respond(f"❌ Error refreshing channel {target.mention}: {e}", ephemeral=True)


def setup(bot: discord.Bot):
    bot.add_cog(ChannelGuideCog(bot))
