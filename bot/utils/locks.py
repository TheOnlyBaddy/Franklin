# ============================================================
#  THE ARCHITECT BOT — utils/locks.py
#  Locks channels and puts back exactly what was there before
# ============================================================

import logging

import discord
from sqlalchemy import delete, select

from database.db import get_session
from database.models import LockedChannel

log = logging.getLogger("architect.locks")

# Also kept here, so that a lock can be undone when the database was down: {channel_id: LockedChannel}
_locked: dict[int, LockedChannel] = {}


async def _forget(channel_ids: list[int]) -> None:
    for channel_id in channel_ids:
        _locked.pop(channel_id, None)
    try:
        async with await get_session() as session:
            await session.execute(delete(LockedChannel).where(LockedChannel.channel_id.in_(channel_ids)))
            await session.commit()
    except Exception as e:
        log.error(f"Could not forget {len(channel_ids)} channel locks: {e}")


async def _set_sending(channel: discord.abc.GuildChannel, allowed: bool | None, reason: str) -> bool:
    """Change only "Send Messages" for @everyone. Everything else, such as a hidden channel, stays as it is."""
    everyone = channel.guild.default_role
    overwrite = channel.overwrites_for(everyone)
    overwrite.send_messages = allowed
    try:
        await channel.set_permissions(everyone, overwrite=overwrite, reason=reason[:512])
        return True
    except discord.HTTPException as e:
        log.error(f"Could not change the lock of #{channel.name}: {e}")
        return False


async def lock_channels(channels: list, reason: str, lockdown: bool = False) -> tuple[int, int]:
    """Stop members from writing. Channels that are already read-only are left alone. Returns (locked, failed)."""
    to_lock = {}
    for channel in channels:
        before = channel.overwrites_for(channel.guild.default_role).send_messages
        if before is not False:
            to_lock[channel] = LockedChannel(channel_id=channel.id, guild_id=channel.guild.id, could_send=before, lockdown=lockdown)
    try:
        async with await get_session() as session:
            for record in to_lock.values():
                await session.merge(record)
            await session.commit()
    except Exception as e:
        log.error(f"Could not save {len(to_lock)} channel locks, so they are lost if Franklin restarts: {e}")

    failed = []
    for channel, record in to_lock.items():
        _locked[channel.id] = record
        if not await _set_sending(channel, False, reason):
            failed.append(channel.id)
    if failed:
        await _forget(failed)
    return len(to_lock) - len(failed), len(failed)


async def unlock_channel(channel, reason: str) -> bool:
    """Open one channel, whoever locked it. False: Discord refused."""
    record = _locked.get(channel.id)
    if record is None:
        async with await get_session() as session:
            record = await session.get(LockedChannel, channel.id)
    done = await _set_sending(channel, record.could_send if record else None, reason)
    if done:
        await _forget([channel.id])
    return done


async def lift_lockdown(guild: discord.Guild, reason: str) -> tuple[int, int]:
    """Open the channels that a lockdown closed, and no others. Returns (opened, failed)."""
    records = {id: r for id, r in _locked.items() if r.guild_id == guild.id and r.lockdown}
    async with await get_session() as session:
        saved = await session.scalars(select(LockedChannel).where(LockedChannel.guild_id == guild.id, LockedChannel.lockdown.is_(True)))
        records |= {r.channel_id: r for r in saved}
    done, failed = [], 0
    for channel_id, record in records.items():
        channel = guild.get_channel(channel_id)
        if channel is None or await _set_sending(channel, record.could_send, reason):
            done.append(channel_id)
        else:
            failed += 1
    if done:
        await _forget(done)
    return sum(guild.get_channel(id) is not None for id in done), failed
