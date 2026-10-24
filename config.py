# ============================================================
#  THE ARCHITECT BOT — config.py
#  Single source of truth for all IDs and settings.
#  All values loaded from .env — never hardcode here.
# ============================================================

import os
import discord
from dotenv import load_dotenv

load_dotenv()

def _int(key: str, default: int = 0) -> int:
    raw = os.getenv(key, str(default))
    if not raw:
        return default
    # Strip inline comments e.g. "12345 # comment" or " # comment"
    clean = raw.split("#")[0].strip()
    return int(clean) if clean.isdigit() else default



def resolve_tenor_url(url: str) -> str:
    """
    If the URL is a standard Tenor web page (e.g. tenor.com/view/...),
    fetches the HTML page to find and extract the direct GIF image URL.
    Returns the original URL if it's already a direct link or if resolution fails.
    """
    if not url:
        return ""
    url = url.strip()
    if "tenor.com/view/" in url:
        try:
            import urllib.request
            import re
            
            # Send a request with a standard user-agent so Tenor doesn't block it
            headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
            req = urllib.request.Request(url, headers=headers)
            
            # Open and read the first 100KB of the page (where meta tags are located)
            with urllib.request.urlopen(req, timeout=3) as response:
                html = response.read(102400).decode('utf-8', errors='ignore')
                
            # Search for og:image or direct gif meta tag specifically
            # to avoid grabbing related/recommended gifs from the sidebar.
            match = re.search(r'<meta\s+property=["\']og:image["\']\s+content=["\'](https://media\.tenor\.com/[^"\']+\.gif)["\']', html)
            if match:
                return match.group(1)
                
            match = re.search(r'<meta\s+name=["\']twitter:image["\']\s+content=["\'](https://media\.tenor\.com/[^"\']+\.gif)["\']', html)
            if match:
                return match.group(1)
                
            # Ultimate fallback to any direct gif matching the domain
            match = re.search(r'https://media\.tenor\.com/[^"\']+\.gif', html)
            if match:
                return match.group(0)
        except Exception:
            pass
    return url


# ── Discord Core ──────────────────────────────────────────────
TOKEN:    str = os.getenv("DISCORD_TOKEN", "")
GUILD_ID: int = _int("GUILD_ID")
PREFIX:   str = os.getenv("BOT_PREFIX", "!")
SERVER_INVITE: str = os.getenv("SERVER_INVITE_URL", "")
APPEALS_SERVER_INVITE: str = os.getenv("APPEALS_SERVER_INVITE", "")
RENDER_SHARED_APPS: int = _int("RENDER_SHARED_APPS", 1)
RENDER_API_KEY: str = os.getenv("RENDER_API_KEY", "").strip()
RENDER_API_KEY_MAIN: str = os.getenv("RENDER_API_KEY_MAIN", "").strip() or os.getenv("RENDER_API_KEY_1", "").strip()
RENDER_API_KEY_SECONDARY: str = os.getenv("RENDER_API_KEY_SECONDARY", "").strip() or os.getenv("RENDER_API_KEY_2", "").strip()
RENDER_API_KEY_BADDY: str = os.getenv("RENDER_API_KEY_BADDY", "").strip() or os.getenv("RENDER_API_KEY_3", "").strip()
RENDER_API_KEY_MICHEAL: str = os.getenv("RENDER_API_KEY_MICHEAL", "").strip() or os.getenv("RENDER_API_KEY_MICHAEL", "").strip() or os.getenv("RENDER_API_KEY_4", "").strip()

RENDER_SERVICE_ID_MAIN: str = os.getenv("RENDER_SERVICE_ID_MAIN", "").strip() or os.getenv("RENDER_SERVICE_ID_1", "").strip()
RENDER_SERVICE_ID_SECONDARY: str = os.getenv("RENDER_SERVICE_ID_SECONDARY", "").strip() or os.getenv("RENDER_SERVICE_ID_2", "").strip()
RENDER_SERVICE_ID_BADDY: str = os.getenv("RENDER_SERVICE_ID_BADDY", "").strip() or os.getenv("RENDER_SERVICE_ID_3", "").strip()
RENDER_SERVICE_ID_MICHEAL: str = os.getenv("RENDER_SERVICE_ID_MICHEAL", "").strip() or os.getenv("RENDER_SERVICE_ID_MICHAEL", "").strip() or os.getenv("RENDER_SERVICE_ID_4", "").strip()

FAILOVER_AUTO_SUSPEND: bool = os.getenv("FAILOVER_AUTO_SUSPEND", "false").lower() in ("true", "1", "yes")


