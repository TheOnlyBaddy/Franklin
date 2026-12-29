# ============================================================
#  THE ARCHITECT BOT — database/failover.py
#  Automated 2-node failover using Supabase DB Leader Lock
#  Priority: HomeDroid (Primary) (1) -> Local Machine (2)
# ============================================================

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from database.db import database_now, get_session
from database.models import BotLeaderLock, HostTelemetry

log = logging.getLogger("architect")

# Priority map for hosts (Lower number = Higher Priority)
# 1. HomeDroid (Primary) -> 2. Local Machine (Backup)
HOST_PRIORITIES = {
    "homedroid": 1,
    "homdriod": 1,
    "phone": 1,
    "android": 1,
    "local": 2,
}

# Human-readable labels and emojis for boot announcements & status
HOST_DISPLAY_NAMES = {
    "homedroid": ("📱", "HomeDroid (Primary)"),
    "local": ("🖥️", "Local Machine"),
}

# Priority sequence for sequential cluster failovers
FAILOVER_SEQUENCE = [
    "homedroid",
    "local",
]


def canonical_instance_name(name: str | None) -> str:
    """Normalizes instance names to 'homedroid' (Primary) or 'local' (Backup)."""
    norm = (name or "homedroid").lower().strip()
    norm = norm.replace(" ", "-").replace("_", "-")
    if "local" in norm:
        return "local"
    return "homedroid"


def get_instance_info() -> tuple[str, int]:
    """Get the canonical instance name and priority from environment variables."""
    raw_name = os.getenv("INSTANCE_NAME", "homedroid").lower().strip()
    canon = canonical_instance_name(raw_name)
    priority = HOST_PRIORITIES.get(canon, 1)
    return canon, priority


def get_instance_display() -> tuple[str, str]:
    """Return (emoji, formatted_display_name) for boot and logging messages."""
    canon, _ = get_instance_info()
    return HOST_DISPLAY_NAMES.get(canon, ("📱", canon.capitalize()))


def get_next_failover_node(
    current_instance: str, all_hosts: dict | None = None, now_utc: datetime | None = None
) -> tuple[str | None, str, int, str, bool]:
    """
    Determine the partner node for failover between 'homedroid' and 'local'.
    Returns (next_node_name, next_display_name, next_priority, trigger_condition, is_online).
    """
    current = canonical_instance_name(current_instance)
    partner = "local" if current == "homedroid" else "homedroid"
    emoji, label = HOST_DISPLAY_NAMES.get(partner, ("🖥️", partner.capitalize()))

    if all_hosts:
        now_utc = now_utc or datetime.now(timezone.utc).replace(tzinfo=None)
        rec = all_hosts.get(partner)
        if rec and rec.last_heartbeat:
            diff = (now_utc - rec.last_heartbeat).total_seconds()
            if diff <= 20 and rec.status in ("STANDBY", "ACTIVE"):
                trigger = "Standby armed · Instant takeover if active host disconnects (>15s)"
                return partner, f"{emoji} {label}", HOST_PRIORITIES.get(partner, 2), trigger, True

        return None, f"⚪ None *({label} offline)*", 0, f"{label} is not currently online", False

    trigger = (
        f"Auto-switches to {label} if {HOST_DISPLAY_NAMES[current][1]} goes offline."
    )
    return partner, f"{emoji} {label}", HOST_PRIORITIES.get(partner, 2), trigger, False


async def record_host_telemetry(status: str) -> None:
    """
    Tracks runtime seconds and health status for this host in the database.
    Accumulates runtime seconds per calendar month.
    """
    instance_name, _ = get_instance_info()
    emoji, display_name = get_instance_display()

    try:
        async with await get_session() as session:
            now_utc = await database_now(session)
            current_month = now_utc.strftime("%Y-%m")
            res = await session.execute(
                select(HostTelemetry).where(HostTelemetry.instance_name == instance_name)
            )
            host = res.scalar_one_or_none()

            if not host:
                host = HostTelemetry(
                    instance_name=instance_name,
                    display_name=f"{emoji} {display_name}",
                    status=status,
                    seconds_this_month=0,
                    month_key=current_month,
                    last_heartbeat=now_utc,
                )
                session.add(host)
            else:
                if host.month_key != current_month:
                    host.month_key = current_month
                    host.seconds_this_month = 0

                diff = (now_utc - host.last_heartbeat).total_seconds()
                if 0 < diff <= 90:
                    host.seconds_this_month += int(diff)

                host.display_name = f"{emoji} {display_name}"
                host.status = status
                host.last_heartbeat = now_utc

            await session.commit()
    except Exception as e:
        log.debug(f"Host telemetry update notice for {instance_name}: {e}")


