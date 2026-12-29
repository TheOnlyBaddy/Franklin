# ============================================================
#  THE ARCHITECT BOT — utils/checks.py
#  Permission check decorators for slash commands.
# ============================================================

import os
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


class DotRoleRestrictionError(commands.CheckFailure):
    pass


def check_is_staff(member: discord.Member | discord.User) -> bool:
    if isinstance(member, discord.Member):
        if member.guild_permissions.administrator:
            return True
        if member.guild and member.guild.owner_id == member.id:
            return True
        if any(r.id in config.ALL_STAFF for r in member.roles if r.id):
            return True
        if any(r.name in STAFF_ROLES for r in member.roles):
            return True
    return False


async def deny_if_outranked(ctx: discord.ApplicationContext, member: discord.Member, command_name: str) -> bool:
    """Refuse, and return True, when the member's rank is equal to or higher than the author's."""
    owner_id = ctx.guild.owner_id
    if ctx.author.id == owner_id or (member.id != owner_id and member.top_role < ctx.author.top_role):
        return False
    from utils.embeds import permission_denied_embed

    ctx.action_denied = True
    rank = "the server owner" if member.id == owner_id else member.top_role.name
    await ctx.respond(embed=permission_denied_embed(
        command_name=command_name,
        required_rank=f"Superior Role to {rank}",
        member=ctx.author,
        extra_details=f"You cannot use this on {member.mention} because their rank ({rank}) is equal to or higher than yours ({ctx.author.top_role.name}).",
    ), ephemeral=True)
    return True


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
            if ctx.author.guild and ctx.author.guild.owner_id == ctx.author.id:
                return True
            if any(r.id in config.MOD_AND_ABOVE for r in ctx.author.roles if r.id):
                return True
            if any(r.name in MOD_ROLES for r in ctx.author.roles):
                return True
        raise ModeratorRestrictionError()
    return commands.check(predicate)


def check_is_godfather(member: discord.Member | discord.User) -> bool:
    if isinstance(member, discord.Member):
        if member.guild_permissions.administrator:
            return True
        if member.guild and member.guild.owner_id == member.id:
            return True
        if any(r.id == config.Roles.GODFATHER for r in member.roles if r.id):
            return True
        if any(r.name.strip().lower() in ("the godfather", "godfather") for r in member.roles):
            return True
    return False


def is_godfather():
    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if check_is_godfather(ctx.author):
            return True
        raise GodfatherRestrictionError()
    return commands.check(predicate)


def check_is_dot_role(member: discord.Member | discord.User) -> bool:
    """
    Check if member has top '.' role, Godfather, server owner, or administrator.
    Restricts administrative control commands strictly to '.' role holders / executive admins.
    """
    if not isinstance(member, discord.Member):
        return False
    if member.guild_permissions.administrator:
        return True
    if member.guild and member.guild.owner_id == member.id:
        return True
    if any(r.id == config.Roles.GODFATHER for r in member.roles if r.id):
        return True
    if any(r.name.strip().lower() in ("the godfather", "godfather") for r in member.roles):
        return True
    if any(r.name.strip() == "." for r in member.roles):
        return True
    if member.guild and member.guild.roles and member.top_role == member.guild.roles[-1]:
        return True
    stop_role_env = os.getenv("RESTRICTED_STOP_ROLE_ID", "")
    if stop_role_env and stop_role_env.isdigit():
        if any(r.id == int(stop_role_env) for r in member.roles):
            return True
    return False


def is_dot_role():
    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if check_is_dot_role(ctx.author):
            return True
        raise DotRoleRestrictionError()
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