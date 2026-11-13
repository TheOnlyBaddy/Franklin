# ============================================================
#  THE ARCHITECT BOT — database/failover.py
#  Automated multi-host failover using Supabase DB Leader Lock
#  Priority: Render 1 (Primary) (1) -> Render 2 (Backup) (2) -> Local (99)
# ============================================================

import calendar
import asyncio
import logging
import os
from datetime import datetime, timezone
from sqlalchemy import select
from database.db import get_session
from database.models import BotLeaderLock, HostTelemetry

log = logging.getLogger("architect")

# Priority map for hosts (Lower number = Higher Priority)
# 1. Render 1 (Primary) -> 2. Render 2 (Backup) -> 99. Local Machine
HOST_PRIORITIES = {
    "render-1": 1,
    "render-secondary": 1,
    "franklin-secondary": 1,
    "render1": 1,
    "render-2": 2,
    "render-michael": 2,
    "render-micheal": 2,
    "franklin-michael": 2,
    "franklin-micheal": 2,
    "render2": 2,
    "local": 99,
}

# Human-readable labels and emojis for boot announcements & status
HOST_DISPLAY_NAMES = {
    "render-1": ("🟣", "Render 1 (Primary)"),
    "render-secondary": ("🟣", "Render 1 (Primary)"),
    "franklin-secondary": ("🟣", "Render 1 (Primary)"),
    "render1": ("🟣", "Render 1 (Primary)"),
    "render-2": ("🟣", "Render 2 (Backup)"),
    "render-michael": ("🟣", "Render 2 (Backup)"),
    "render-micheal": ("🟣", "Render 2 (Backup)"),
    "franklin-michael": ("🟣", "Render 2 (Backup)"),
    "franklin-micheal": ("🟣", "Render 2 (Backup)"),
    "render2": ("🟣", "Render 2 (Backup)"),
    "local": ("🖥️", "Local Machine"),
}

# Priority sequence for sequential cluster failovers
FAILOVER_SEQUENCE = [
    "render-1",
    "render-2",
]

# Render monthly free-tier quota (hours per Render account, per calendar month)
RENDER_MONTHLY_LIMIT_HOURS = 750
RENDER_QUOTA_SAFETY_HOURS = 5               # Headroom to keep under the account allowance
RENDER_PREWARM_LEAD_HOURS = 1               # Wake the standby this long before handing over


def _render_nodes() -> list[str]:
    """The render nodes in failover order. 'local' needs no API control and is excluded."""
    return [n for n in FAILOVER_SEQUENCE if n != "local"]


def get_quota_thresholds(
    instance_name: str,
    shared_apps: int = 1,
    now_utc: datetime | None = None,
) -> tuple[int, int]:
    """
    Returns (prewarm_seconds, handover_seconds) for THIS node in the current month.

    These used to be fixed at 744h pre-warm / 745h hand over, which could never
    fire. They are compared against `seconds_this_month`, which counts runtime
    inside one calendar month and resets at rollover - and a calendar month holds
    at most 744 hours (31 days), only 720 in a 30-day month. So the pre-warm never
    triggered, the hand-over never triggered, and whichever node booted first
    simply held leadership for the entire month while its partner stayed suspended.

    Thresholds are now derived from the month we are actually in, split evenly
    across the render nodes, then capped by the account's free allowance.

    The last node in the sequence is deliberately exempt: it has nobody to hand
    over to, and the hand-over path releases the leader lock, so making it stand
    down on quota would take the bot offline outright. It runs to its allowance.
    """
    now_utc = now_utc or datetime.now(timezone.utc)
    shared_apps = max(1, int(shared_apps or 1))

    # Never exceed what the account actually grants, however the month is split.
    allowance_h = (RENDER_MONTHLY_LIMIT_HOURS - RENDER_QUOTA_SAFETY_HOURS) / shared_apps

    nodes = _render_nodes()
    canon = canonical_instance_name(instance_name)
    idx = nodes.index(canon) if canon in nodes else -1
    has_successor = 0 <= idx < len(nodes) - 1

    hours_in_month = calendar.monthrange(now_utc.year, now_utc.month)[1] * 24

    if not has_successor or len(nodes) < 2:
        # Nobody to hand over to. Standing down here does not move the work
        # anywhere, it just releases the leader lock and takes the bot offline
        # early, so never fire: return a threshold unreachable within the month.
        # If this node really does outrun the account allowance, Render suspends
        # it and the partner is resumed at month rollover - which at least keeps
        # the bot up until the quota is genuinely gone.
        handover_h = hours_in_month + 24.0
    else:
        fair_share_h = hours_in_month / len(nodes) / shared_apps
        handover_h = min(fair_share_h, allowance_h)

    prewarm_h = max(1.0, handover_h - RENDER_PREWARM_LEAD_HOURS)
    return int(prewarm_h * 3600), int(handover_h * 3600)