async def wait_for_leadership(on_standby=None) -> tuple[bool, bool]:
    """
    Checks the database to determine if this instance should become active.
    If the other node is alive and healthy (< 15s heartbeat), stays in standby and calls on_standby.

    Returns:
        (True, was_takeover) — True when leadership is acquired.
        was_takeover is True if we failed over from another host.
    """
    instance_name, priority = get_instance_info()

    if os.getenv("FAILOVER_ENABLED", "true").lower() == "false":
        log.info("Multi-host failover disabled in env. Operating as single instance.")
        return True, False

    standby_for = None  # this loop polls every 5s; announce standby once per leader
    while True:
        try:
            async with await get_session() as session:
                result = await session.execute(
                    select(BotLeaderLock).where(BotLeaderLock.id == 1)
                )
                lock = result.scalar_one_or_none()
                now_utc = await database_now(session)

                if not lock:
                    # If the other host does the same right now, the database refuses the second row and we look again
                    new_lock = BotLeaderLock(
                        id=1,
                        leader_name=instance_name,
                        priority=priority,
                        last_heartbeat=now_utc,
                    )
                    session.add(new_lock)
                    await session.commit()
                    log.info(f"  👑  Host           : '{instance_name}' is running the bot")
                    await record_host_telemetry("ACTIVE")
                    return True, False

                time_diff = (now_utc - lock.last_heartbeat).total_seconds()

                # Another leader is actively running and healthy (< 15s) -> stand by
                if lock.leader_name != instance_name and time_diff < 15:
                    if lock.leader_name != standby_for:
                        standby_for = lock.leader_name
                        log.info(
                            f"  ⏳  Host           : '{lock.leader_name}' is already running the bot, "
                            f"'{instance_name}' is on standby"
                        )
                        if on_standby:
                            on_standby()
                    await record_host_telemetry("STANDBY")
                    await asyncio.sleep(5)
                    continue

                # The lock is ours already, or its leader is stale (>= 15s) -> take it.
                # Only if nobody else took it since we looked: two hosts can get here at the same moment.
                old_leader = lock.leader_name
                taken = await session.execute(
                    update(BotLeaderLock)
                    .where(
                        BotLeaderLock.id == 1,
                        BotLeaderLock.leader_name == old_leader,
                        BotLeaderLock.last_heartbeat == lock.last_heartbeat,
                    )
                    .values(leader_name=instance_name, priority=priority, last_heartbeat=now_utc)
                    .execution_options(synchronize_session=False)
                )
                await session.commit()
                if taken.rowcount != 1:
                    continue

                if old_leader == instance_name:
                    log.info(f"  👑  Host           : '{instance_name}' is running the bot")
                    await record_host_telemetry("ACTIVE")
                    return True, False

                log.warning(
                    f"  ⚡  Host           : '{old_leader}' has been offline for {int(time_diff)}s, "
                    f"'{instance_name}' is taking over"
                )
                await record_host_telemetry("ACTIVE")
                return True, True

        except Exception as e:
            log.error(f"Error checking leader lock: {e}. Retrying in 5s...")
            await asyncio.sleep(5)


# Force-restart flag: set by heartbeat watchdog, read by backoff monkey-patch in main.py
_force_gateway_restart: bool = False

# Deliberate gateway cooldown: set by main.py's connect loop so the watchdog
# doesn't treat a planned silence as a stuck connection.
_gateway_cooldown_until: float = 0.0


def begin_gateway_cooldown(seconds: float) -> None:
    """Tell the watchdog that main.py is intentionally not connecting for `seconds`."""
    global _gateway_cooldown_until
    try:
        _gateway_cooldown_until = asyncio.get_running_loop().time() + max(0.0, seconds)
    except RuntimeError:
        _gateway_cooldown_until = 0.0


def end_gateway_cooldown() -> None:
    global _gateway_cooldown_until
    _gateway_cooldown_until = 0.0


def in_gateway_cooldown() -> bool:
    if not _gateway_cooldown_until:
        return False
    try:
        return asyncio.get_running_loop().time() < _gateway_cooldown_until
    except RuntimeError:
        return False