# ── Channels ──────────────────────────────────────────────────
class Channels:
    GRAND_ENTRANCE   = _int("CHANNEL_WELCOME")
    CONSTITUTION     = _int("CHANNEL_RULES")
    LOUNGE           = _int("CHANNEL_GENERAL")
    CLAIM_STATUS     = _int("CHANNEL_ROLES")
    RANK_BOARD       = _int("CHANNEL_RANK_BOARD")
    BUTLER_COMMANDS  = _int("CHANNEL_BUTLER_COMMANDS")
    INCIDENT_LOGS    = _int("CHANNEL_INCIDENT_LOGS")
    REPORTS_INBOX    = _int("CHANNEL_REPORTS_INBOX")
    CONCIERGE_LOGS   = _int("CHANNEL_CONCIERGE_LOGS")
    ESTATE_ANALYTICS = _int("CHANNEL_ESTATE_ANALYTICS")
    ROLE_LOGS        = _int("CHANNEL_ROLE_LOGS")
    VOICE_LOGS       = _int("CHANNEL_VOICE_LOGS")
    INVITE_LOGS      = _int("CHANNEL_INVITE_LOGS")
    BOT_LOGS         = _int("CHANNEL_BOT_LOGS")
    BOT_STATUS       = _int("CHANNEL_BOT_STATUS")
    STARBOARD        = _int("CHANNEL_STARBOARD")
    SUGGESTIONS      = _int("CHANNEL_SUGGESTIONS")
    SUPPORT          = _int("CHANNEL_SUPPORT")
    VERIFY           = _int("CHANNEL_VERIFY")
    VERIFY_LOGS      = _int("CHANNEL_VERIFY_LOGS")
    BIRTHDAY         = _int("CHANNEL_BIRTHDAY")
    SPOTLIGHT        = _int("CHANNEL_SPOTLIGHT")
    MUSIC_COMMANDS        = _int("CHANNEL_MUSIC_COMMANDS")
    MUSIC_COMMANDS_INFO   = _int("CHANNEL_MUSIC_COMMANDS_INFO")
    GTA_WEEKLY       = _int("GTA_WEEKLY_CHANNEL_ID")
    GTA_NORMAL       = _int("GTA_NORMAL_CHANNEL_ID")
    VALO_RAW         = _int("VALO_RAW_CHANNEL_ID")
    FREE_LOOT_RAW    = _int("FREE_LOOT_RAW_CHANNEL_ID")
    MINECRAFT_RAW    = _int("MINECRAFT_RAW_CHANNEL_ID")
    MINECRAFT_PUBLIC = _int("CHANNEL_MINECRAFT_NEWS_PUBLIC")
    DEAL_ALERTS_RAW  = _int("DEAL_ALERTS_RAW_CHANNEL_ID")
    NEW_RELEASES_RAW = _int("NEW_RELEASES_RAW_CHANNEL_ID")
    GAMING_HEADLINES_RAW = _int("GAMING_HEADLINES_RAW_CHANNEL_ID")
    FREE_LOOT_PUBLIC = _int("CHANNEL_FREE_LOOT_PUBLIC")
    DEAL_ALERTS_PUBLIC = _int("CHANNEL_DEAL_ALERTS_PUBLIC")
    NEW_RELEASES_PUBLIC = _int("CHANNEL_NEW_RELEASES_PUBLIC")
    GAMING_HEADLINES_PUBLIC = _int("CHANNEL_GAMING_HEADLINES_PUBLIC")
    GAMING_SETUPS       = _int("CHANNEL_GAMING_SETUPS")
    OFFICE_SETUPS       = _int("CHANNEL_OFFICE_SETUPS")
    CREATIVE_SETUPS     = _int("CHANNEL_CREATIVE_SETUPS")
    POTATO_SETUPS       = _int("CHANNEL_POTATO_SETUPS")
    BATTLESTATION_SETUPS = _int("CHANNEL_BATTLESTATION_SETUPS")
    SETUP_CHAT          = _int("CHANNEL_SETUP_CHAT")
    SETUP_ADVICE        = _int("CHANNEL_SETUP_ADVICE")
    SETUP_SHOPPING      = _int("CHANNEL_SETUP_SHOPPING")
    SETUP_LOUNGE_INFO   = _int("CHANNEL_SETUP_LOUNGE_INFO")
    RICH_MEMES           = _int("CHANNEL_RICH_MEMES")
    GALLERY              = _int("CHANNEL_GALLERY")
    OFF_THE_RECORD       = _int("CHANNEL_OFF_THE_RECORD")
    ON_AIR_CHAT          = _int("CHANNEL_ON_AIR_CHAT")
    PRODUCTION_CHAT      = _int("CHANNEL_PRODUCTION_CHAT")
    GIVEAWAY_RULES       = _int("CHANNEL_GIVEAWAY_RULES") or _int("CHANNEL_TERMS_OF_ENTRY") or _int("CHANNEL_GIVEAWAY_ANNOUNCEMENTS")
    ACTIVE_GIVEAWAYS     = _int("CHANNEL_ACTIVE_GIVEAWAYS")
    PAST_WINNERS         = _int("CHANNEL_PAST_WINNERS")
    CASINO               = _int("CHANNEL_CASINO")
    OWO                  = _int("CHANNEL_OWO")
    SHIP                 = _int("CHANNEL_SHIP")
    DANK_MEMER           = _int("CHANNEL_DANK_MEMER")
    POKEMON              = _int("CHANNEL_POKEMON")
    TRUTH_OR_DARE        = _int("CHANNEL_TRUTH_OR_DARE")
    EVENT_CALENDAR       = _int("CHANNEL_EVENT_CALENDAR")
    TOURNAMENTS          = _int("CHANNEL_TOURNAMENTS")
    GAME_NIGHTS          = _int("CHANNEL_GAME_NIGHTS")
    LIVE_EVENTS          = _int("CHANNEL_LIVE_EVENTS")
    SETUP_WARS           = _int("CHANNEL_SETUP_WARS")
    COMPETITION_RESULTS  = _int("CHANNEL_COMPETITION_RESULTS")
    POLLS_AND_VOTES      = _int("CHANNEL_POLLS_AND_VOTES")
    FAQ                  = _int("CHANNEL_FAQ")
    REPORT_A_MEMBER      = _int("CHANNEL_REPORT_A_MEMBER")
    VAULT_CHAT           = _int("CHANNEL_VAULT_CHAT")
    VAULT_PERKS          = _int("CHANNEL_VAULT_PERKS")
    SERVER_BOOSTS        = _int("CHANNEL_SERVER_BOOSTS")
    ESTATE_NEWS          = _int("CHANNEL_ESTATE_NEWS")
    ESTATE_GUIDE         = _int("CHANNEL_ESTATE_GUIDE")
    ANNOUNCEMENTS        = _int("CHANNEL_ANNOUNCEMENTS")
    BROADCAST_ALERTS     = _int("CHANNEL_BROADCAST_ALERTS")
    STREAM_GREEN_ROOM    = _int("CHANNEL_STREAM_GREEN_ROOM")
    GUIDE                = _int("CHANNEL_ESTATE_GUIDE")
    GAME_BRIEFING        = _int("CHANNEL_GAME_BRIEFING")
    ARCADE_HOUSE_RULES   = _int("CHANNEL_ARCADE_HOUSE_RULES")
    COMPETITION_HANDBOOK = _int("CHANNEL_COMPETITION_HANDBOOK")

    # Additional Public Text Channels
    GAME_FLOOR_GENERAL   = _int("CHANNEL_GAME_FLOOR_GENERAL")
    FIND_A_SQUAD         = _int("CHANNEL_FIND_A_SQUAD")
    GTA_NEWS             = _int("CHANNEL_GTA_NEWS")
    GTA_WEEKLY_UPDATE    = _int("CHANNEL_GTA_WEEKLY_UPDATE")
    GTA_CHAT             = _int("CHANNEL_GTA_CHAT")
    VALORANT_NEWS        = _int("CHANNEL_VALORANT_NEWS")
    VALORANT_CHAT        = _int("CHANNEL_VALORANT_CHAT")
    MINECRAFT_CHAT       = _int("CHANNEL_MINECRAFT_CHAT")

    # Public Voice Lounges & Special Voice Rooms
    VC_GRAND_LOUNGE          = _int("VC_GRAND_LOUNGE")
    VC_AFTER_HOURS           = _int("VC_AFTER_HOURS")
    VC_SOLITARY_CHAIR        = _int("VC_SOLITARY_CHAIR")
    VC_CORNER_TABLE          = _int("VC_CORNER_TABLE")
    VC_CARD_TABLE            = _int("VC_CARD_TABLE")
    VC_PRIVATE_BOOTH         = _int("VC_PRIVATE_BOOTH")
    VC_FAMILY_TABLE          = _int("VC_FAMILY_TABLE")
    VC_INNER_SANCTUM         = _int("VC_INNER_SANCTUM")
    VC_GAME_FLOOR_LOUNGE     = _int("VC_GAME_FLOOR_LOUNGE")
    VC_COMPETITIVE_SUITE     = _int("VC_COMPETITIVE_SUITE")
    VC_CASUAL_CORNER         = _int("VC_CASUAL_CORNER")
    VC_LOUNGE_BEATS          = _int("VC_LOUNGE_BEATS")
    VC_DROP_ZONE             = _int("VC_DROP_ZONE")
    VC_SOLO_BOOTH            = _int("VC_SOLO_BOOTH")
    VC_GTA_ROOM              = _int("VC_GTA_ROOM")
    VC_VALORANT_ROOM         = _int("VC_VALORANT_ROOM")
    VC_MINECRAFT_ROOM        = _int("VC_MINECRAFT_ROOM")
    VC_LIVE_STAGE            = _int("VC_LIVE_STAGE")
    VC_RECORDING_GREEN_ROOM  = _int("VC_RECORDING_GREEN_ROOM")
    VC_RECORDING_BOOTH       = _int("VC_RECORDING_BOOTH")
    VC_GRAND_HALL_STAGE      = _int("VC_GRAND_HALL_STAGE")

