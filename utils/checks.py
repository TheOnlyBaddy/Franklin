# ============================================================
#  THE ARCHITECT BOT — utils/checks.py
#  Permission check decorators for slash commands.
# ============================================================

import discord
from discord.ext import commands
import config

STAFF_ROLES = {
    "The Godfather",
    "The Underboss",
    "The Consigliere",
    "The Lawyer",
    "The Enforcer",
    "The Soldier",
    "The Associate",
    "The Prospect",
}

MOD_ROLES = {
    "The Godfather",
    "The Underboss",
    "The Consigliere",
    "The Lawyer",
    "The Enforcer",
}


class StaffRestrictionError(commands.CheckFailure):
    pass


class ModeratorRestrictionError(commands.CheckFailure):
    pass


class GodfatherRestrictionError(commands.CheckFailure):
    pass


def check_is_staff(member: discord.Member | discord.User) -> bool:
    if isinstance(member, discord.Member):
        if member.guild_permissions.administrator:
            return True
        if any(r.id in config.ALL_STAFF for r in member.roles):
            return True
    return False


def is_staff():
    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if check_is_staff(ctx.author):
            return True
        raise StaffRestrictionError()
    return commands.check(predicate)


def is_moderator():
    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if isinstance(ctx.author, discord.Member):
            if ctx.author.guild_permissions.administrator:
                return True
            if any(r.id in config.MOD_AND_ABOVE for r in ctx.author.roles):
                return True
        raise ModeratorRestrictionError()
    return commands.check(predicate)


def check_is_godfather(member: discord.Member | discord.User) -> bool:
    if isinstance(member, discord.Member):
        if member.guild_permissions.administrator:
            return True
        if any(r.id == config.Roles.GODFATHER for r in member.roles):
            return True
        if member.guild and member.guild.owner_id == member.id:
            return True
    return False


def is_godfather():
    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if check_is_godfather(ctx.author):
            return True
        raise GodfatherRestrictionError()
    return commands.check(predicate)


def is_bot_role(role: discord.Role | None) -> bool:
    """Helper to detect if a role is @everyone, '.', managed by an integration, or owned solely by bot accounts."""
    if not role:
        return True
    if role.is_default() or role.managed:
        return True

    clean = role.name.lower().strip()
    if clean in (".", "•", "hidden"):
        return True

    # Check Pycord role tags
    tags = getattr(role, "tags", None)
    if tags:
        if getattr(tags, "bot_id", None) is not None:
            return True
        if getattr(tags, "integration_id", None) is not None:
            return True
        if hasattr(tags, "is_bot_managed") and callable(tags.is_bot_managed) and tags.is_bot_managed():
            return True

    # If role has members cached, check if ALL members in this role are bots
    if role.members and len(role.members) > 0:
        if all(getattr(m, "bot", False) for m in role.members):
            return True

    # Fallback name check for bot roles
    if clean in ("bot", "bots", "architect bot", "architect"):
        return True

    return False