async def start_heartbeat_loop(bot, radio_bots=None) -> None:
    """
    Maintains the heartbeat lock in the database every 5 seconds.
    If the other node claims the lock, disconnects gracefully to avoid duplicates.
    """
    instance_name, _ = get_instance_info()

    if os.getenv("FAILOVER_ENABLED", "true").lower() == "false":
        return

    log.info(f"Started heartbeat loop for active instance '{instance_name}'.")

    _unready_seconds: int = 0
    _has_ever_connected: bool = False
    _last_force_restart_at: int = -10 ** 6

    while not bot.is_closed():
        await asyncio.sleep(5)

        ws = getattr(bot, "ws", None)
        ws_open = ws is not None and getattr(ws, "open", False)
        bot_online = hasattr(bot, "is_ready") and bot.is_ready() and ws_open
        if bot_online:
            _has_ever_connected = True
            _unready_seconds = 0
            _last_force_restart_at = -10 ** 6
        elif in_gateway_cooldown():
            _unready_seconds = 0
            _last_force_restart_at = -10 ** 6
        else:
            _unready_seconds += 5
            threshold = 60 if _has_ever_connected else 120
            if _unready_seconds >= threshold:
                has_standby = False
                try:
                    async with await get_session() as chk_sess:
                        res = await chk_sess.execute(
                            select(HostTelemetry).where(
                                HostTelemetry.instance_name != instance_name,
                                HostTelemetry.status == "STANDBY",
                            )
                        )
                        now_utc = await database_now(chk_sess)
                        for host_rec in res.scalars().all():
                            if host_rec.last_heartbeat and (now_utc - host_rec.last_heartbeat).total_seconds() <= 30:
                                has_standby = True
                                break
                except Exception:
                    pass

                if has_standby:
                    log.warning(
                        f"  ⚠️  Cluster Leader : '{instance_name}' has been disconnected from Discord for "
                        f"{_unready_seconds}s. Standby node is active — yielding leadership..."
                    )
                    try:
                        await release_leadership()
                    except Exception:
                        pass
                    _unready_seconds = 0
                    await asyncio.sleep(15)
                    continue
                else:
                    if _unready_seconds % 30 == 0:
                        log.warning(
                            f"  ⚠️  Cluster Leader : '{instance_name}' Discord connection pending ({_unready_seconds}s). "
                            "No standby node available to take over; continuing connection attempts..."
                        )
                    if _unready_seconds >= 90 and (_unready_seconds - _last_force_restart_at) >= 60:
                        _last_force_restart_at = _unready_seconds
                        global _force_gateway_restart
                        _force_gateway_restart = True
                        log.warning(
                            f"  🔄  Gateway Restart : Bot stuck in reconnect loop for {_unready_seconds}s. "
                            "Setting force-restart flag to break out of py-cord internal loop..."
                        )
                        try:
                            ws = getattr(bot, "ws", None)
                            if ws is not None:
                                await ws.close(code=4000)
                                log.info("  🔌  Gateway Restart : WebSocket force-closed with code 4000.")
                        except Exception as ws_err:
                            log.debug(f"WebSocket force-close notice: {ws_err}")

        try:
            async with await get_session() as session:
                result = await session.execute(
                    select(BotLeaderLock).where(BotLeaderLock.id == 1)
                )
                lock = result.scalar_one_or_none()
                now_utc = await database_now(session)

                if lock and lock.leader_name == instance_name:
                    if in_gateway_cooldown():
                        await record_host_telemetry("STANDBY")
                    elif bot_online or _unready_seconds < 45:
                        lock.last_heartbeat = now_utc
                        await session.commit()
                        await record_host_telemetry("ACTIVE")

                elif lock and lock.leader_name != instance_name:
                    await record_host_telemetry("STANDBY")
                    log.warning(
                        f"  ⚠️  Cluster Failover: Host '{lock.leader_name}' claimed leadership lock — closing connection for '{instance_name}'..."
                    )
                    if radio_bots:
                        for r_bot in radio_bots:
                            try:
                                if r_bot.voice_watchdog.is_running():
                                    r_bot.voice_watchdog.cancel()
                            except Exception:
                                pass
                            try:
                                if hasattr(r_bot, "_player_worker_task") and not r_bot._player_worker_task.done():
                                    r_bot._player_worker_task.cancel()
                            except Exception:
                                pass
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
            err_str = str(e).lower()
            if any(term in err_str for term in ("1236", "1231", "1232", "11004", "getaddrinfo", "network location cannot be reached", "connection was aborted", "closing transport", "connection was closed", "connectiondoesnotexist", "closed in the middle", "dbapi")):
                log.info("  🔄  Cluster Failover: Database heartbeat momentarily paused (network blip); auto-retrying in next cycle...")
            else:
                log.error(f"  ❌  Cluster Failover: Error updating heartbeat for '{instance_name}' — {e}")


async def release_leadership() -> None:
    """Explicitly release the leader lock so the standby node can claim it immediately."""
    instance_name, _ = get_instance_info()
    try:
        async with await get_session() as session:
            result = await session.execute(
                select(BotLeaderLock).where(BotLeaderLock.id == 1)
            )
            lock = result.scalar_one_or_none()
            if lock and lock.leader_name == instance_name:
                lock.last_heartbeat = await database_now(session) - timedelta(seconds=60)
                await session.commit()
                log.info(f"  👑  Cluster Leader  : Leader lock released by '{instance_name}'")
    except Exception as e:
        log.error(f"  ❌  Cluster Failover: Failed to release leadership — {e}")