def canonical_instance_name(name: str | None) -> str:
    """Normalizes instance names to 'render-1' (Primary), 'render-2' (Backup), or 'local'."""
    norm = (name or "render-1").lower().strip()
    norm = norm.replace(" ", "-").replace("_", "-")
    if any(k in norm for k in ("michael", "micheal", "render-2", "render2", "franklin-2", "backup")):
        return "render-2"
    if "local" in norm:
        return "local"
    return "render-1"


def get_instance_info() -> tuple[str, int]:
    """Get the instance name, priority, and display label from environment variables."""
    raw_name = os.getenv("INSTANCE_NAME", "render-1").lower().strip()
    canon = canonical_instance_name(raw_name)
    priority = HOST_PRIORITIES.get(canon, HOST_PRIORITIES.get(raw_name, 1))
    return raw_name, priority


def get_instance_display() -> tuple[str, str]:
    """Return (emoji, formatted_display_name) for boot and logging messages."""
    raw_name = os.getenv("INSTANCE_NAME", "render-1").lower().strip()
    canon = canonical_instance_name(raw_name)
    return HOST_DISPLAY_NAMES.get(canon, HOST_DISPLAY_NAMES.get(raw_name, ("🟣", raw_name.capitalize())))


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


        # Find the first candidate that has sent a heartbeat within the last 20 seconds
        for cand in candidates:
            rec = all_hosts.get(cand) or all_hosts.get(cand.replace("render-", "franklin-"))
            if rec and rec.last_heartbeat:
                diff = (now_utc - rec.last_heartbeat).total_seconds()
                if diff <= 20 and rec.status in ("STANDBY", "ACTIVE"):
                    emoji, label = HOST_DISPLAY_NAMES.get(cand, ("🟣", cand.capitalize()))
                    trigger = "Standby armed · Instant takeover if active host disconnects (>15s)"
                    return cand, f"{emoji} {label}", HOST_PRIORITIES.get(cand, 99), trigger, True

        # If none are online in DB
        return None, "⚪ None *(All backup nodes offline)*", 0, "No active standby node detected in database", False

    # Static fallback if all_hosts is not provided
    if current == "local":
        next_name = "render-1"
        emoji, label = HOST_DISPLAY_NAMES.get(next_name, ("🟣", "Render 1 (Primary)"))
        trigger = "Auto-yields to Render 1 (Primary) when cloud primary node connects."
        return next_name, f"{emoji} {label}", HOST_PRIORITIES[next_name], trigger, False

    try:
        idx = FAILOVER_SEQUENCE.index(current)
        if idx + 1 < len(FAILOVER_SEQUENCE):
            next_name = FAILOVER_SEQUENCE[idx + 1]
            emoji, label = HOST_DISPLAY_NAMES.get(next_name, ("🟣", next_name.capitalize()))
            trigger = f"Auto-switches to {label} upon quota exhaustion or node offline."
            return next_name, f"{emoji} {label}", HOST_PRIORITIES[next_name], trigger, False
        else:
            next_name = "render-1"
            emoji, label = HOST_DISPLAY_NAMES.get(next_name, ("🟣", "Render 1 (Primary)"))
            trigger = "Cluster pool recycling: Re-evaluates highest priority node."
            return next_name, f"{emoji} {label}", HOST_PRIORITIES[next_name], trigger, False
    except ValueError:
        next_name = "render-1"
        emoji, label = HOST_DISPLAY_NAMES.get(next_name, ("🟣", "Render 1 (Primary)"))
        trigger = "Fallback to Render 1 (Primary) on leader failure."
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
    Resolves the Render API key for Render 1 (Primary) or Render 2 (Backup).
    - render-1 -> RENDER_API_KEY_1 / RENDER_API_KEY_SECONDARY
    - render-2 -> RENDER_API_KEY_2 / RENDER_API_KEY_MICHAEL / RENDER_API_KEY_MICHEAL
    """
    inst = canonical_instance_name(instance_name or os.getenv("INSTANCE_NAME", "render-1"))
    key_map = {
        "render-1": (
            os.getenv("RENDER_API_KEY_1", "")
            or os.getenv("RENDER_API_KEY_SECONDARY", "")
            or os.getenv("RENDER_API_KEY_MAIN", "")
        ),
        "render-2": (
            os.getenv("RENDER_API_KEY_2", "")
            or os.getenv("RENDER_API_KEY_MICHAEL", "")
            or os.getenv("RENDER_API_KEY_MICHEAL", "")
        ),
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
                timeout=aiohttp.ClientTimeout(total=1.5)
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


# Cache: instance_name -> service_id (never changes mid-run)
_render_service_id_cache: dict[str, str] = {}


async def get_render_service_id(instance_name: str) -> str | None:
    """
    Fetches and caches the Render service ID for the given instance.
    First checks explicit environment variables (e.g. RENDER_SERVICE_ID_MAIN / RENDER_SERVICE_ID_1).
    Falls back to querying the Render REST API to match by service name.
    """
    canon = canonical_instance_name(instance_name)
    if canon in _render_service_id_cache:
        return _render_service_id_cache[canon]

    # 1. Check explicit environment variables
    env_id_map = {
        "render-1": (
            os.getenv("RENDER_SERVICE_ID_1", "")
            or os.getenv("RENDER_SERVICE_ID_SECONDARY", "")
            or os.getenv("RENDER_SERVICE_ID_MAIN", "")
        ),
        "render-2": (
            os.getenv("RENDER_SERVICE_ID_2", "")
            or os.getenv("RENDER_SERVICE_ID_MICHAEL", "")
            or os.getenv("RENDER_SERVICE_ID_MICHEAL", "")
        ),
    }
    explicit_id = env_id_map.get(canon, "").strip()
    if explicit_id:
        _render_service_id_cache[canon] = explicit_id
        log.info(f"📋 Render service ID for '{instance_name}' (from env): {explicit_id}")
        return explicit_id

    api_key = get_render_api_key(instance_name)
    if not api_key:
        return None

    # Generate name variants based strictly on the requested instance_name
    raw = (instance_name or "").lower().strip()
    name_variants = {
        canon,
        raw,
        raw.replace("-", " "),
        raw.replace("render-", "franklin-"),
        raw.replace("render-", "franklin "),
        raw.replace("micheal", "michael"),
        raw.replace("render-", "franklin-").replace("micheal", "michael"),
        canon.replace("render-", "franklin-").replace("micheal", "michael"),
        canon.replace("-", " "),
    }

    try:
        import aiohttp
        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        async with aiohttp.ClientSession() as http_session:
            async with http_session.get(
                "https://api.render.com/v1/services?limit=50",
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=8)
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    # 1. Match by variant names
                    for item in data:
                        svc = item.get("service", item)
                        svc_name = svc.get("name", "").lower().strip()
                        svc_id = svc.get("id", "")
                        if svc_name in name_variants or any(v in svc_name for v in name_variants if v):
                            _render_service_id_cache[canon] = svc_id
                            log.info(f"📋 Render service ID for '{instance_name}': {svc_id} (name='{svc_name}')")
                            return svc_id

                    # 2. Fallback: return the first web service / background worker returned for this API key
                    if data:
                        svc = data[0].get("service", data[0])
                        svc_name = svc.get("name", "")
                        svc_id = svc.get("id", "")
                        _render_service_id_cache[canon] = svc_id
                        log.info(f"📋 Render service ID for '{instance_name}' (account fallback): {svc_id} (name='{svc_name}')")
                        return svc_id
                    web_services = [
                        item.get("service", item) for item in data
                        if item.get("service", item).get("type") in ("web_service", "background_worker")
                    ]
                    if len(web_services) == 1:
                        svc = web_services[0]
                        svc_id = svc.get("id", "")
                        svc_name = svc.get("name", "")
                        _render_service_id_cache[canon] = svc_id
                        log.info(f"📋 Render service ID for '{instance_name}' (sole web service): {svc_id} (name='{svc_name}')")
                        return svc_id
    except Exception as e:
        log.debug(f"Render service ID lookup failed for '{instance_name}': {e}")

    return None


async def suspend_render_service(instance_name: str) -> bool:
    """
    Suspends the Render service for the given instance via the Render API.
    Used when quota is exhausted to prevent Render from auto-restarting the container.
    Returns True if the suspend call succeeded.
    """
    service_id = await get_render_service_id(instance_name)
    if not service_id:
        log.warning(f"⚠️  Cannot suspend '{instance_name}': Render service ID not found.")
        return False

    api_key = get_render_api_key(instance_name)
    try:
        import aiohttp
        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        async with aiohttp.ClientSession() as http_session:
            async with http_session.post(
                f"https://api.render.com/v1/services/{service_id}/suspend",
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status in (200, 202):
                    log.warning(f"🔴 [Render Suspend] '{instance_name}' service suspended via API (quota exhausted).")
                    return True
                else:
                    body = await resp.text()
                    log.error(f"Render suspend failed for '{instance_name}': HTTP {resp.status} — {body[:200]}")
    except Exception as e:
        log.error(f"Render suspend error for '{instance_name}': {e}")

    return False


async def deploy_render_service(instance_name: str) -> bool:
    """
    Triggers a deploy of the latest Git commit for a Render service via the Render API.
    POST https://api.render.com/v1/services/{service_id}/deploys
    """
    service_id = await get_render_service_id(instance_name)
    if not service_id:
        log.warning(f"⚠️  Cannot deploy '{instance_name}': Render service ID not found.")
        return False

    api_key = get_render_api_key(instance_name)
    try:
        import aiohttp
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        async with aiohttp.ClientSession() as http_session:
            async with http_session.post(
                f"https://api.render.com/v1/services/{service_id}/deploys",
                headers=headers,
                json={"clearCache": "do_not_clear"},
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status in (200, 201, 202):
                    log.info(f"🚀 [Render Deploy] '{instance_name}' latest commit deployment triggered via API.")
                    return True
                else:
                    body = await resp.text()
                    log.error(f"Render deploy failed for '{instance_name}': HTTP {resp.status} — {body[:200]}")
    except Exception as e:
        log.error(f"Render deploy error for '{instance_name}': {e}")

    return False


async def resume_render_service(instance_name: str, trigger_deploy: bool = True) -> bool:
    """
    Resumes a suspended Render service and triggers a deploy of the latest Git commit via the Render API.
    Called by the active leader at month rollover to wake up higher-priority nodes or via /start command.
    Returns True if the resume call succeeded.
    """
    service_id = await get_render_service_id(instance_name)
    if not service_id:
        log.warning(f"⚠️  Cannot resume '{instance_name}': Render service ID not found.")
        return False

    api_key = get_render_api_key(instance_name)
    resumed = False
    try:
        import aiohttp
        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        async with aiohttp.ClientSession() as http_session:
            async with http_session.post(
                f"https://api.render.com/v1/services/{service_id}/resume",
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status in (200, 202):
                    log.info(f"🟢 [Render Resume] '{instance_name}' service resumed via API.")
                    resumed = True
                else:
                    body = await resp.text()
                    log.error(f"Render resume failed for '{instance_name}': HTTP {resp.status} — {body[:200]}")
    except Exception as e:
        log.error(f"Render resume error for '{instance_name}': {e}")

    if trigger_deploy:
        await deploy_render_service(instance_name)

    return resumed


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

                # Case 2: Any existing leader is currently active and healthy (< 15s) — stand by or suspend
                # To prevent destructive flapping, never preempt a healthy running leader!
                if time_diff < 15:
                    # Check if the active leader is within its 1-hour prewarm window before quota exhaustion
                    import config
                    configured_apps = getattr(config, "RENDER_SHARED_APPS", 1) or 1
                    prewarm_sec, handover_sec = get_quota_thresholds(lock.leader_name, configured_apps, now_utc)

                    leader_tel_res = await session.execute(
                        select(HostTelemetry).where(HostTelemetry.instance_name == lock.leader_name)
                    )
                    leader_tel = leader_tel_res.scalar_one_or_none()
                    is_prewarm = bool(leader_tel and leader_tel.seconds_this_month >= prewarm_sec)

                    if is_prewarm:
                        # Leader is within 1 hour of quota exhaustion — stay awake in standby to take over smoothly
                        log.info(
                            f"⏳ [Prewarm Standby] Leader '{lock.leader_name}' reached prewarm window ({leader_tel.seconds_this_month // 3600}h). "
                            f"'{instance_name}' standing by for upcoming handover in < 1h..."
                        )
                        await record_host_telemetry("STANDBY")
                        await asyncio.sleep(5)
                        continue

                    # If not in prewarm window and we are a lower-priority backup node on Render, suspend to save free hours!
                    auto_suspend = os.getenv("FAILOVER_AUTO_SUSPEND", "true").lower() in ("true", "1", "yes")
                    if auto_suspend and instance_name.startswith("render-") and priority > lock.priority:
                        used_h = (leader_tel.seconds_this_month // 3600) if leader_tel else 0
                        target_h = prewarm_sec // 3600
                        log.info(
                            f"💤 [Standby -> Suspend] Leader '{lock.leader_name}' (Priority {lock.priority}) is actively running "
                            f"({int(time_diff)}s ago, {used_h}h / {target_h}h). "
                            f"Suspending '{instance_name}' via Render API to preserve free hours until prewarm (1h before exhaustion)..."
                        )
                        await record_host_telemetry("STANDBY")
                        suspended = await suspend_render_service(instance_name)
                        if suspended:
                            log.info(f"🛑 [Standby -> Suspend] '{instance_name}' suspension requested. Sleeping for container shutdown...")
                            await asyncio.sleep(60)
                            continue
                        else:
                            await asyncio.sleep(15)
                            continue

                    log.info(
                        f"⏳ [Standby] Leader '{lock.leader_name}' (Priority {lock.priority}) is actively running "
                        f"(heartbeat {int(time_diff)}s ago). '{instance_name}' standing by..."
                    )
                    await record_host_telemetry("STANDBY")
                    await asyncio.sleep(5)
                    continue

                # Case 3: Current leader is stale (>=15s) -> Takeover!
                old_leader = lock.leader_name
                old_priority = lock.priority  # capture BEFORE overwriting
                lock.leader_name = instance_name
                lock.priority = priority
                lock.last_heartbeat = now_utc
                await session.commit()

                if time_diff >= 15:
                    log.warning(
                        f"  ⚡  Cluster Failover: Previous leader '{old_leader}' went offline "
                        f"({int(time_diff)}s idle). '{instance_name}' (Priority {priority}) taking over!"
                    )
                else:
                    log.info(
                        f"  👑  Cluster Leader  : '{instance_name}' (Priority {priority}) took over from "
                        f"lower-priority leader '{old_leader}' (Priority {old_priority})."
                    )
                await record_host_telemetry("ACTIVE")
                # Signal to main.py that radio bots must delay voice connection
                return True, True

        except Exception as e:
            log.error(f"Error checking leader lock: {e}. Retrying in 5s...")
            await asyncio.sleep(5)



# Force-restart flag: set by heartbeat watchdog, read by backoff monkey-patch in main.py
_force_gateway_restart: bool = False

# Deliberate gateway cooldown (Cloudflare IP block): set by main.py's connect loop so the
# watchdog doesn't treat a planned silence as a stuck connection.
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
    If a higher priority host takes over the lock, disconnects the bot gracefully.

    When quota is exhausted:
      - Releases leadership so next node can take over immediately
      - Suspends the Render service via API (prevents Render from auto-restarting
        the container, which would cause an infinite priority-preemption loop)

    At month rollover:
      - Active leader detects new month_key in DB
      - Resumes all higher-priority Render services that are currently suspended
      - Those nodes wake up, win the leader lock via priority, and take over
    """
    instance_name, priority = get_instance_info()

    if os.getenv("FAILOVER_ENABLED", "true").lower() == "false":
        return

    log.info(f"Started heartbeat loop for active instance '{instance_name}'.")

    # ── Standby node handling on leader startup ────────────────────────────────
    # By default, lower-priority nodes remain running in DB standby mode so they
    # can take over within 15 seconds if this leader crashes or exhausts quota.
    # Auto-suspension is only performed if explicitly requested via FAILOVER_AUTO_SUSPEND=true.
    auto_suspend_backups = os.getenv("FAILOVER_AUTO_SUSPEND", "true").lower() in ("true", "1", "yes")
    if auto_suspend_backups:
        canon_self = canonical_instance_name(instance_name)
        try:
            cur_idx = FAILOVER_SEQUENCE.index(canon_self)
            lower_nodes = FAILOVER_SEQUENCE[cur_idx + 1:]
        except ValueError:
            lower_nodes = []
        for _node in lower_nodes:
            if _node == "local":
                continue
            log.info(f"  💤  Cluster Suspend : '{instance_name}' is active — suspending lower-priority node '{_node}'...")
            await suspend_render_service(_node)
    else:
        log.info(f"  🛡️  Cluster Standby : Lower-priority nodes remain active in standby for instant zero-downtime failover.")

    # Track last seen month so we can detect rollover
    _last_month_seen: str = datetime.now(timezone.utc).strftime("%Y-%m")
    _unready_seconds: int = 0
    _has_ever_connected: bool = False
    _last_force_restart_at: int = -10 ** 6

    while not bot.is_closed():
        await asyncio.sleep(5)

        # Check true Discord gateway connectivity (both is_ready event and active websocket)
        ws = getattr(bot, "ws", None)
        ws_open = ws is not None and getattr(ws, "open", False)
        bot_online = hasattr(bot, "is_ready") and bot.is_ready() and ws_open
        if bot_online:
            _has_ever_connected = True
            _unready_seconds = 0
            _last_force_restart_at = -10 ** 6
        elif in_gateway_cooldown():
            # main.py is deliberately holding off (Cloudflare IP block). Don't count this
            # as a stuck connection and don't force-restart a connect we aren't attempting.
            _unready_seconds = 0
            _last_force_restart_at = -10 ** 6
        else:
            _unready_seconds += 5
            # 120s grace period during initial startup; 60s if it previously dropped after being online
            threshold = 60 if _has_ever_connected else 120
            if _unready_seconds >= threshold:
                # Check if another standby node is actually online before releasing leadership
                has_standby = False
                try:
                    async with await get_session() as chk_sess:
                        res = await chk_sess.execute(
                            select(HostTelemetry).where(
                                HostTelemetry.instance_name != instance_name,
                                HostTelemetry.status == "STANDBY"
                            )
                        )
                        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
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
                            "No standby nodes available to take over; continuing connection attempts..."
                        )
                    # Force-restart: if bot has been offline >90s, break py-cord's internal
                    # infinite reconnect loop by setting the flag and force-closing the
                    # WebSocket. The backoff monkey-patch in main.py checks this flag and
                    # raises GatewayNotFound to escape. Fire at most once per 60s — a window
                    # test fired twice per cycle against the 5s loop step.
                    if _unready_seconds >= 90 and (_unready_seconds - _last_force_restart_at) >= 60:
                        _last_force_restart_at = _unready_seconds
                        global _force_gateway_restart
                        _force_gateway_restart = True
                        log.warning(
                            f"  🔄  Gateway Restart : Bot stuck in reconnect loop for {_unready_seconds}s. "
                            "Setting force-restart flag to break out of py-cord internal loop..."
                        )
                        # Also try to force-close the WebSocket to trigger ConnectionClosed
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
                now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
                current_month = now_utc.strftime("%Y-%m")

                if lock and lock.leader_name == instance_name:
                    # Crucial: Only refresh heartbeat if bot is actually connected to Discord
                    # or still in early connection window (< 45s). Prevents offline node from
                    # holding the database lock hostage while failing to connect.
                    # release_leadership() only backdates the heartbeat, so without the
                    # cooldown guard this loop would re-stamp the lock within 5s and no
                    # standby node could ever take over while we sit out an IP block.
                    if in_gateway_cooldown():
                        await record_host_telemetry("STANDBY")
                    elif bot_online or _unready_seconds < 45:
                        lock.last_heartbeat = now_utc
                        await session.commit()
                        await record_host_telemetry("ACTIVE")

                    # ── Month rollover: resume higher-priority nodes ────────────────
                    if current_month != _last_month_seen:
                        _last_month_seen = current_month
                        log.info(f"  📅  Cluster Rollover: Month rollover to {current_month} — checking higher-priority nodes to resume...")
                        # Only resume nodes with higher priority (lower priority number) than us
                        canon_self = canonical_instance_name(instance_name)
                        for node in FAILOVER_SEQUENCE:
                            node_priority = HOST_PRIORITIES.get(node, 99)
                            if node_priority >= priority:
                                break  # All remaining nodes are equal or lower priority — stop
                            # Only resume render nodes (local machine doesn't need API control)
                            if node in ("local",):
                                continue
                            # Check their telemetry to confirm quota has reset for the new month
                            tel_res = await session.execute(
                                select(HostTelemetry).where(HostTelemetry.instance_name == node)
                            )
                            tel = tel_res.scalar_one_or_none()
                            if tel and tel.month_key == current_month:
                                log.info(f"  ✅  Cluster Rollover: '{node}' already reset for {current_month}, skipping resume.")
                                continue
                            log.info(f"  🔄  Cluster Rollover: Resuming higher-priority node '{node}' for new month {current_month}...")
                            await resume_render_service(node)

                    # ── Quota limit check ──────────────────────────────────────────
                    if instance_name.startswith("render-") or instance_name.startswith("franklin-"):
                        h_res = await session.execute(
                            select(HostTelemetry).where(HostTelemetry.instance_name == instance_name)
                        )
                        h_rec = h_res.scalar_one_or_none()

                        import config
                        configured_apps = getattr(config, "RENDER_SHARED_APPS", 1) or 1
                        prewarm_sec, safety_sec = get_quota_thresholds(
                            instance_name, configured_apps, now_utc.replace(tzinfo=timezone.utc)
                        )

                        # ── Pre-warm: resume next node before handover ─────────────
                        if h_rec and h_rec.seconds_this_month >= prewarm_sec:
                            canon_self = canonical_instance_name(instance_name)
                            try:
                                cur_idx = FAILOVER_SEQUENCE.index(canon_self)
                                next_nodes = FAILOVER_SEQUENCE[cur_idx + 1:]
                            except ValueError:
                                next_nodes = []
                            for next_node in next_nodes:
                                if next_node == "local":
                                    continue
                                # Only resume if not already running (no recent heartbeat)
                                tel_res = await session.execute(
                                    select(HostTelemetry).where(HostTelemetry.instance_name == next_node)
                                )
                                tel = tel_res.scalar_one_or_none()
                                already_alive = (
                                    tel and tel.last_heartbeat and
                                    (now_utc - tel.last_heartbeat).total_seconds() <= 20
                                )
                                if not already_alive:
                                    log.info(
                                        f"  🔆  Cluster Prewarm : '{instance_name}' reached {h_rec.seconds_this_month // 3600}h — pre-warming '{next_node}'..."
                                    )
                                    await resume_render_service(next_node)
                                break  # Only pre-warm the immediate next node

                        if h_rec and h_rec.seconds_this_month >= safety_sec:
                            used_hours = h_rec.seconds_this_month // 3600
                            log.warning(
                                f"  🚨  Cluster Quota   : '{instance_name}' reached {used_hours}h safety limit (shared {configured_apps}x apps) — yielding leadership..."
                            )
                            # Ensure next node is resumed
                            canon_self = canonical_instance_name(instance_name)
                            try:
                                cur_idx = FAILOVER_SEQUENCE.index(canon_self)
                                next_nodes = FAILOVER_SEQUENCE[cur_idx + 1:]
                            except ValueError:
                                next_nodes = []
                            for next_node in next_nodes:
                                if next_node != "local":
                                    await resume_render_service(next_node)
                                    break

                            # 1. Release the DB lock so the next node can take over immediately
                            await release_leadership()
                            await record_host_telemetry("EXHAUSTED")

                            # 2. Gracefully disconnect radio/voice bots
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

                            # 3. Close the main bot
                            await bot.close()

                            # 4. Suspend the Render service via API if self-suspend is desired
                            if auto_suspend_backups or os.getenv("RENDER_SUSPEND_SELF_ON_EXHAUST", "true").lower() == "true":
                                await suspend_render_service(instance_name)
                            break

                elif lock and lock.leader_name != instance_name:
                    await record_host_telemetry("STANDBY")
                    log.warning(
                        f"  ⚠️  Cluster Failover: Host '{lock.leader_name}' claimed leadership lock — closing connection for '{instance_name}'..."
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
            err_str = str(e).lower()
            if any(term in err_str for term in ("1236", "1231", "1232", "11004", "getaddrinfo", "network location cannot be reached", "connection was aborted", "closing transport", "connection was closed", "connectiondoesnotexist", "closed in the middle", "dbapi")):
                log.info(f"  🔄  Cluster Failover: Database heartbeat momentarily paused (network blip); auto-retrying in next cycle...")
            else:
                log.error(f"  ❌  Cluster Failover: Error updating heartbeat for '{instance_name}' — {e}")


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
                log.info(f"  👑  Cluster Leader  : Leader lock released by '{instance_name}'")
    except Exception as e:
        log.error(f"  ❌  Cluster Failover: Failed to release leadership — {e}")