# ── Roles ─────────────────────────────────────────────────────
class Roles:
    # Default / Gate
    GENTLEMEN  = _int("ROLE_GENTLEMEN")
    SETUP_CHAMPION = _int("ROLE_SETUP_CHAMPION")
    STRANGER   = _int("ROLE_STRANGER")
    VERIFIED   = _int("ROLE_GENTLEMEN")  # same as Gentlemen post-verify
    PATRON     = _int("ROLE_PATRON")

    # Rank progression
    CASTAWAY      = _int("ROLE_CASTAWAY")
    DECKHAND      = _int("ROLE_DECKHAND")
    CABIN_BOY     = _int("ROLE_CABIN_BOY")
    ROOKIE        = _int("ROLE_ROOKIE")
    SUPERNOVA     = _int("ROLE_SUPERNOVA")
    VICE_ADMIRAL  = _int("ROLE_VICE_ADMIRAL")
    FLEET_ADMIRAL = _int("ROLE_FLEET_ADMIRAL")
    WARLORD       = _int("ROLE_WARLORD")
    YONKO         = _int("ROLE_YONKO")
    KING          = _int("ROLE_KING")

    # Staff hierarchy
    GODFATHER   = _int("ROLE_GODFATHER")
    UNDERBOSS   = _int("ROLE_UNDERBOSS")
    CONSIGLIERE = _int("ROLE_CONSIGLIERE")
    LAWYER      = _int("ROLE_LAWYER")
    ENFORCER    = _int("ROLE_ENFORCER")
    SOLDIER     = _int("ROLE_SOLDIER")
    ASSOCIATE   = _int("ROLE_ASSOCIATE")
    PROSPECT    = _int("ROLE_PROSPECT")

    # Interest
    GAMER        = _int("ROLE_GAMER")
    GTA          = _int("ROLE_GTA")
    VALORANT     = _int("ROLE_VALORANT")
    MINECRAFT    = _int("ROLE_MINECRAFT")
    COD          = _int("ROLE_COD")
    APEX         = _int("ROLE_APEX")
    CS           = _int("ROLE_CS")
    FORTNITE     = _int("ROLE_FORTNITE")
    ROCKET_LEAGUE = _int("ROLE_ROCKET_LEAGUE")
    OVERWATCH    = _int("ROLE_OVERWATCH")
    BROADCASTER  = _int("ROLE_BROADCASTER")
    CREATOR      = _int("ROLE_CREATOR")
    SETUP_BARON  = _int("ROLE_SETUP_BARON")

    # Platform
    PC           = _int("ROLE_PC")
    PLAYSTATION  = _int("ROLE_PLAYSTATION")
    XBOX         = _int("ROLE_XBOX")
    NINTENDO     = _int("ROLE_NINTENDO")
    MAC          = _int("ROLE_MAC")
    LINUX        = _int("ROLE_LINUX")
    MOBILE       = _int("ROLE_MOBILE")
    HANDHELD     = _int("ROLE_HANDHELD")

    # Region
    EASTERN        = _int("ROLE_EASTERN")
    EUROPEAN       = _int("ROLE_EUROPEAN")
    WESTERN        = _int("ROLE_WESTERN")
    SOUTHERN       = _int("ROLE_SOUTHERN")
    AFRICAN        = _int("ROLE_AFRICAN")
    MIDDLE_EASTERN = _int("ROLE_MIDDLE_EASTERN")
    PACIFIC        = _int("ROLE_PACIFIC")

    # Ping
    PING_ANNOUNCEMENTS = _int("ROLE_PING_ANNOUNCEMENTS")
    PING_PRIZES        = _int("ROLE_PING_PRIZES")
    PING_CREATORS      = _int("ROLE_PING_CREATORS")
    PING_EVENTS        = _int("ROLE_PING_EVENTS")
    PING_TOURNAMENTS   = _int("ROLE_PING_TOURNAMENTS")

    # Age
    ADULT = _int("ROLE_18_PLUS")
    MINOR = _int("ROLE_18_MINUS")

    # Gender
    GENDER_MALE   = _int("ROLE_GENDER_MALE")
    GENDER_FEMALE = _int("ROLE_GENDER_FEMALE")
    GENDER_OTHER  = _int("ROLE_GENDER_OTHER")

    # Game Rank Roles - GTA
    GTA_NOOB         = _int("ROLE_GTA_NOOB")
    GTA_ROOKIE       = _int("ROLE_GTA_ROOKIE")
    GTA_STREET_RACER = _int("ROLE_GTA_STREET_RACER")
    GTA_HUSTLER      = _int("ROLE_GTA_HUSTLER")
    GTA_GANGSTER     = _int("ROLE_GTA_GANGSTER")
    GTA_KINGPIN      = _int("ROLE_GTA_KINGPIN")
    GTA_CRIME_LORD   = _int("ROLE_GTA_CRIME_LORD")
    GTA_VETERAN      = _int("ROLE_GTA_VETERAN")

    # Game Rank Roles - Valorant
    VAL_IRON      = _int("ROLE_VAL_IRON")
    VAL_PLASTIC   = _int("ROLE_VAL_PLASTIC")
    VAL_BRONZE    = _int("ROLE_VAL_BRONZE")
    VAL_SILVER    = _int("ROLE_VAL_SILVER")
    VAL_GOLD      = _int("ROLE_VAL_GOLD")
    VAL_PLATINUM  = _int("ROLE_VAL_PLATINUM")
    VAL_DIAMOND   = _int("ROLE_VAL_DIAMOND")
    VAL_ASCENDANT = _int("ROLE_VAL_ASCENDANT")
    VAL_IMMORTAL  = _int("ROLE_VAL_IMMORTAL")
    VAL_RADIANT   = _int("ROLE_VAL_RADIANT")

    # Game Rank Roles - Minecraft
    MC_WOODCUTTER   = _int("ROLE_MC_WOODCUTTER")
    MC_MINER        = _int("ROLE_MC_MINER")
    MC_SMELTER      = _int("ROLE_MC_SMELTER")
    MC_FIGHTER      = _int("ROLE_MC_FIGHTER")
    MC_FARMER       = _int("ROLE_MC_FARMER")
    MC_BUILDER      = _int("ROLE_MC_BUILDER")
    MC_ENCHANTER    = _int("ROLE_MC_ENCHANTER")
    MC_DIAMOND_LORD = _int("ROLE_MC_DIAMOND_LORD")
    MC_OVERLORD     = _int("ROLE_MC_OVERLORD")

# ── Level → Role Mapping ──────────────────────────────────────
LEVEL_ROLES: dict[int, tuple[int, str]] = {
    0:  (Roles.CASTAWAY,      "Castaway"),
    1:  (Roles.DECKHAND,      "Deckhand"),
    5:  (Roles.CABIN_BOY,     "Cabin Boy"),
    10: (Roles.ROOKIE,        "Rookie"),
    15: (Roles.SUPERNOVA,     "Supernova"),
    20: (Roles.VICE_ADMIRAL,  "Vice Admiral"),
    25: (Roles.FLEET_ADMIRAL, "Fleet Admiral"),
    30: (Roles.WARLORD,       "Warlord"),
    35: (Roles.YONKO,         "Yonko"),
    40: (Roles.KING,          "The King of The Richmen's"),
}

ALL_RANK_ROLES: list[int] = [v[0] for v in LEVEL_ROLES.values()]

# ── Staff Role Sets ───────────────────────────────────────────
ALL_STAFF = {
    Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
    Roles.LAWYER, Roles.ENFORCER, Roles.SOLDIER,
    Roles.ASSOCIATE, Roles.PROSPECT,
}
MOD_AND_ABOVE = {
    Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
    Roles.LAWYER, Roles.ENFORCER,
}
SENIOR_MOD = {
    Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
    Roles.LAWYER, Roles.ENFORCER,
}
ADMIN = {Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE, Roles.LAWYER}
SENIOR_ADMIN = {Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE}
FULL_ADMIN = {Roles.GODFATHER, Roles.UNDERBOSS}
MOD = {
    Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
    Roles.LAWYER, Roles.ENFORCER, Roles.SOLDIER,
}
JUNIOR_MOD = {
    Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
    Roles.LAWYER, Roles.ENFORCER, Roles.SOLDIER, Roles.ASSOCIATE,
}

