# ============================================================
#  THE ARCHITECT BOT — utils/reboot_cleaner.py
#  Safely clears message history of all text channels in a guild
#  without deleting or recreating channels (maintains IDs & config)
# ============================================================

import logging
import discord

log = logging.getLogger("architect.reboot")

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
            # limit=None means it will delete ALL messages from this channel
            purged = await channel.purge(limit=None)
            results[channel.name] = len(purged)
            log.info(f"✅ Purged {len(purged)} messages from #{channel.name}")
        except discord.Forbidden:
            results[channel.name] = -1
            log.error(f"❌ Permission Denied: Cannot purge #{channel.name}")
        except Exception as e:
            results[channel.name] = -2
            log.error(f"❌ Error purging #{channel.name}: {e}")
            
    return results
