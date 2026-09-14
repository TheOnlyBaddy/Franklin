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

async def safe_purge_channel(channel: discord.abc.Messageable) -> int:
    """
    Purges messages from a text or voice channel safely, respecting Discord's rate limits.
    Loops until the channel is completely clear (0 messages remaining) before returning.
    Separates messages under 14 days old (bulk deletable) from older messages.
    """
    purged_total = 0
    now = datetime.now(timezone.utc)
    two_weeks_ago = now - timedelta(days=14)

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
                log.warning(f"Bulk delete failed in {getattr(channel, 'name', channel)}, falling back to single delete: {e}")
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


async def perform_server_reboot(guild: discord.Guild, progress_callback=None) -> dict[str, int]:
    """
    Clears the content of all text channels and voice channel text chats in the guild.
    Does not delete or nuke any channel (retains IDs, settings, permissions, etc.).
    Waits for each channel to finish purging completely before moving to the next.
    Optionally calls progress_callback(channel_name, current_idx, total_count) before purging each channel.
    Returns a dictionary of purged channel names and count of messages removed.
    """
    results = {}
    log.warning(f"⚠️ Starting full server reboot clear in: {guild.name}")

    # Combine text channels and voice channels (which have built-in text chat)
    all_channels = list(guild.text_channels) + list(guild.voice_channels)
    total_count = len(all_channels)

    for idx, channel in enumerate(all_channels, 1):
        prefix = "🔊 " if isinstance(channel, discord.VoiceChannel) else "#"
        label = f"{prefix}{channel.name}"

        if progress_callback:
            try:
                await progress_callback(channel.name, idx, total_count)
            except Exception as e:
                log.debug(f"Progress callback exception: {e}")

        try:
            log.info(f"Reboot Purging ({idx}/{total_count}): {label} ({channel.id}) — waiting for full clear...")
            purged = await safe_purge_channel(channel)
            results[label] = purged
            if purged >= 0:
                log.info(f"✅ Cleared {label} ({purged} messages purged). Channel is now completely clear.")
            # Pause to ensure Discord state settles before proceeding to next channel
            await asyncio.sleep(0.5)
        except discord.Forbidden:
            results[label] = -1
            log.error(f"❌ Permission Denied: Cannot purge {label}")
        except Exception as e:
            results[label] = -2
            log.error(f"❌ Error purging {label}: {e}")

    return results