STAFF_ROLE_NAMES = {
    "The Godfather", "The Underboss", "The Consigliere",
    "The Lawyer", "The Enforcer", "The Soldier",
    "The Associate", "The Prospect",
}

# ── XP Settings ───────────────────────────────────────────────
class XP:
    COOLDOWN_SECONDS = _int("XP_COOLDOWN_SECONDS", 60)
    MIN_PER_MESSAGE  = _int("XP_PER_MESSAGE_MIN", 15)
    MAX_PER_MESSAGE  = _int("XP_PER_MESSAGE_MAX", 25)

# ── YouTube ───────────────────────────────────────────────────
class YouTube:
    API_KEY                 = os.getenv("YOUTUBE_API_KEY", "")
    ICON_URL                = os.getenv("YOUTUBE_ICON_URL", "")
    CHANNEL_MANKET          = os.getenv("YT_CHANNEL_MANKET", "UCLTASR5-UYLlxXIGiEshyuQ")
    CHANNEL_KNOWNASDK       = os.getenv("YT_CHANNEL_KNOWNASDK", "UCpjFU3q7B4E8TpuiYrsESig")
    CHANNEL_THEONLYBADDY    = os.getenv("YT_CHANNEL_THEONLYBADDY", "UCgk6IAfSNJnSMbAcCVMMDjg")
    CHANNEL_CHEESEBURGLAR   = os.getenv("YT_CHANNEL_CHEESEBURGLAR", os.getenv("YT_CHANNEL_ZACHEESEBURGLAR", "UCXJUt_996x0KwiHENcIXoFA"))
    CHANNEL_ZACHEESEBURGLAR = CHANNEL_CHEESEBURGLAR
    DISCORD_MANKET          = _int("DISCORD_CH_MANKET")
    DISCORD_KNOWNASDK       = _int("DISCORD_CH_KNOWNASDK")
    DISCORD_THEONLYBADDY    = _int("DISCORD_CH_THEONLYBADDY")
    DISCORD_CHEESEBURGLAR   = _int("DISCORD_CH_CHEESEBURGLAR") or _int("DISCORD_CH_ZACHEESEBURGLAR")
    DISCORD_ZACHEESEBURGLAR = DISCORD_CHEESEBURGLAR
    USER_MANKET             = _int("DISCORD_USER_MANKET", 0)
    USER_KNOWNASDK          = _int("DISCORD_USER_KNOWNASDK", 0)
    USER_THEONLYBADDY       = _int("DISCORD_USER_THEONLYBADDY", 0)
    USER_CHEESEBURGLAR      = _int("DISCORD_USER_CHEESEBURGLAR", 0) or _int("DISCORD_USER_ZACHEESEBURGLAR", 0)
    USER_ZACHEESEBURGLAR    = USER_CHEESEBURGLAR

# ── Brand Colours ─────────────────────────────────────────────
class Colours:
    GOLD       = 0xC9A84C
    DARK_GOLD  = 0x8B6914
    MINT_TEAL  = 0x4ECDC4
    SUCCESS    = 0x2ECC71
    WARNING    = 0xF39C12
    DANGER     = 0xE74C3C
    INFO       = 0x3498DB
    DARK       = 0x1A1A2E

EMBED_FOOTER      = os.getenv("EMBED_FOOTER", "The Richmen's · Est. 2024")
EMBED_FOOTER_ICON = os.getenv("EMBED_FOOTER_ICON", "")
DATABASE_URL      = os.getenv("DATABASE_URL", "")

# ── Banners & GIFs ────────────────────────────────────────────
DEFAULT_RULES_TOP_GIF = "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExbWs2YzJweXhzc2l5OTF6a2xpbnBkdDFxbDFqcG93czZqbHl1dGR0ZyZlcD12MV9naWZzX3NlYXJjaCZjdD1n/hqwEfwktDpy5GpwrkK/giphy.gif"
DEFAULT_RULES_MIDDLE_GIF = "https://media0.giphy.com/media/v1.Y2lkPTc5MGI3NjExeHg0b2xwZWU3dDA0c3p1eGk5enFxcmEwYW1kNHIzYzFqbGczc3V1MSZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/f5OABJjvJ4UecQwIfg/giphy.gif"
DEFAULT_RULES_BOTTOM_GIF = "https://media4.giphy.com/media/v1.Y2lkPTc5MGI3NjExbmwwZDZzcXl0NmppdzgzdmVkaGZvOWM0YW1wY2E5OHJ4Z3JjaDZueSZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/eOe9eHCdVmtym1EKd9/giphy.gif"
DEFAULT_WELCOME_DM_GIF = "https://media3.giphy.com/media/v1.Y2lkPTc5MGI3NjExZjBhaWRqMHFvYmFqYjN2cW8xYWQ4ZTkzaHZqam9ncnBjbjhnc3JoNCZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/hgsPEyU4B3wZ8nffCi/giphy.gif"
DEFAULT_WELCOME_GIF = "https://media.giphy.com/media/v1.Y2lkPWVjZjA1ZTQ3MGRkcnBtODlneW5oc2lmcmY4OWxjYWsxcHQ4c2VuOTBtZmFweHZseSZlcD12MV9naWZzX3NlYXJjaCZjdD1n/uQoRcPz7qNlmXhNRAq/giphy.gif"
DEFAULT_VERIFY_TOP_GIF = "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExbWs2YzJweXhzc2l5OTF6a2xpbnBkdDFxbDFqcG93czZqbHl1dGR0ZyZlcD12MV9naWZzX3NlYXJjaCZjdD1n/DSxKEQoQix9hC/giphy.gif"
DEFAULT_ROLES_TOP_GIF = "https://media.giphy.com/media/v1.Y2lkPWVjZjA1ZTQ3b3A1bW16enR5c2kzdGZ2OGoxMXJxZnJmeGlzZjhucGw0bG40ZWM0YyZlcD12MV9naWZzX3NlYXJjaCZjdD1n/T7Qx28nEdo9NK/giphy.gif"
DEFAULT_ROLES_BOTTOM_GIF = "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExdnVieW42YXNyaW8yd21hZmE1ZGpoemRzejFka2dmYjBhZ2JwN3N1ZiZlcD12MV9naWZzX3NlYXJjaCZjdD1n/SEaKNxJgOfU76/giphy.gif"
DEFAULT_SPOTLIGHT_TOP_GIF = "https://media2.giphy.com/media/v1.Y2lkPTc5MGI3NjExcXRib3RndXZyd3hycDZwbTZlaGYxYWMwczJzN2VmNmY4bXppZTltdiZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/pe5ROJKVXwADEPxRIf/giphy.gif"
DEFAULT_BOOST_PERKS_GIF = "https://media1.giphy.com/media/v1.Y2lkPTc5MGI3NjExd2RvdTRyOW43dWN3eTdyZ2p2cGhrMnV2dHpxeWFhbzBhYmhyeGtkYiZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/L2z7dnOduqEow/giphy.gif"
DEFAULT_BOT_ONLINE_GIF = "https://media1.giphy.com/media/v1.Y2lkPTc5MGI3NjExaXoyMmwxeHQ5dzZyYXdoeDdjemFajaeXU5W0c3Q5OWh6aSZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/uQoRcPz7qNlmXhNRAq/giphy.gif"

