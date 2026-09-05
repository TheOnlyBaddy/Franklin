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
    Separates messages under 14 days old (bulk deletable) from older messages.
    """
    purged_count = 0
    now = datetime.now(timezone.utc)
    two_weeks_ago = now - timedelta(days=14)
    
    # Fetch all messages in the channel
    messages = []
    try:
        async for msg in channel.history(limit=None):
            messages.append(msg)
    except Exception as e:
        log.error(f"Error fetching history for {getattr(channel, 'name', channel)}: {e}")
        return -2

    if not messages:
        return 0

    to_bulk = []
    to_individual = []
    
    for msg in messages:
        created_at = msg.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
            
        if created_at > two_weeks_ago:
            to_bulk.append(msg)
        else:
            to_individual.append(msg)
            
    # Bulk delete messages under 14 days old (max 100 per API request)
    if to_bulk:
        for i in range(0, len(to_bulk), 100):
            chunk = to_bulk[i:i+100]
            try:
                if hasattr(channel, "delete_messages"):
                    await channel.delete_messages(chunk)
                else:
                    for m in chunk:
                        await m.delete()
                        await asyncio.sleep(0.3)
                purged_count += len(chunk)
                # Sleep briefly between bulk delete requests to avoid rate limits
                await asyncio.sleep(1.0)
            except discord.HTTPException as e:
                log.error(f"Error bulk deleting chunk in {getattr(channel, 'name', channel)}: {e}")
                # Fallback to individual delete if bulk fails
                to_individual.extend(chunk)
                
    # Individually delete messages older than 14 days (Discord forbids bulk delete for >14d)
    if to_individual:
        for msg in to_individual:
            try:
                await msg.delete()
                purged_count += 1
                # Discord rate limit for single message delete is ~5/sec per route
                await asyncio.sleep(0.35)
            except discord.NotFound:
                pass  # Message already gone
            except discord.Forbidden:
                log.warning(f"Forbidden to delete message {msg.id} in {getattr(channel, 'name', channel)}")
            except discord.HTTPException as e:
                if e.status == 429:
                    # Rate limit hit, back off dynamically
                    retry_after = getattr(e, 'retry_after', 2.0)
                    log.warning(f"Rate limited during individual delete, waiting {retry_after:.1f}s...")
                    await asyncio.sleep(retry_after)
                    try:
                        await msg.delete()
                        purged_count += 1
                    except Exception:
                        pass
                else:
                    log.error(f"HTTP error during delete in {getattr(channel, 'name', channel)}: {e}")
                    
    return purged_count

async def perform_server_reboot(guild: discord.Guild) -> dict[str, int]:
    """
    Clears the content of all text channels and voice channel text chats in the guild.
    Does not delete or nuke any channel (retains IDs, settings, permissions, etc.).
    Returns a dictionary of purged channel names and count of messages removed.
    """
    results = {}
    log.warning(f"⚠️ Starting full server reboot clear in: {guild.name}")
    
    # Combine text channels and voice channels (which have built-in text chat)
    all_channels = list(guild.text_channels) + list(guild.voice_channels)
    
    for channel in all_channels:
        prefix = "🔊 " if isinstance(channel, discord.VoiceChannel) else "#"
        label = f"{prefix}{channel.name}"
        try:
            log.info(f"Reboot Purging: {label} ({channel.id})")
            purged = await safe_purge_channel(channel)
            results[label] = purged
            if purged >= 0:
                log.info(f"✅ Purged {purged} messages from {label}")
        except discord.Forbidden:
            results[label] = -1
            log.error(f"❌ Permission Denied: Cannot purge {label}")
        except Exception as e:
            results[label] = -2
            log.error(f"❌ Error purging {label}: {e}")
            
    return results
