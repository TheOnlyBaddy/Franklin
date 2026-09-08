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
from database.models import BotLeaderLock, HostTelemetry

log = logging.getLogger("architect")

# Priority map for hosts (Lower number = Higher Priority)
# 1. Local Machine -> 2. Render (Main) -> 3. Render (Secondary) -> 4. Render (Baddy) -> 5. Render (Micheal)
HOST_PRIORITIES = {
    "local": 1,
    "render-main": 2,
    "franklin-main": 2,
    "render-secondary": 3,
    "franklin-secondary": 3,
    "render-baddy": 4,
    "franklin-baddy": 4,
    "render-micheal": 5,
    "franklin-micheal": 5,
}

# Human-readable labels and emojis for boot announcements & status
HOST_DISPLAY_NAMES = {
    "local": ("🖥️", "Local Machine"),
    "render-main": ("🟣", "Render (Main)"),
    "franklin-main": ("🟣", "Render (Main)"),
    "render-secondary": ("🟣", "Render (Secondary)"),
    "franklin-secondary": ("🟣", "Render (Secondary)"),
    "render-baddy": ("🟣", "Render (Baddy)"),
    "franklin-baddy": ("🟣", "Render (Baddy)"),
    "render-micheal": ("🟣", "Render (Micheal)"),
    "franklin-micheal": ("🟣", "Render (Micheal)"),
}


# Priority sequence for sequential cluster failovers
FAILOVER_SEQUENCE = [
    "local",
    "render-main",
    "render-secondary",
    "render-baddy",
    "render-micheal",
]

# Render monthly free-tier quotas and safety transition threshold (hours)
RENDER_MONTHLY_LIMIT_HOURS = 750
RENDER_SAFETY_FAILOVER_HOURS = 745


def canonical_instance_name(name: str | None) -> str:
    """Normalizes instance names (e.g. franklin-main -> render-main) for cluster matching."""
    norm = (name or "render-main").lower().strip()
    if norm.startswith("franklin-"):
        return "render-" + norm[9:]
    return norm


def get_instance_info() -> tuple[str, int]:
    """Get the instance name, priority, and display label from environment variables."""
    raw_name = os.getenv("INSTANCE_NAME", "render-main").lower().strip()
    canon = canonical_instance_name(raw_name)
    priority = HOST_PRIORITIES.get(canon, HOST_PRIORITIES.get(raw_name, 99))
    return raw_name, priority


def get_instance_display() -> tuple[str, str]:
    """Return (emoji, formatted_display_name) for boot and logging messages."""
    raw_name = os.getenv("INSTANCE_NAME", "render-main").lower().strip()
    canon = canonical_instance_name(raw_name)
    return HOST_DISPLAY_NAMES.get(canon, HOST_DISPLAY_NAMES.get(raw_name, ("☁️", raw_name.capitalize())))


def get_next_failover_node(current_instance: str, all_hosts: dict | None = None) -> tuple[str | None, str, int, str, bool]:
    """
    Determine the next node in line for failover.
    If all_hosts is provided, checks if candidate nodes are actually alive and standing by in the DB.
    Returns (next_node_name, next_display_name, next_priority, trigger_condition, is_online).
    """
    current = canonical_instance_name(current_instance)

    if all_hosts:
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        # Determine candidate sequence strictly after the current instance
        try:
            cur_idx = FAILOVER_SEQUENCE.index(current)
            candidates = FAILOVER_SEQUENCE[cur_idx + 1:]
        except ValueError:
            candidates = [n for n in FAILOVER_SEQUENCE if n != current]

        # For non-local nodes, allow cycling back to earlier render nodes if needed
        if current != "local":
            for n in FAILOVER_SEQUENCE:
                if n != "local" and n != current and n not in candidates:
                    candidates.append(n)

        # Find the first candidate that has sent a heartbeat within the last 45 seconds
        for cand in candidates:
            rec = all_hosts.get(cand) or all_hosts.get(cand.replace("render-", "franklin-"))
            if rec and rec.last_heartbeat:
                diff = (now_utc - rec.last_heartbeat).total_seconds()
                if diff <= 45 and rec.status in ("STANDBY", "ACTIVE"):
                    emoji, label = HOST_DISPLAY_NAMES.get(cand, ("🟣", cand.capitalize()))
                    trigger = "Standby armed · Instant takeover if active host disconnects (>35s)"
                    return cand, f"{emoji} {label}", HOST_PRIORITIES.get(cand, 99), trigger, True

        # If none are online in DB
        return None, "⚪ None *(All backup nodes offline)*", 0, "No active standby node detected in database", False

    # Static fallback if all_hosts is not provided
    if current == "local":
        next_name = "render-main"
        emoji, label = HOST_DISPLAY_NAMES.get(next_name, ("🟣", "Render (Main)"))
        trigger = "Instant standby takeover upon Local Machine disconnect (35s heartbeat timeout)."
        return next_name, f"{emoji} {label}", HOST_PRIORITIES[next_name], trigger, False

    try:
        idx = FAILOVER_SEQUENCE.index(current)
        if idx + 1 < len(FAILOVER_SEQUENCE):
            next_name = FAILOVER_SEQUENCE[idx + 1]
            emoji, label = HOST_DISPLAY_NAMES.get(next_name, ("🟣", next_name.capitalize()))
            trigger = f"Auto-switches to {label} upon quota exhaustion or node offline."
            return next_name, f"{emoji} {label}", HOST_PRIORITIES[next_name], trigger, False
        else:
            next_name = "render-main"
            emoji, label = HOST_DISPLAY_NAMES.get(next_name, ("🟣", "Render (Main)"))
            trigger = "Cluster pool recycling: Re-evaluates highest priority node."
            return next_name, f"{emoji} {label}", HOST_PRIORITIES[next_name], trigger, False
    except ValueError:
        next_name = "render-main"
        emoji, label = HOST_DISPLAY_NAMES.get(next_name, ("🟣", "Render (Main)"))
        trigger = "Fallback to Render Main on leader failure."
        return next_name, f"{emoji} {label}", HOST_PRIORITIES.get(next_name, 2), trigger, False