RULES_TOP_GIF: str = resolve_tenor_url(os.getenv("RULES_TOP_GIF", DEFAULT_RULES_TOP_GIF))
RULES_BOTTOM_GIF: str = resolve_tenor_url(os.getenv("RULES_BOTTOM_GIF", DEFAULT_RULES_BOTTOM_GIF))
WELCOME_DM_GIF: str = resolve_tenor_url(os.getenv("WELCOME_DM_GIF", DEFAULT_WELCOME_DM_GIF))
WELCOME_GIF: str = resolve_tenor_url(os.getenv("WELCOME_GIF", DEFAULT_WELCOME_GIF))
VERIFY_TOP_GIF: str = resolve_tenor_url(os.getenv("VERIFY_TOP_GIF", DEFAULT_VERIFY_TOP_GIF))
ROLES_TOP_GIF: str = resolve_tenor_url(os.getenv("ROLES_TOP_GIF", DEFAULT_ROLES_TOP_GIF)) 
ROLES_BOTTOM_GIF: str = resolve_tenor_url(os.getenv("ROLES_BOTTOM_GIF", DEFAULT_ROLES_BOTTOM_GIF)) 
RULES_MIDDLE_GIF: str = resolve_tenor_url(os.getenv("RULES_MIDDLE_GIF", DEFAULT_RULES_MIDDLE_GIF)) 
SPOTLIGHT_TOP_GIF: str = resolve_tenor_url(os.getenv("SPOTLIGHT_TOP_GIF", DEFAULT_SPOTLIGHT_TOP_GIF)) 
BOOST_PERKS_GIF: str = resolve_tenor_url(os.getenv("BOOST_PERKS_GIF", DEFAULT_BOOST_PERKS_GIF))
BOT_ONLINE_GIF: str = resolve_tenor_url(os.getenv("BOT_ONLINE_GIF", DEFAULT_BOT_ONLINE_GIF))

# ── Dynamic Random GIF Pool ──────────────────────────────────
# Curated luxury anime GIF pool for member welcomes & dispatches
_env_random_gifs = os.getenv("RANDOM_GIFS", "")
_default_random_gifs = (
    "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExdnh5N2o1aTFkeW44cWV4MDJtMThqbGY2Y2NoY3d4ajN5ZWtoZnBodiZlcD12MV9naWZzX3NlYXJjaCZjdD1n/q8ld8Sk7WWyY0/giphy.gif,"
    "https://media.giphy.com/media/v1.Y2lkPWVjZjA1ZTQ3Z3Q3Mmhpb2UzMzhya2JzY2xndHljbGo4czJqZDVzbDI0NGszNmltYiZlcD12MV9naWZzX3NlYXJjaCZjdD1n/6YI7OKi61KmrzGkLkx/giphy.gif,"
    "https://media.giphy.com/media/v1.Y2lkPWVjZjA1ZTQ3Z3Q3Mmhpb2UzMzhya2JzY2xndHljbGo4czJqZDVzbDI0NGszNmltYiZlcD12MV9naWZzX3NlYXJjaCZjdD1n/z8499G57Bne3m/giphy.gif"
)
RANDOM_GIFS: list[str] = [
    resolve_tenor_url(u.strip()) for u in (_env_random_gifs or _default_random_gifs).split(",") if u.strip()
]

def get_random_gif() -> str:
    """Return a random luxury anime GIF from the curated pool."""
    import random
    return random.choice(RANDOM_GIFS) if RANDOM_GIFS else (WELCOME_GIF or "")

# ── Dynamic Estate Luxury Quotes Pool ────────────────────────
ESTATE_QUOTES: list[str] = [
    # Luxury, Class & High Society
    "Class is not demanding respect, it's simply commanding it.",
    "Elegance is not about being noticed, it's about being remembered.",
    "Wealth is not about having a lot of money; it's about having endless options.",
    "True luxury is owning your time, your peace, and your circle.",
    "Money talks, but true wealth whispers.",
    "Simplicity is the keynote of all true elegance.",
    "Quality is remembered long after the price is forgotten.",
    "Style is a way to say who you are without having to speak.",
    "A gentleman is simply a patient wolf in a bespoke suit.",
    "Luxury is not a necessity, but surrounding oneself with excellence is.",
    "Dress for the empire you are building, not the estate you currently have.",
    "Poise is the art of staying composed while the world trembles around you.",
    "Sophistication is having everything to say, but choosing silence.",

    # Empire, Power & Sovereignty
    "Every empire begins with a single step into the right room.",
    "Power is not given, it is taken.",
    "The crown is heavy, but we wear it with effortless grace.",
    "Silence is the language of kings; action is their decree.",
    "An empire is not built in a day, but every single day builds the empire.",
    "A lion doesn't concern himself with the opinions of sheep.",
    "Greatness isn't handed out at the gates; it is earned in the arena.",
    "Build an empire so vast that your presence is felt before you even arrive.",
    "We do not play the game; we write the bylaws of the board.",
    "Control your mind and you control the room. Control the room and you rule the empire.",
    "Kings don't compete with kings; they forge alliances and conquer horizons.",
    "The world is a stage, and we are here to rule every act.",
    "He who fears nothing can be conquered by no one.",
    "Never reveal your next move until the board is already won.",
    "To lead the orchestra, you must turn your back to the crowd.",
    "Respect is earned, loyalty is returned, and status is permanent.",

    # Ambition, Discipline & Achievement
    "Success isn't owned. It's leased, and rent is due every single day.",
    "Work until your idols become your peers, and your peers become your rivals.",
    "The richest people in the world build networks; everyone else looks for work.",
    "Comfort is the ultimate enemy of monumental achievement.",
    "Work in silence until your empire makes the noise.",
    "In the middle of difficulty lies the gateway to opportunity.",
    "Those at the peak of the mountain didn't fall there.",
    "Do not go where the path leads; go where there is no path and leave an estate.",
    "Legends are not born from circumstance; they are forged through legacy.",
    "The secret of getting ahead is simply having the nerve to begin.",
    "Dream in private, execute in silence, and let the results command attention.",
    "Discipline is choosing between what you want now and what you want most.",
    "The standard you walk past is the standard you accept.",
    "Fortune favours the bold, but legacy favours the disciplined.",
    "Never mistake a pause for a retreat; a calculated move requires patience.",
    "Small circles create large fortunes.",

    # Loyalty, Brotherhood & Honor
    "Surround yourself only with those whose ambition matches your hunger.",
    "Loyalty isn't just a virtue on the estate; it is our highest currency.",
    "A tight circle guarantees unbreakable trust.",
    "You are the reflection of the company you keep and the standards you uphold.",
    "Stand firm with those who stood with you when the foundation was bare stone.",
    "Honor above pride, loyalty above personal ambition.",
    "Real wealth is having brothers who would go to war for your vision.",
    "From a humble stranger to an undisputed king — the ascent begins now.",
    "Your reputation is your armor; never let a crack form in its steel.",
    "Time is the only asset that money cannot buy back; invest it like pure gold."
]

_recent_quotes: list[str] = []

def get_random_quote() -> str:
    """Return a random luxury empire quote, preventing consecutive duplicates."""
    import random
    global _recent_quotes
    available = [q for q in ESTATE_QUOTES if q not in _recent_quotes]
    if not available:
        available = ESTATE_QUOTES
        _recent_quotes = []
    chosen = random.choice(available)
    _recent_quotes.append(chosen)
    if len(_recent_quotes) > 10:
        _recent_quotes.pop(0)
    return chosen

