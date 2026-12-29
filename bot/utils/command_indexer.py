# ============================================================
#  THE ARCHITECT BOT — utils/command_indexer.py
#  Categorized Command Directory Database Sync & Indexer
# ============================================================

import logging
import discord
from datetime import datetime, timezone
from sqlalchemy import select, update
from database.db import get_session
from database.models import BotCommandRegistry

log = logging.getLogger("architect.command_indexer")

# Map cog name (e.g. SetupsCog) or module name to friendly Category Name & Emoji
COG_CATEGORY_MAP = {
    "PassportCog":      ("Passport & Citizen Cards", "📜"),
    "SquadFinderCog":   ("LFG Squad Finder", "🎮"),
    "StageQACog":       ("Live Stage & Q&A", "🎙️"),
    "HeistsCog":        ("Godfather Daily Quests", "🕵️"),
    "LevelingCog":      ("Leveling & XP", "⚔️"),
    "XPEventsCog":      ("Leveling & XP Multipliers", "⚡"),
    "ModerationCog":    ("Moderation Suite", "🛡️"),
    "CasesCog":         ("Moderation Cases", "📁"),
    "WordFilterCog":    ("Word Filter Guard", "🚫"),
    "AdminCog":         ("Admin & Platform Control", "⚙️"),
    "ServerToolsCog":   ("Server Administration", "🛠️"),
    "UtilityCog":       ("Utility & General", "🔧"),
    "AFKCog":           ("AFK & Status", "💤"),
    "InteractionsCog":  ("Social Interactions", "🤝"),
    "MusicCog":         ("Music & Studio", "📻"),
    "TTSCog":           ("Text-To-Speech", "🎤"),
    "FunCog":           ("Gaming & Fun", "🎮"),
    "TriviaCog":        ("Trivia Lounge", "🧠"),
    "RolesCog":         ("Role Management", "💎"),
    "VerificationCog":  ("Gatekeeper Verification", "🔐"),
    "BirthdayCog":      ("Birthday Celebrations", "🎂"),
    "TicketsCog":       ("Support Tickets", "🎫"),
    "GiveawayCog":      ("Giveaway Network", "🎁"),
    "AnnouncementsCog": ("Estate Announcements", "📣"),
    "StarboardCog":     ("Hall of Fame Starboard", "⭐"),
    "StreaksCog":       ("Activity Streaks", "🔥"),
    "StatsCog":         ("Estate Analytics", "📊"),
    "YouTubeCog":       ("YouTube Spotlight", "🎬"),
    "NewsCog":          ("Estate News Network", "📰"),
    "AutoPosterCog":    ("Directory Auto-Poster", "📌"),
    "ChannelGuideCog":  ("Channel Guides & Intros", "📖"),
    "ChannelGuardCog":  ("Channel Guard Security", "🛡️"),
    "WelcomeCog":       ("Welcome & Greeter", "👋"),
}

def determine_permission_level(cmd) -> str:
    """Extract required rank or permission level for a slash command."""
    checks = getattr(cmd, "checks", [])
    cmd_name = str(getattr(cmd, "name", "")).lower()

    if any("is_godfather" in str(c) for c in checks):
        return "The Godfather Only (Server Owner)"
    if any("is_moderator" in str(c) for c in checks):
        return "Senior Moderator (The Enforcer+)"
    if any("is_staff" in str(c) for c in checks):
        return "Staff Only (The Prospect+)"
    if getattr(cmd, "default_member_permissions", None):
        perm = cmd.default_member_permissions
        if perm.administrator:
            return "Administrator Only"
        if perm.manage_roles or perm.manage_guild or perm.kick_members or perm.ban_members:
            return "Staff / Moderator"
        return "Staff Only"

    if "admin" in cmd_name or "shutdown" in cmd_name or "sync" in cmd_name or "purge" in cmd_name or "stop" in cmd_name:
        return "Staff Only"
    return "Everyone (All Citizens)"


def format_options(cmd) -> str:
    """Format options / parameters for command summary."""
    opts = getattr(cmd, "options", [])
    if not opts:
        return "None"
    parts = []
    for opt in opts:
        req = "required" if getattr(opt, "required", False) else "optional"
        parts.append(f"`{opt.name}` ({req}): {opt.description[:50]}")
    return " | ".join(parts)


