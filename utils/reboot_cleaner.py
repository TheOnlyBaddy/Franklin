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

async def safe_purge_channel(channel: discord.TextChannel) -> int:
    """
    Purges messages from a channel safely, respecting Discord's rate limits.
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
        log.error(f"Error fetching history for #{channel.name}: {e}")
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
                await channel.delete_messages(chunk)
                purged_count += len(chunk)
                # Sleep briefly between bulk delete requests to avoid rate limits
                await asyncio.sleep(1.0)
            except discord.HTTPException as e:
                log.error(f"Error bulk deleting chunk in #{channel.name}: {e}")
                # Fallback to individual delete if bulk fails
                to_individual.extend(chunk)
                
    # Individual delete messages older than 14 days
    if to_individual:
        for msg in to_individual:
            try:
                await msg.delete()
                purged_count += 1
                # Discord allows ~1-2 deletes per second per channel.
                # A 1.2s delay keeps the bot safely below the limit.
                await asyncio.sleep(1.2)
            except discord.NotFound:
                pass
            except discord.Forbidden:
                log.error(f"Permission Denied to delete message in #{channel.name}")
                break
            except discord.HTTPException as e:
                if e.status == 429:
                    # Dynamically sleep based on retry_after header, default to 5s
                    retry_after = getattr(e, 'retry_after', 5.0)
                    log.warning(f"Rate limited in #{channel.name}. Sleeping for {retry_after}s...")
                    await asyncio.sleep(retry_after + 0.5)
                    # Retry deleting the message once
                    try:
                        await msg.delete()
                        purged_count += 1
                        await asyncio.sleep(1.2)
                    except Exception:
                        pass
                else:
                    log.error(f"HTTP error during delete in #{channel.name}: {e}")
                    
    return purged_count

async def perform_server_reboot(guild: discord.Guild) -> dict[str, int]:
    """
    Clears the content of all text channels in the guild.
    Does not delete or nuke any channel (retains IDs, settings, permissions, etc.).
    Returns a dictionary of purged channel names and count of messages removed.
    """
    results = {}
    log.warning(f"⚠️ Starting full server reboot clear in: {guild.name}")
    
    # We iterate over text channels and purge them
    for channel in guild.text_channels:
        try:
            log.info(f"Reboot Purging: #{channel.name} ({channel.id})")
            purged = await safe_purge_channel(channel)
            results[channel.name] = purged
            if purged >= 0:
                log.info(f"✅ Purged {purged} messages from #{channel.name}")
        except discord.Forbidden:
            results[channel.name] = -1
            log.error(f"❌ Permission Denied: Cannot purge #{channel.name}")
        except Exception as e:
            results[channel.name] = -2
            log.error(f"❌ Error purging #{channel.name}: {e}")
            
    return results