# ── News Webhooks ─────────────────────────────────────────────
class NewsWebhooks:
    GTA        = os.getenv("WEBHOOK_GTA_NEWS", "")
    VALORANT   = os.getenv("WEBHOOK_VALORANT_NEWS", "")
    MINECRAFT  = os.getenv("WEBHOOK_MINECRAFT_NEWS", "")
    GTA_WEEKLY = os.getenv("WEBHOOK_GTA_WEEKLY", "")

# ── GTA V 24/7 Radio Station Music Bots ───────────────────────
class RadioStations:
    # Station 1: Radio Los Santos (Modern Hip-Hop & Rap)
    RADIO_LOS_SANTOS = {
        "id": "radio_los_santos",
        "name": "Radio Los Santos",
        "freq": "106.1 FM",
        "host": "Big Boy",
        "genre": "Modern Hip-Hop & Rap",
        "colour": 0xE67E22,  # Warm Amber / Orange
        "logo_url": os.getenv("RADIO_LOS_SANTOS_LOGO_URL", ""),
        "token": os.getenv("RADIO_LOS_SANTOS_TOKEN", ""),
        "channel_id": _int("RADIO_LOS_SANTOS_VC"),
        "vc_search": ["lounge beats", "radio los santos"],
    }

    # Station 2: West Coast Classics (Golden Era 80s/90s West Coast)
    WEST_COAST_CLASSICS = {
        "id": "west_coast_classics",
        "name": "West Coast Classics",
        "freq": "95.6 FM",
        "host": "DJ Pooh",
        "genre": "Golden Era 90s West Coast",
        "colour": 0x3498DB,  # Cool Blue
        "logo_url": os.getenv("RADIO_WEST_COAST_CLASSICS_LOGO_URL", ""),
        "token": os.getenv("WEST_COAST_CLASSICS_TOKEN", ""),
        "channel_id": _int("WEST_COAST_CLASSICS_VC"),
        "vc_search": ["the drop zone", "drop zone", "west coast classics"],
    }

    # Station 3: Non-Stop-Pop FM (Pop, Dance & 80s/90s/00s Hits)
    NON_STOP_POP_FM = {
        "id": "non_stop_pop_fm",
        "name": "Non-Stop-Pop FM",
        "freq": "100.7 FM",
        "host": "Cara Delevingne",
        "genre": "Pop, Dance & Hits",
        "colour": 0xE91E63,  # Hot Pink / Magenta
        "logo_url": os.getenv("RADIO_NON_STOP_POP_FM_LOGO_URL", ""),
        "token": os.getenv("NON_STOP_POP_FM_TOKEN", ""),
        "channel_id": _int("NON_STOP_POP_FM_VC"),
        "vc_search": ["solo booth", "non stop pop fm"],
    }

    ALL_STATIONS = [
        RADIO_LOS_SANTOS,
        WEST_COAST_CLASSICS,
        NON_STOP_POP_FM,
    ]


# ── Franklin Records (Anywhere Music Bot) ─────────────────────
FRANKLIN_RECORDS_TOKEN: str = os.getenv("FRANKLIN_RECORDS_TOKEN", "")
FRANKLIN_RECORDS_LOGO_URL: str = os.getenv("FRANKLIN_RECORDS_LOGO_URL", "")


# ============================================================
# Dynamic Name-to-ID Resolver
# Automatically discovers channel and role IDs from the Discord Guild
# if they are missing from environment variables / .env.
# ============================================================

def _clean_name(name: str) -> str:
    """Normalize channel or role name for flexible fuzzy matching."""
    import re
    # Preserve '+' and '-' for 18+ and 18- specifically
    name = re.sub(r'\b18\+', '18 plus', name)
    name = re.sub(r'\b18\-', '18 minus', name)
    # Replace hyphens, dashes, and underscores with spaces so channels like 'free-loot' become 'free loot'
    name = name.replace("-", " ").replace("_", " ")
    cleaned = re.sub(r'[^\w\s]', ' ', name.lower()).strip()
    return re.sub(r'\s+', ' ', cleaned)

# Explicit alias table for Channels attributes
CHANNEL_ALIASES: dict[str, list[str]] = {
    "GRAND_ENTRANCE": ["grand entrance", "welcome", "entrance"],
    "CONSTITUTION": ["constitution", "rules", "server rules"],
    "LOUNGE": ["lounge", "general", "general chat"],
    "CLAIM_STATUS": ["claim status", "roles", "self roles"],
    "RANK_BOARD": ["rank board", "leaderboard"],
    "BUTLER_COMMANDS": ["butler commands", "bot commands"],
    "INCIDENT_LOGS": ["incident logs", "mod logs"],
    "REPORTS_INBOX": ["reports inbox", "reports"],
    "CONCIERGE_LOGS": ["concierge logs"],
    "ESTATE_ANALYTICS": ["estate analytics"],
    "ROLE_LOGS": ["role logs"],
    "VOICE_LOGS": ["voice logs"],
    "INVITE_LOGS": ["invite logs"],
    "BOT_LOGS": ["bot logs"],
    "BOT_STATUS": ["bot status"],
    "STARBOARD": ["starboard"],
    "SUGGESTIONS": ["suggestions"],
    "SUPPORT": ["support", "tickets"],
    "VERIFY": ["verify", "verification"],
    "VERIFY_LOGS": ["verify logs", "verification logs"],
    "MUSIC_COMMANDS": ["the deck", "music commands"],
    "MUSIC_COMMANDS_INFO": ["the playbook", "playbook", "music commands info", "music info", "music directory"],
    "SETUP_LOUNGE_INFO": ["setup lounge info", "setup directory", "setup info"],
    "SETUP_SHOPPING": ["setup shopping list", "setup shopping"],
    "FAQ": ["faq", "frequently asked questions"],
    "GIVEAWAY_RULES": ["giveaway rules", "terms of entry", "giveaway announcements", "prize room codex"],
    "GAME_BRIEFING": ["game briefing", "the briefing", "briefing"],
    "ARCADE_HOUSE_RULES": ["arcade house rules", "house rules"],
    "COMPETITION_HANDBOOK": ["competition handbook", "event handbook", "handbook"],
    "GTA_NORMAL": ["gta news raw", "gta normal raw", "gta normal"],
    "GTA_NEWS": ["gta news"],
    "GTA_WEEKLY": ["gta weekly raw", "gta weekly"],
    "GTA_WEEKLY_UPDATE": ["gta weekly update", "gta weekly"],
    "VALO_RAW": ["valorant news raw", "valo news raw", "valo raw"],
    "VALORANT_NEWS": ["valorant news", "valo news"],
    "MINECRAFT_RAW": ["minecraft news raw", "minecraft raw"],
    "MINECRAFT_PUBLIC": ["minecraft news"],
    "NEW_RELEASES_RAW": ["new releases raw"],
    "NEW_RELEASES_PUBLIC": ["new releases"],
    "FREE_LOOT_RAW": ["free loot raw"],
    "FREE_LOOT_PUBLIC": ["free loot"],
    "GAMING_HEADLINES_RAW": ["gaming headlines raw"],
    "GAMING_HEADLINES_PUBLIC": ["gaming headlines"],
    "DEAL_ALERTS_RAW": ["deal alerts raw"],
    "DEAL_ALERTS_PUBLIC": ["deal alerts"],
    "VC_GRAND_LOUNGE": ["grand lounge"],
    "VC_AFTER_HOURS": ["after hours"],
    "VC_SOLITARY_CHAIR": ["solitary chair"],
    "VC_CORNER_TABLE": ["corner table"],
    "VC_CARD_TABLE": ["card table"],
    "VC_PRIVATE_BOOTH": ["private booth"],
    "VC_FAMILY_TABLE": ["family table"],
    "VC_INNER_SANCTUM": ["inner sanctum"],
    "VC_GAME_FLOOR_LOUNGE": ["game floor lounge"],
    "VC_COMPETITIVE_SUITE": ["competitive suite"],
    "VC_CASUAL_CORNER": ["casual corner"],
    "VC_LOUNGE_BEATS": ["lounge beats"],
    "VC_DROP_ZONE": ["drop zone"],
    "VC_SOLO_BOOTH": ["solo booth"],
    "VC_GTA_ROOM": ["gta room"],
    "VC_VALORANT_ROOM": ["valorant room"],
    "VC_MINECRAFT_ROOM": ["minecraft room"],
    "VC_LIVE_STAGE": ["live stage"],
    "VC_RECORDING_GREEN_ROOM": ["recording green room"],
    "VC_RECORDING_BOOTH": ["recording booth"],
    "VC_GRAND_HALL_STAGE": ["grand hall stage"],
    "STREAM_GREEN_ROOM": ["stream green room", "green room"],
    "BROADCAST_ALERTS": ["broadcast alerts", "broadcast-alerts", "live broadcast alerts", "broadcast alerts channel"],
}

