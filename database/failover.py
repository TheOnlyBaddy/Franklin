# ============================================================
#  THE ARCHITECT BOT — database/failover.py
#  Automated multi-host failover using Supabase DB Leader Lock
#  Priority: Local (1) -> Render Main (2) -> Secondary (3) -> Baddy (4) -> Micheal (5)
# ============================================================

import asyncio
import logging
import os
from datetime import datetime, timezone
from sqlalchemy import select
from database.db import get_session
from database.models import BotLeaderLock

log = logging.getLogger("architect.failover")

# Priority map for hosts (Lower number = Higher Priority)
# 1. Local Machine -> 2. Render (Main) -> 3. Render (Secondary) -> 4. Render (Baddy) -> 5. Render (Micheal)
HOST_PRIORITIES = {
    "local": 1,
    "render-main": 2,
    "render-secondary": 3,
    "render-baddy": 4,
    "render-micheal": 5,
}

# Human-readable labels and emojis for boot announcements & status
HOST_DISPLAY_NAMES = {
    "local": ("🖥️", "Local Machine"),
    "render-main": ("🟣", "Render (Main)"),
    "render-secondary": ("🟣", "Render (Secondary)"),
    "render-baddy": ("🟣", "Render (Baddy)"),
    "render-micheal": ("🟣", "Render (Micheal)"),
}


def get_instance_info() -> tuple[str, int]:
    """Get the instance name, priority, and display label from environment variables."""
    raw_name = os.getenv("INSTANCE_NAME", "render-main").lower().strip()
    priority = HOST_PRIORITIES.get(raw_name, 99)
    return raw_name, priority


def get_instance_display() -> tuple[str, str]:
    """Return (emoji, formatted_display_name) for boot and logging messages."""
    raw_name = os.getenv("INSTANCE_NAME", "render-main").lower().strip()
    return HOST_DISPLAY_NAMES.get(raw_name, ("☁️", raw_name.capitalize()))


async def wait_for_leadership() -> bool:
    """
    Checks the database to determine if this instance should become active.
    If a higher-priority host is alive, stays in a standby loop.
    Returns True when this instance has acquired leadership.
    """
    instance_name, priority = get_instance_info()
    
    # Bypass failover if explicitly disabled
    if os.getenv("FAILOVER_ENABLED", "true").lower() == "false":
        log.info("Multi-host failover disabled in env. Operating as single instance.")
        return True

    log.info(f"Checking multi-host leader status for instance '{instance_name}' (Priority {priority})...")

    while True:
        try:
            async with await get_session() as session:
                result = await session.execute(
                    select(BotLeaderLock).where(BotLeaderLock.id == 1)
                )
                lock = result.scalar_one_or_none()
                now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

                if not lock:
                    # Initialise table with this instance as leader
                    new_lock = BotLeaderLock(
                        id=1,
                        leader_name=instance_name,
                        priority=priority,
                        last_heartbeat=now_utc
                    )
                    session.add(new_lock)
                    await session.commit()
                    log.info(f"👑 Initialised leader lock. '{instance_name}' (Priority {priority}) is now ACTIVE.")
                    return True

                time_diff = (now_utc - lock.last_heartbeat).total_seconds()

                # Case 1: We are already the leader
                if lock.leader_name == instance_name:
                    lock.last_heartbeat = now_utc
                    await session.commit()
                    log.info(f"👑 Leadership confirmed for '{instance_name}'. Bot starting...")
                    return True

                # Case 2: Higher priority host is currently active
                if lock.priority < priority and time_diff < 35:
                    log.info(
                        f"⏳ [Standby] Leader '{lock.leader_name}' (Priority {lock.priority}) is active "
                        f"(heartbeat {int(time_diff)}s ago). '{instance_name}' standing by..."
                    )
                    await asyncio.sleep(15)
                    continue

                # Case 3: Current leader is stale (>35s) or has lower priority -> Takeover!
                old_leader = lock.leader_name
                lock.leader_name = instance_name
                lock.priority = priority
                lock.last_heartbeat = now_utc
                await session.commit()

                if time_diff >= 35:
                    log.warning(
                        f"⚡ [Failover Triggered] Previous leader '{old_leader}' went offline (idle for {int(time_diff)}s). "
                        f"'{instance_name}' (Priority {priority}) taking over leadership!"
                    )
                else:
                    log.info(
                        f"👑 [Priority Preemption] '{instance_name}' (Priority {priority}) took over from "
                        f"lower-priority leader '{old_leader}' (Priority {lock.priority}). "
                        f"Waiting 3s for previous host to release voice sessions..."
                    )
                    await asyncio.sleep(3)
                return True

        except Exception as e:
            log.error(f"Error checking leader lock: {e}. Retrying in 15s...")
            await asyncio.sleep(15)


async def start_heartbeat_loop(bot, radio_bots=None) -> None:
    """
    Maintains the heartbeat lock in the database every 15 seconds.
    If a higher priority host takes over the lock, disconnects the bot gracefully.
    """
    instance_name, priority = get_instance_info()
    
    if os.getenv("FAILOVER_ENABLED", "true").lower() == "false":
        return

    log.info(f"Started heartbeat loop for active instance '{instance_name}'.")

    while not bot.is_closed():
        await asyncio.sleep(15)
        try:
            async with await get_session() as session:
                result = await session.execute(
                    select(BotLeaderLock).where(BotLeaderLock.id == 1)
                )
                lock = result.scalar_one_or_none()
                now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

                if lock and lock.leader_name == instance_name:
                    lock.last_heartbeat = now_utc
                    await session.commit()
                elif lock and lock.leader_name != instance_name:
                    log.warning(
                        f"⚠️ [Leadership Lost] Host '{lock.leader_name}' claimed leadership. "
                        f"Closing Discord connection for '{instance_name}' to prevent duplicate voice/message conflicts..."
                    )
                    if radio_bots:
                        for r_bot in radio_bots:
                            for vc in list(r_bot.voice_clients):
                                try:
                                    await vc.disconnect(force=True)
                                except Exception:
                                    pass
                            if not r_bot.is_closed():
                                await r_bot.close()
                    await bot.close()
                    break
        except Exception as e:
            log.error(f"Error updating heartbeat for '{instance_name}': {e}")


async def release_leadership() -> None:
    """Explicitly release the leader lock so another standby instance can claim it immediately."""
    instance_name, _ = get_instance_info()
    try:
        async with await get_session() as session:
            result = await session.execute(
                select(BotLeaderLock).where(BotLeaderLock.id == 1)
            )
            lock = result.scalar_one_or_none()
            if lock and lock.leader_name == instance_name:
                # Set heartbeat far back into the past so standby immediately takes over
                from datetime import timedelta
                lock.last_heartbeat = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=60)
                await session.commit()
                log.info(f"Leader lock released by '{instance_name}'.")
    except Exception as e:
        log.error(f"Failed to release leadership: {e}")
