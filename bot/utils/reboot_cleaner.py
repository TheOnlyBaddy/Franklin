# ============================================================
#  THE ARCHITECT BOT — utils/reboot_cleaner.py
#  Safely clears message history of all text channels in a guild
#  without deleting or recreating channels (maintains IDs & config)
# ============================================================

import logging
import asyncio
from datetime import datetime, timezone, timedelta
import discord

log = logging.getLogger("architect.reboot")

async def purge_channel_threads(channel: discord.abc.Messageable) -> int:
    """
    Deletes all active and archived threads belonging to a text channel.
    Returns the count of deleted threads.
    """
    deleted_threads = 0
    if not isinstance(channel, (discord.TextChannel, discord.ForumChannel)):
        return 0

    # 1. Active threads
    try:
        threads = list(channel.threads)
        for thread in threads:
            try:
                await thread.delete()
                deleted_threads += 1
                await asyncio.sleep(0.3)
            except Exception as e:
                log.debug(f"Notice deleting active thread {getattr(thread, 'name', thread.id)}: {e}")
    except Exception as e:
        log.debug(f"Error listing active threads for #{getattr(channel, 'name', channel)}: {e}")

    # 2. Archived public and private threads
    try:
        if hasattr(channel, "archived_threads"):
            async for thread in channel.archived_threads(limit=None):
                try:
                    await thread.delete()
                    deleted_threads += 1
                    await asyncio.sleep(0.3)
                except Exception as e:
                    log.debug(f"Notice deleting archived thread {getattr(thread, 'name', thread.id)}: {e}")
    except Exception as e:
        log.debug(f"Error fetching archived threads for #{getattr(channel, 'name', channel)}: {e}")

    return deleted_threads


async def safe_purge_channel(channel: discord.abc.Messageable) -> int:
    """
    Purges messages and threads from a text or voice channel safely, respecting Discord's rate limits.
    Loops until the channel is completely clear (0 messages remaining) before returning.
    Separates messages under 14 days old (bulk deletable) from older messages.
    """
    # Delete all active and archived threads in the channel first
    await purge_channel_threads(channel)

    purged_total = 0
    now = datetime.now(timezone.utc)
    two_weeks_ago = now - timedelta(days=14)
    tried: set[int] = set()

    while True:
        try:
            # Fetch the next batch of messages
            batch = await channel.history(limit=100).flatten()
        except Exception as e:
            log.error(f"Error fetching history for {getattr(channel, 'name', channel)}: {e}")
            break

        if not batch:
            # Channel is fully empty!
            break

        if all(msg.id in tried for msg in batch):
            log.warning(f"Discord refuses to delete {len(batch)} messages in {getattr(channel, 'name', channel)}, leaving them")
            break
        tried.update(msg.id for msg in batch)

        to_bulk = []
        to_individual = []

        for msg in batch:
            created_at = msg.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)

            if created_at > two_weeks_ago:
                to_bulk.append(msg)
            else:
                to_individual.append(msg)

        # Bulk delete messages under 14 days old (max 100 per API request)
        if to_bulk:
            try:
                if hasattr(channel, "delete_messages") and len(to_bulk) > 1:
                    await channel.delete_messages(to_bulk)
                    purged_total += len(to_bulk)
                    await asyncio.sleep(1.2)  # Wait for bulk delete to settle on Discord's side
                else:
                    for m in to_bulk:
                        await m.delete()
                        purged_total += 1
                        await asyncio.sleep(0.35)
            except discord.HTTPException as e:
                if e.code == 10008 or e.status == 404:
                    log.debug(f"Notice: Bulk delete in {getattr(channel, 'name', channel)} hit non-existent message ({e}), purging remaining individually...")
                else:
                    log.debug(f"Notice: Bulk delete in {getattr(channel, 'name', channel)} falling back to single delete: {e}")
                for m in to_bulk:
                    try:
                        await m.delete()
                        purged_total += 1
                        await asyncio.sleep(0.35)
                    except Exception:
                        pass

        # Individually delete messages older than 14 days (Discord forbids bulk delete for >14d)
        if to_individual:
            for msg in to_individual:
                try:
                    await msg.delete()
                    purged_total += 1
                    await asyncio.sleep(0.35)
                except discord.NotFound:
                    pass
                except discord.Forbidden:
                    log.warning(f"Forbidden to delete message {msg.id} in {getattr(channel, 'name', channel)}")
                    # Cannot delete this message; break to prevent infinite loop
                    return purged_total
                except discord.HTTPException as e:
                    if e.status == 429:
                        retry_after = getattr(e, "retry_after", 2.0)
                        log.warning(f"Rate limited during individual delete, waiting {retry_after:.1f}s...")
                        await asyncio.sleep(retry_after)
                        try:
                            await msg.delete()
                            purged_total += 1
                        except Exception:
                            pass
                    else:
                        log.error(f"HTTP error during delete in {getattr(channel, 'name', channel)}: {e}")

        # Small pause between batches
        await asyncio.sleep(0.5)

    return purged_total