# Explicit alias table for Roles attributes
ROLE_ALIASES: dict[str, list[str]] = {
    # Default / Gate
    "GENTLEMEN": ["gentlemen", "verified", "gentleman"],
    "SETUP_CHAMPION": ["champion", "setup champion"],
    "STRANGER": ["stranger", "unverified"],
    "PATRON": ["patron"],

    # Staff hierarchy
    "GODFATHER": ["godfather", "the godfather"],
    "UNDERBOSS": ["underboss", "the underboss"],
    "CONSIGLIERE": ["consigliere", "the consigliere"],
    "LAWYER": ["lawyer", "the lawyer"],
    "ENFORCER": ["enforcer", "the enforcer"],
    "SOLDIER": ["soldier", "the soldier"],
    "ASSOCIATE": ["associate", "the associate"],
    "PROSPECT": ["prospect", "the prospect"],

    # Rank progression (Level 0 - 40)
    "CASTAWAY": ["level 0 castaway", "castaway"],
    "DECKHAND": ["level 1 deckhand", "deckhand"],
    "CABIN_BOY": ["level 5 cabin boy", "cabin boy"],
    "ROOKIE": ["level 10 rookie"],
    "SUPERNOVA": ["level 15 supernova", "supernova"],
    "VICE_ADMIRAL": ["level 20 vice admiral", "vice admiral"],
    "FLEET_ADMIRAL": ["level 25 fleet admiral", "fleet admiral"],
    "WARLORD": ["level 30 warlord", "warlord"],
    "YONKO": ["level 35 yonko", "yonko"],
    "KING": ["level 40 the king of the richmen s", "the king of the richmen s", "king"],

    # Interest / Games
    "GAMER": ["gamer"],
    "GTA": ["grand theft auto", "gta"],
    "VALORANT": ["valorant", "valo"],
    "MINECRAFT": ["minecraft"],
    "COD": ["call of duty", "cod", "warzone"],
    "APEX": ["apex legends", "apex"],
    "CS": ["counter strike", "counter-strike", "cs2", "csgo", "cs"],
    "FORTNITE": ["fortnite"],
    "ROCKET_LEAGUE": ["rocket league", "rl"],
    "OVERWATCH": ["overwatch", "ow2"],
    "BROADCASTER": ["broadcaster", "the broadcaster"],
    "CREATOR": ["creator"],
    "SETUP_BARON": ["setup baron", "the setup baron"],

    # Platform
    "PC": ["pc master race", "pc"],
    "PLAYSTATION": ["playstation nation", "playstation", "ps"],
    "XBOX": ["xbox legion", "xbox"],
    "NINTENDO": ["nintendo empire", "nintendo"],
    "MAC": ["mac society", "mac", "apple"],
    "LINUX": ["linux order", "linux"],
    "MOBILE": ["mobile clan", "mobile"],
    "HANDHELD": ["handheld guild", "handheld"],

    # Region
    "EASTERN": ["east blue", "eastern"],
    "EUROPEAN": ["north blue", "european"],
    "WESTERN": ["west blue", "western"],
    "SOUTHERN": ["south blue", "southern"],
    "AFRICAN": ["african sea", "african"],
    "MIDDLE_EASTERN": ["middle blue", "middle eastern"],
    "PACIFIC": ["grand line", "pacific"],

    # Ping Notifications
    "PING_ANNOUNCEMENTS": ["empire announcements", "announcements ping", "announcements"],
    "PING_PRIZES": ["prize notifications", "prize ping", "giveaways ping"],
    "PING_CREATORS": ["creator notifications", "creator ping"],
    "PING_EVENTS": ["event notifications", "events ping"],
    "PING_TOURNAMENTS": ["tournament notifications", "tournament ping"],

    # Age
    "ADULT": ["18 plus", "adult"],
    "MINOR": ["18 minus", "minor"],

    # Gender
    "GENDER_MALE": ["male"],
    "GENDER_FEMALE": ["female"],
    "GENDER_OTHER": ["rather not say", "other"],

    # Game Rank Roles - GTA
    "GTA_NOOB": ["noob"],
    "GTA_ROOKIE": ["rookie"],
    "GTA_STREET_RACER": ["street racer"],
    "GTA_HUSTLER": ["hustler"],
    "GTA_GANGSTER": ["gangster"],
    "GTA_KINGPIN": ["kingpin"],
    "GTA_CRIME_LORD": ["crime lord"],
    "GTA_VETERAN": ["veteran"],

    # Game Rank Roles - Valorant
    "VAL_PLASTIC": ["plastic"],
    "VAL_IRON": ["iron"],
    "VAL_BRONZE": ["bronze"],
    "VAL_SILVER": ["silver"],
    "VAL_GOLD": ["gold"],
    "VAL_PLATINUM": ["platinum"],
    "VAL_DIAMOND": ["diamond"],
    "VAL_ASCENDANT": ["ascendant"],
    "VAL_IMMORTAL": ["immortal"],
    "VAL_RADIANT": ["radiant"],

    # Game Rank Roles - Minecraft
    "MC_WOODCUTTER": ["woodcutter"],
    "MC_MINER": ["miner"],
    "MC_SMELTER": ["smelter"],
    "MC_FIGHTER": ["fighter"],
    "MC_FARMER": ["farmer"],
    "MC_BUILDER": ["builder"],
    "MC_ENCHANTER": ["enchanter"],
    "MC_DIAMOND_LORD": ["diamond lord"],
    "MC_OVERLORD": ["overlord"],
}

