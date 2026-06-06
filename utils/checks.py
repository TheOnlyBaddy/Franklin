# ============================================================
#  THE ARCHITECT BOT — utils/checks.py
#  Permission check decorators for slash commands.
# ============================================================

import discord
from discord.ext import commands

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


def is_staff():
    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if isinstance(ctx.author, discord.Member):
            if ctx.author.guild_permissions.administrator:
                return True
            import config
            if any(r.id in config.ALL_STAFF for r in ctx.author.roles):
                return True
        raise StaffRestrictionError()
    return commands.check(predicate)


def is_moderator():
    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if isinstance(ctx.author, discord.Member):
            if ctx.author.guild_permissions.administrator:
                return True
            import config
            if any(r.id in config.MOD_AND_ABOVE for r in ctx.author.roles):
                return True
        raise ModeratorRestrictionError()
    return commands.check(predicate)


def is_godfather():
    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if isinstance(ctx.author, discord.Member):
            if ctx.author.guild_permissions.administrator:
                return True
            import config
            if any(r.id == config.Roles.GODFATHER for r in ctx.author.roles):
                return True
        raise GodfatherRestrictionError()
    return commands.check(predicate)