async def check_channel_has_content(channel: discord.abc.Messageable) -> bool:
    """
    Checks if a text or VC channel has any text messages or active/archived threads.
    Returns True if content is present, False if completely empty.
    """
    # 1. Check active threads
    if hasattr(channel, "threads"):
        try:
            if len(channel.threads) > 0:
                return True
        except Exception:
            pass

    # 2. Check archived threads
    if hasattr(channel, "archived_threads"):
        try:
            async for _ in channel.archived_threads(limit=1):
                return True
        except Exception:
            pass

    # 3. Check message history for at least 1 message
    try:
        batch = await channel.history(limit=1).flatten()
        if batch and len(batch) > 0:
            return True
    except discord.Forbidden:
        raise
    except Exception as e:
        log.debug(f"Error checking history for {getattr(channel, 'name', channel)}: {e}")

    return False


async def perform_server_reboot(guild: discord.Guild, progress_callback=None) -> dict[str, dict]:
    """
    Checks all text channels, voice channel text chats, and stage channels in the guild for content.
    If a channel has text/thread content, purges it completely.
    If a channel is empty (no messages/threads), skips purging and records it as skipped/empty.
    Returns a dictionary mapping channel labels to result dictionaries:
        {"status": "cleared"|"skipped"|"forbidden"|"error", "count": int}
    """
    results = {}
    log.warning(f"⚠️ Starting full server reboot check & reset in: {guild.name}")

    # Combine all text, voice, stage, and forum channels in guild
    all_channels = [
        ch for ch in guild.channels
        if isinstance(ch, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel, discord.ForumChannel))
    ]
    total_count = len(all_channels)

    for idx, channel in enumerate(all_channels, 1):
        prefix = "🔊 " if isinstance(channel, discord.VoiceChannel) else ("🎙️ " if isinstance(channel, discord.StageChannel) else "#")
        label = f"{prefix}{channel.name}"

        if progress_callback:
            try:
                await progress_callback(channel.name, idx, total_count, "🔍 Checking for content...")
            except Exception as e:
                log.debug(f"Progress callback exception: {e}")

        try:
            # Step 1: Inspect channel for content before attempting purge
            has_content = await check_channel_has_content(channel)

            if not has_content:
                log.info(f"⏭️ Skipped {label} ({idx}/{total_count}) — Channel is empty with no content.")
                results[label] = {"status": "skipped", "count": 0}
                if progress_callback:
                    try:
                        await progress_callback(channel.name, idx, total_count, "⏭️ Skipped (Empty)")
                    except Exception:
                        pass
                continue

            # Step 2: Content found — proceed to purge
            log.info(f"🗑️ Purging {label} ({idx}/{total_count}) — content found, clearing channel...")
            if progress_callback:
                try:
                    await progress_callback(channel.name, idx, total_count, "🗑️ Purging content...")
                except Exception:
                    pass

            purged = await safe_purge_channel(channel)
            if purged > 0:
                results[label] = {"status": "cleared", "count": purged}
                log.info(f"✅ Cleared {label} ({purged} messages purged).")
            else:
                results[label] = {"status": "skipped", "count": 0}
                log.info(f"⏭️ Skipped {label} (0 messages purged).")

            await asyncio.sleep(0.5)

        except discord.Forbidden:
            results[label] = {"status": "forbidden", "count": -1}
            log.error(f"❌ Permission Denied: Cannot access/purge {label}")
        except Exception as e:
            results[label] = {"status": "error", "count": -2}
            log.error(f"❌ Error checking/purging {label}: {e}")

    return results