_render_api_cache: dict[str, tuple[datetime, int]] = {}


def _clean_render_key(raw_key: str | None) -> str:
    if not raw_key:
        return ""
    cleaned = raw_key.strip().strip("'\"")
    if cleaned.startswith("rrnd_"):
        cleaned = "rnd_" + cleaned[5:]
    return cleaned


def get_render_api_key(instance_name: str | None = None) -> str:
    """
    Resolves the Render API key for a specific host node or general account.
    Supports 4 distinct Render accounts:
    - render-main / franklin-main           -> RENDER_API_KEY_MAIN / RENDER_API_KEY_1
    - render-secondary / franklin-secondary -> RENDER_API_KEY_SECONDARY / RENDER_API_KEY_2
    - render-baddy / franklin-baddy         -> RENDER_API_KEY_BADDY / RENDER_API_KEY_3
    - render-micheal / franklin-micheal     -> RENDER_API_KEY_MICHEAL / RENDER_API_KEY_4
    - fallback                              -> RENDER_API_KEY
    """
    inst = canonical_instance_name(instance_name or os.getenv("INSTANCE_NAME", "render-main"))
    key_map = {
        "render-main": os.getenv("RENDER_API_KEY_MAIN", "") or os.getenv("RENDER_API_KEY_1", ""),
        "render-secondary": os.getenv("RENDER_API_KEY_SECONDARY", "") or os.getenv("RENDER_API_KEY_2", ""),
        "render-baddy": os.getenv("RENDER_API_KEY_BADDY", "") or os.getenv("RENDER_API_KEY_3", ""),
        "render-micheal": os.getenv("RENDER_API_KEY_MICHEAL", "") or os.getenv("RENDER_API_KEY_4", ""),
    }
    key = key_map.get(inst)
    if key:
        return _clean_render_key(key)
    return _clean_render_key(os.getenv("RENDER_API_KEY", ""))


async def fetch_render_active_services_count(instance_name: str | None = None) -> int | None:
    """
    Automatically queries the Render REST API to detect how many active
    services are currently running on the given Render account.
    Caches results per API key for 5 minutes to avoid rate limits.
    """
    global _render_api_cache
    api_key = get_render_api_key(instance_name)
    if not api_key:
        return None

    now = datetime.now(timezone.utc)
    cached = _render_api_cache.get(api_key)
    if cached and (now - cached[0]).total_seconds() < 300:
        return cached[1]

    try:
        import aiohttp
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        }
        async with aiohttp.ClientSession() as http_session:
            async with http_session.get(
                "https://api.render.com/v1/services?limit=50",
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=5)
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    active_count = 0
                    for item in data:
                        svc = item.get("service", item)
                        suspended = svc.get("suspended", "")
                        if suspended != "suspended":
                            active_count += 1

                    _render_api_cache[api_key] = (now, active_count)
                    return active_count
                else:
                    log.debug(f"Render API returned status {resp.status} for instance {instance_name}")
    except Exception as e:
        log.debug(f"Render API service count check notice for {instance_name}: {e}")

    return cached[1] if cached else None


async def record_host_telemetry(status: str) -> None:
    """
    Tracks runtime seconds and health status for this host in the database.
    Accumulates runtime seconds per calendar month (matching Render's monthly 750h limit).
    """
    instance_name, priority = get_instance_info()
    emoji, display_name = get_instance_display()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    current_month = now_utc.strftime("%Y-%m")

    try:
        async with await get_session() as session:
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
                # Check if month rolled over -> reset usage to 0 on 1st of month
                if host.month_key != current_month:
                    host.month_key = current_month
                    host.seconds_this_month = 0

                diff = (now_utc - host.last_heartbeat).total_seconds()
                if 0 < diff <= 90:
                    host.seconds_this_month += int(diff)

                host.status = status
                host.last_heartbeat = now_utc

            await session.commit()
    except Exception as e:
        log.debug(f"Host telemetry update notice for {instance_name}: {e}")