def collect_all_commands(bot: discord.Bot):
    all_cmds = []
    source_cmds = list(getattr(bot, "pending_application_commands", [])) + list(getattr(bot, "commands", []))

    def _recurse(cmd_list, parent_name=""):
        for cmd in cmd_list:
            prefix = f"{parent_name} {cmd.name}".strip()
            if isinstance(cmd, discord.SlashCommandGroup) or hasattr(cmd, "subcommands"):
                subs = getattr(cmd, "subcommands", [])
                if subs:
                    _recurse(subs, prefix)
                else:
                    all_cmds.append((cmd, prefix))
            elif isinstance(cmd, discord.SlashCommand):
                all_cmds.append((cmd, prefix))

    _recurse(source_cmds)

    try:
        for cmd in bot.walk_application_commands():
            if isinstance(cmd, discord.SlashCommandGroup):
                continue
            name = cmd.qualified_name if hasattr(cmd, "qualified_name") else cmd.name
            if not any(c[1] == name for c in all_cmds):
                all_cmds.append((cmd, name))
    except Exception:
        pass

    # Deduplicate by command name
    unique_cmds = {}
    for cmd_obj, cmd_name in all_cmds:
        if cmd_name not in unique_cmds:
            unique_cmds[cmd_name] = cmd_obj

    return [(v, k) for k, v in unique_cmds.items()]


async def sync_commands_to_db(bot: discord.Bot) -> int:
    """
    Scans all registered application commands in py-cord, categorizes them,
    and upserts every command into the `bot_commands` PostgreSQL table.
    Cleans up any stale/deleted commands from the database.
    Returns count of active commands indexed.
    """
    from sqlalchemy import delete

    indexed_commands = []
    all_collected = collect_all_commands(bot)

    for cmd, cmd_name in all_collected:
        description = cmd.description or "No description provided."

        # Determine Cog and Category
        cog_name = cmd.cog.__class__.__name__ if getattr(cmd, "cog", None) else "General"
        category, emoji = COG_CATEGORY_MAP.get(cog_name, ("General & Utility", "⚙️"))

        options_summary = format_options(cmd)
        permission_level = determine_permission_level(cmd)

        indexed_commands.append({
            "name": f"/{cmd_name}",
            "category": category,
            "category_emoji": emoji,
            "description": description,
            "options_summary": options_summary,
            "permission_level": permission_level,
        })

    if not indexed_commands:
        log.warning("No commands found to index.")
        return 0

    try:
        active_names = [item["name"] for item in indexed_commands]
        async with await get_session() as session:
            # 1. Clean up stale/deleted commands from database
            await session.execute(
                delete(BotCommandRegistry).where(BotCommandRegistry.name.not_in(active_names))
            )

            # 2. Upsert active commands
            upserted_count = 0
            for item in indexed_commands:
                stmt = select(BotCommandRegistry).where(BotCommandRegistry.name == item["name"])
                result = await session.execute(stmt)
                existing = result.scalar_one_or_none()

                if existing:
                    existing.category = item["category"]
                    existing.category_emoji = item["category_emoji"]
                    existing.description = item["description"]
                    existing.options_summary = item["options_summary"]
                    existing.permission_level = item["permission_level"]
                    existing.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
                else:
                    new_cmd = BotCommandRegistry(
                        name=item["name"],
                        category=item["category"],
                        category_emoji=item["category_emoji"],
                        description=item["description"],
                        options_summary=item["options_summary"],
                        permission_level=item["permission_level"],
                    )
                    session.add(new_cmd)
                upserted_count += 1

            await session.commit()
            return upserted_count
    except Exception as e:
        err_str = str(e).lower()
        if any(term in err_str for term in ("connection", "closed", "aborted", "socket", "blip", "dbapi", "getaddrinfo")):
            log.info("  🔄  Command Indexer: Database connection temporarily paused (network blip); skipping indexing cycle...")
        else:
            log.warning(f"  ⚠️  Command Indexer: Could not index commands into database — {e}")
        return 0
