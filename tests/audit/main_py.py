"""Run: python -m tests.audit.main_py   main.py's own events, its error replies and its channel rules."""
import ast
import asyncio
import inspect
import types

from tests.audit import estate as E

import config
import discord
from discord.ext import commands

program = E.program


def channel_rules():
    """The check inside run_bot, which only exists while the real bot runs."""
    for node in ast.walk(ast.parse(inspect.getsource(program))):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "global_channel_check":
            node.decorator_list = []
            space = dict(vars(program))
            exec(compile(ast.Module([node], []), "main.py", "exec"), space)
            return space["global_channel_check"]


async def main():
    world = E.Estate()
    await world.open()
    await world.ready()
    bot = world.bot
    guild = bot.get_guild(E.GUILD)
    member, other_guild = guild.get_member(E.MEMBER), types.SimpleNamespace(id=5, name="Other")
    check = channel_rules()
    names = [c.qualified_name for cog in bot.cogs.values() for c in cog.walk_commands() if not isinstance(c, discord.SlashCommandGroup)]
    print(len(names), "commands")

    class Voice(discord.VoiceChannel):
        def __init__(self):
            self.name, self.id = "Grand Lounge", 1

    places = {n: types.SimpleNamespace(id=1, name=n) for n in ("lounge", "butler-commands", "music-commands", "find-a-squad", "on-air-chat",
              "setup-chat", "support", "bot-status", "music-commands-info", "random")} | {"voice chat": Voice()}
    for place, channel in places.items():
        allowed = []
        for name in names:
            ctx = types.SimpleNamespace(guild=guild, author=member, channel=channel, command=name)
            try:
                if await check(ctx):
                    allowed.append(name)
            except discord.DiscordException:
                pass
        print(f"{place}: {len(allowed)}", allowed if len(allowed) < 14 else "refused: " + ", ".join(sorted(set(names) - set(allowed))))
    assert await check(types.SimpleNamespace(guild=other_guild, author=member, channel=places["lounge"], command="afk")) is False

    # Each error the handler knows, and one it does not, with a normal and a refusing Discord.
    from utils import checks
    said = []

    class Ctx(types.SimpleNamespace):
        async def respond(self, content=None, **kwargs):
            said.append((content or (kwargs["embed"].title, (kwargs["embed"].description or "")[:160]), kwargs.get("ephemeral")))
    errors = [program.StatusOnlyChannelError(), program.ChannelRestrictionError(), checks.StaffRestrictionError(), checks.ModeratorRestrictionError(),
              checks.GodfatherRestrictionError(), checks.DotRoleRestrictionError(), commands.MissingPermissions(["ban_members"]),
              commands.BotMissingPermissions(["ban_members"]), commands.CommandOnCooldown(commands.Cooldown(1, 60), 12, commands.BucketType.user),
              commands.NoPrivateMessage(), discord.CheckFailure("no"), RuntimeError("password=hunter2 in a message")]
    for error in errors:
        for guild_or_dm in (guild, None):
            said.clear()
            ctx = Ctx(guild=guild_or_dm, author=member, channel=places["lounge"], command="afk", interaction=types.SimpleNamespace(response=types.SimpleNamespace(is_done=lambda: False)))
            try:
                await bot.on_application_command_error(ctx, error if isinstance(error, discord.DiscordException) else discord.ApplicationCommandInvokeError(error))
                print(type(error).__name__, "server" if guild_or_dm else "DM", said)
            except Exception as e:
                print(type(error).__name__, "server" if guild_or_dm else "DM", "RAISED", type(e).__name__, e)

    bot._boot_sequence_done = True
    for event, args in {"on_disconnect": [], "on_resumed": [], "on_member_join": [member], "on_member_remove": [member],
                        "on_guild_join": [types.SimpleNamespace(id=5, name="Other")],
                        "on_application_command": [Ctx(guild=guild, author=member, channel=places["lounge"], command="afk")],
                        "on_application_command_completion": [Ctx(guild=guild, author=member, channel=places["lounge"], command="afk")],
                        "on_command": [Ctx(guild=guild, author=member, channel=places["lounge"], command="play")],
                        "on_command_completion": [Ctx(guild=guild, author=member, channel=places["lounge"], command="play")],
                        "on_command_error": [Ctx(guild=guild, author=member, channel=places["lounge"], command="play"), commands.CommandNotFound("x")]}.items():
        try:
            await getattr(program.ArchitectBot if hasattr(program, "ArchitectBot") else type(bot), event)(bot, *args)
            print(event, "ok")
        except Exception as e:
            print(event, "RAISED", type(e).__name__, e)


async def limited():
    try:
        await asyncio.wait_for(main(), 60)
    finally:
        import os, sys
        sys.stdout.flush()
        os._exit(0)

asyncio.run(limited())