def resolve_guild_ids(guild) -> dict[str, int]:
    """
    Dynamically scans the connected Guild and populates missing IDs
    in Channels, Roles, and RadioStations attributes.
    Returns a summary dict of resolved counts.
    """
    resolved_channels = 0
    resolved_roles = 0

    if not guild:
        return {"channels": 0, "roles": 0}

    # Map Guild channels by clean name
    channel_by_clean = {}
    for ch in guild.channels:
        clean = _clean_name(ch.name)
        if clean:
            channel_by_clean[clean] = ch.id

    role_by_clean = {}
    for role in guild.roles:
        clean = _clean_name(role.name)
        if clean:
            role_by_clean[clean] = role.id

    # 1. Resolve Channels
    for attr in dir(Channels):
        if attr.startswith("_"):
            continue
        curr_val = getattr(Channels, attr, 0)
        if not curr_val or curr_val == 0:
            matched_id = None
            # Check explicit aliases first
            aliases = CHANNEL_ALIASES.get(attr, [])
            for alias in aliases:
                clean_alias = _clean_name(alias)
                if clean_alias in channel_by_clean:
                    matched_id = channel_by_clean[clean_alias]
                    break

            # Fallback to attribute name clean match
            if not matched_id:
                clean_attr = _clean_name(attr.replace("_", " "))
                if clean_attr in channel_by_clean:
                    matched_id = channel_by_clean[clean_attr]

            if matched_id:
                setattr(Channels, attr, matched_id)
                resolved_channels += 1

    # 2. Resolve Roles
    for attr in dir(Roles):
        if attr.startswith("_"):
            continue
        curr_val = getattr(Roles, attr, 0)
        if not curr_val or curr_val == 0:
            matched_id = None
            aliases = ROLE_ALIASES.get(attr, [])
            for alias in aliases:
                clean_alias = _clean_name(alias)
                if clean_alias in role_by_clean:
                    matched_id = role_by_clean[clean_alias]
                    break

            if not matched_id:
                clean_attr = _clean_name(attr.replace("_", " "))
                if clean_attr in role_by_clean:
                    matched_id = role_by_clean[clean_attr]

            if matched_id:
                setattr(Roles, attr, matched_id)
                resolved_roles += 1

    # 3. Resolve Radio Stations VC IDs
    for station in RadioStations.ALL_STATIONS:
        if not station.get("channel_id"):
            search_terms = station.get("vc_search", [_clean_name(station["name"])])
            matched_id = None
            for st_term in search_terms:
                clean_term = _clean_name(st_term)
                if clean_term in channel_by_clean:
                    matched_id = channel_by_clean[clean_term]
                    break
            if matched_id:
                station["channel_id"] = matched_id
                resolved_channels += 1

    # 4. Dynamically Resolve Creator Discord Channels & Member IDs
    creator_channel_aliases = {
        "DISCORD_MANKET": ["manket", "manket showcase", "manket videos"],
        "DISCORD_KNOWNASDK": ["knownasdk", "known as dk", "knownasdk showcase"],
        "DISCORD_THEONLYBADDY": ["theonlybaddy", "the only baddy", "theonlybaddy showcase"],
        "DISCORD_CHEESEBURGLAR": ["cheeseburglar", "zacheeseburglar", "za cheeseburglar", "zacheese", "cheeseburglar showcase"],
        "DISCORD_ZACHEESEBURGLAR": ["cheeseburglar", "zacheeseburglar", "za cheeseburglar", "zacheese", "cheeseburglar showcase"],
    }
    for attr, aliases in creator_channel_aliases.items():
        if not getattr(YouTube, attr, 0):
            for alias in aliases:
                clean_alias = _clean_name(alias)
                if clean_alias in channel_by_clean:
                    setattr(YouTube, attr, channel_by_clean[clean_alias])
                    resolved_channels += 1
                    break

    creator_user_aliases = {
        "USER_MANKET": ["manket"],
        "USER_KNOWNASDK": ["knownasdk", "known as dk"],
        "USER_THEONLYBADDY": ["theonlybaddy", "the only baddy", "baddy"],
        "USER_CHEESEBURGLAR": ["cheeseburglar", "zacheeseburglar", "za cheeseburglar", "zacheese"],
        "USER_ZACHEESEBURGLAR": ["cheeseburglar", "zacheeseburglar", "za cheeseburglar", "zacheese"],
    }
    if hasattr(guild, "members") and guild.members:
        for attr, aliases in creator_user_aliases.items():
            if not getattr(YouTube, attr, 0):
                for m in guild.members:
                    m_clean = _clean_name(getattr(m, "display_name", "") or getattr(m, "name", ""))
                    for alias in aliases:
                        if _clean_name(alias) in m_clean:
                            setattr(YouTube, attr, m.id)
                            break
                    if getattr(YouTube, attr, 0):
                        break

    # 5. Synchronize alias properties & derived collections
    Roles.VERIFIED = Roles.GENTLEMEN

    LEVEL_ROLES.update({
        0:  (Roles.CASTAWAY,      "Castaway"),
        1:  (Roles.DECKHAND,      "Deckhand"),
        5:  (Roles.CABIN_BOY,     "Cabin Boy"),
        10: (Roles.ROOKIE,        "Rookie"),
        15: (Roles.SUPERNOVA,     "Supernova"),
        20: (Roles.VICE_ADMIRAL,  "Vice Admiral"),
        25: (Roles.FLEET_ADMIRAL, "Fleet Admiral"),
        30: (Roles.WARLORD,       "Warlord"),
        35: (Roles.YONKO,         "Yonko"),
        40: (Roles.KING,          "The King of The Richmen's"),
    })
    ALL_RANK_ROLES.clear()
    ALL_RANK_ROLES.extend([v[0] for v in LEVEL_ROLES.values() if v[0]])

    ALL_STAFF.clear()
    ALL_STAFF.update({
        Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
        Roles.LAWYER, Roles.ENFORCER, Roles.SOLDIER,
        Roles.ASSOCIATE, Roles.PROSPECT,
    })
    ALL_STAFF.discard(0)

    MOD_AND_ABOVE.clear()
    MOD_AND_ABOVE.update({
        Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
        Roles.LAWYER, Roles.ENFORCER,
    })
    MOD_AND_ABOVE.discard(0)

    SENIOR_MOD.clear()
    SENIOR_MOD.update(MOD_AND_ABOVE)

    ADMIN.clear()
    ADMIN.update({Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE, Roles.LAWYER})
    ADMIN.discard(0)

    SENIOR_ADMIN.clear()
    SENIOR_ADMIN.update({Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE})
    SENIOR_ADMIN.discard(0)

    FULL_ADMIN.clear()
    FULL_ADMIN.update({Roles.GODFATHER, Roles.UNDERBOSS})
    FULL_ADMIN.discard(0)

    MOD.clear()
    MOD.update({
        Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
        Roles.LAWYER, Roles.ENFORCER, Roles.SOLDIER,
    })
    MOD.discard(0)

    JUNIOR_MOD.clear()
    JUNIOR_MOD.update({
        Roles.GODFATHER, Roles.UNDERBOSS, Roles.CONSIGLIERE,
        Roles.LAWYER, Roles.ENFORCER, Roles.SOLDIER, Roles.ASSOCIATE,
    })
    JUNIOR_MOD.discard(0)

    return {"channels": resolved_channels, "roles": resolved_roles}


def get_log_channel(guild, attr_name: str, *fallback_names: str) -> discord.TextChannel | None:
    """Dynamically locate any channel from Channels by attribute name or name search at runtime."""
    if not guild:
        return None
    ch_id = getattr(Channels, attr_name, 0)
    if ch_id:
        ch = guild.get_channel(ch_id)
        if ch and isinstance(ch, discord.TextChannel):
            return ch

    aliases = list(CHANNEL_ALIASES.get(attr_name, [])) + list(fallback_names)
    clean_attr = _clean_name(attr_name.replace("_", " "))
    if clean_attr and clean_attr not in aliases:
        aliases.append(clean_attr)

    for candidate in aliases:
        clean_cand = _clean_name(candidate)
        if not clean_cand:
            continue
        for tc in guild.text_channels:
            if clean_cand in _clean_name(tc.name):
                setattr(Channels, attr_name, tc.id)
                return tc
    return None


def get_incident_log_channel(guild) -> discord.TextChannel | None:
    """Dynamically locate the incident-logs / mod-logs text channel in a guild at runtime."""
    return get_log_channel(guild, "INCIDENT_LOGS", "incident-logs", "mod-logs", "bot-logs")