async def wait_for_leadership() -> tuple[bool, bool]:
    """
    Checks the database to determine if this instance should become active.
    If a higher-priority host is alive, stays in a standby loop.

    Returns:
        (True, was_takeover) — True when leadership is acquired.
        was_takeover is True if we preempted or failed-over from another host
        (so the caller can delay voice startup to let the old host's voice
        sessions expire on Discord's side before connecting).
    """
    instance_name, priority = get_instance_info()
    
    # Bypass failover if explicitly disabled
    if os.getenv("FAILOVER_ENABLED", "true").lower() == "false":
        log.info("Multi-host failover disabled in env. Operating as single instance.")
        return True, False

    log.info(f"  🔍  Cluster Node   : Verifying Leader Node for '{instance_name}' (Priority {priority})...")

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
                    log.info(f"  👑  Cluster Leader : '{instance_name}' Node is ACTIVE & Dominant")
                    await record_host_telemetry("ACTIVE")
                    return True, False  # first boot, no previous host to collide with

                time_diff = (now_utc - lock.last_heartbeat).total_seconds()

                # Case 1: We are already the leader
                if lock.leader_name == instance_name:
                    lock.last_heartbeat = now_utc
                    await session.commit()
                    log.info(f"  👑  Cluster Leader : '{instance_name}' Node is ACTIVE & Dominant")
                    await record_host_telemetry("ACTIVE")
                    return True, False  # resuming our own previous session — no collision

                # Case 2: Higher priority host is currently active — stand by
                if lock.priority < priority and time_diff < 35:
                    log.info(
                        f"⏳ [Standby] Leader '{lock.leader_name}' (Priority {lock.priority}) is active "
                        f"(heartbeat {int(time_diff)}s ago). '{instance_name}' standing by..."
                    )
                    await record_host_telemetry("STANDBY")
                    await asyncio.sleep(15)
                    continue

                # Case 3: Current leader is stale (>35s) or lower-priority -> Takeover!
                old_leader = lock.leader_name
                old_priority = lock.priority  # capture BEFORE overwriting
                lock.leader_name = instance_name
                lock.priority = priority
                lock.last_heartbeat = now_utc
                await session.commit()

                if time_diff >= 35:
                    log.warning(
                        f"⚡ [Failover Triggered] Previous leader '{old_leader}' went offline "
                        f"(idle for {int(time_diff)}s). '{instance_name}' (Priority {priority}) taking over!"
                    )
                else:
                    log.info(
                        f"👑 [Priority Preemption] '{instance_name}' (Priority {priority}) took over from "
                        f"lower-priority leader '{old_leader}' (Priority {old_priority})."
                    )
                await record_host_telemetry("ACTIVE")
                # Signal to main.py that radio bots must delay voice connection
                return True, True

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
                    await record_host_telemetry("ACTIVE")

                    # Check monthly quota limit for Render nodes (safety auto-switchover)
                    if instance_name.startswith("render-") or instance_name.startswith("franklin-"):
                        h_res = await session.execute(
                            select(HostTelemetry).where(HostTelemetry.instance_name == instance_name)
                        )
                        h_rec = h_res.scalar_one_or_none()
                        if h_rec and h_rec.seconds_this_month >= (RENDER_SAFETY_FAILOVER_HOURS * 3600):
                            log.warning(
                                f"🚨 [Quota Limit Reached] '{instance_name}' reached {h_rec.seconds_this_month // 3600}h "
                                f"(>= {RENDER_SAFETY_FAILOVER_HOURS}h safety limit). Gracefully yielding leadership to next node..."
                            )
                            await release_leadership()
                            await record_host_telemetry("STANDBY")
                            if radio_bots:
                                for r_bot in radio_bots:
                                    try:
                                        if r_bot.voice_watchdog.is_running():
                                            r_bot.voice_watchdog.cancel()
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
                elif lock and lock.leader_name != instance_name:
                    await record_host_telemetry("STANDBY")
                    log.warning(
                        f"⚠️ [Leadership Lost] Host '{lock.leader_name}' claimed leadership. "
                        f"Closing Discord connection for '{instance_name}' to prevent duplicate voice/message conflicts..."
                    )
                    if radio_bots:
                        for r_bot in radio_bots:
                            # Stop watchdog and player worker before disconnecting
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
                            # Disconnect voice cleanly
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
            err_str = str(e)
            if any(term in err_str for term in ("1236", "1231", "1232", "11004", "getaddrinfo", "network location cannot be reached", "connection was aborted", "closing transport")):
                log.info(f"🔄 Database heartbeat momentarily paused (network blip); auto-retrying in next cycle...")
            else:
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
