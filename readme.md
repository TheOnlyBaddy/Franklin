<div align="center">

```
 ██████╗ ██╗ ██████╗██╗  ██╗███╗   ███╗███████╗███╗   ██╗
 ██╔══██╗██║██╔════╝██║  ██║████╗ ████║██╔════╝████╗  ██║
 ██████╔╝██║██║     ███████║██╔████╔██║█████╗  ██╔██╗ ██║
 ██╔══██╗██║██║     ██╔══██║██║╚██╔╝██║██╔══╝  ██║╚██╗██║
 ██║  ██║██║╚██████╗██║  ██║██║ ╚═╝ ██║███████╗██║ ╚████║
 ╚═╝  ╚═╝╚═╝ ╚═════╝╚═╝  ╚═╝╚═╝     ╚═╝╚══════╝╚═╝  ╚═══╝
```

# The Architect Bot
### Master Controller of The Richmen's Estate

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Pycord](https://img.shields.io/badge/Pycord-2.4.1-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://pycord.dev)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15+-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://postgresql.org)
[![License](https://img.shields.io/badge/License-Private-C9A84C?style=for-the-badge)](.)

*A luxury-grade Discord bot built for a premium multi-community server.*

</div>

---

## ◆ Overview

The Architect Bot is the master controller of **The Richmen's** — a luxury-themed Discord community for gamers, content creators, streamers, and setup enthusiasts. Built from scratch in Python, it handles everything from member onboarding to XP progression, moderation, YouTube notifications, automated character-themed game news network, and server automation.

---

## ◆ Feature Modules

| Module | Description |
|--------|-------------|
| `welcome.py` | Member join/leave events, welcome embeds, orientation DMs |
| `verification.py` | Button verification gate, The Stranger → The Gentlemen flow, verify-logs |
| `leveling.py` | XP system, rank progression, `/rank`, `/leaderboard`, anti-spam |
| `roles.py` | Button role menus — interest, platform, region, ping, age, gender roles |
| `moderation.py` | Full warning escalation (5-strike), timeout, kick, ban, tempban |
| `cases.py` | `/case` history, persistent staff notes, auto-mute for mass mentions |
| `logging.py` | Role logs, voice logs, invite tracking, message edit/delete logs |
| `admin.py` | Server management commands, announcements, lock/unlock, rules |
| `tickets.py` | Private thread tickets, staff claim, transcript on close |
| `utility.py` | `/suggest`, `/poll`, `/reminder`, `/embed`, `/dm` |
| `announcements.py` | Scheduled announcements with `/schedule` |
| `birthday.py` | Birthday system, auto-announce on the day |
| `fun.py` | `/coinflip`, `/8ball`, `/quote` |
| `interactions.py` | `/highfive`, `/rps`, `/roast`, `/compliment`, `/topic` |
| `trivia.py` | Live trivia with Open Trivia DB, reaction answers, score tracking |
| `giveaway.py` | Timed giveaways, auto winner selection, `/reroll` |
| `xp_events.py` | XP multiplier events, voice XP, XP decay, channel multipliers |
| `streaks.py` | Daily XP bonus, streak multipliers, `/streak leaderboard` |
| `starboard.py` | Star reaction highlights board, live count updates |
| `wordfilter.py` | Persistent custom word filter, exempt channels, edit detection |
| `stats.py` | Personal stats card — level, XP, messages, rank, warnings |
| `server_tools.py` | Lockdown, raid detection, ban list, mass role, XP ignore |
| `afk.py` | AFK status, nickname tagging, mention notifications |
| `youtube.py` | YouTube Spotlight polling, Shorts/Live/Video detection, creator slogans |
| `news.py` | Multiverse game news network, automated news polling (GTA, Valorant, Minecraft) and real-time news mirroring (GTA weekly, Valorant Patch Notes, Esports, Skin Bundles) |
| `setups.py` | Premium desk/PC setups showcase, specification sheets, advice thread management, community wishlist scraper, and weekly Setup Champion contests |
| `tts.py` | Voice Channel Text-to-Speech system with 35+ native female voices (Indian regional & global languages), active VC member filter, and instant auto-disconnect |

---

## ◆ Stack

```
Language      Python 3.11+
Framework     Pycord 2.8.1 (DAVE protocol voice encryption)
Voice Audio   edge-tts + static-ffmpeg + PyNaCl + davey
Database      PostgreSQL 15+ via SQLAlchemy async + asyncpg (Supabase)
ORM           SQLAlchemy 2.0 with Alembic migrations
HTTP          aiohttp for news network & YouTube Spotlight scraping
Hosting       4-Node Automated Failover Cluster on Render (Singapore, Frankfurt, Ohio, Virginia)
```

---

## ◆ Database Schema

| Table | Purpose |
|-------|---------|
| `member_xp` | XP, levels, message counts per member |
| `warnings` | Warning records with strike count |
| `moderation_actions` | Kick, ban, timeout history |
| `staff_notes` | Persistent private staff notes |
| `birthdays` | Member birthday records |
| `filtered_words` | Persistent word filter entries |
| `filter_exempt_channels` | Channels exempt from word filter |
| `xp_ignored_channels` | Channels excluded from XP earning |
| `role_menus` | Role menu message tracking |
| `youtube_feeds` | YouTube feed tracking |
| `published_news` | News tracker preventing double-posts |
| `user_setup_profiles` | Member hardware and PC specification configurations |
| `setup_posts` | Setup showcase card messages and rating aggregates |
| `setup_votes` | Setup ratings votes (aesthetics, cables, potato ratings) |
| `setup_help_records` | Resolved advice threads and helpful mentors |
| `setup_wishlist_items` | Community product recommendations and wishlist |
| `setup_wishlist_votes` | Member votes on community product recommendations |
| `bot_leader_lock` | Multi-host failover state, current active leader, priority, and heartbeat timestamps |

---

## ◆ Quick Start

### Prerequisites
- Python 3.11+
- PostgreSQL 15+
- A Discord bot token with all Privileged Gateway Intents enabled

### Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/architect-bot.git
cd architect-bot

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy and fill in environment variables
cp .env.example .env
```

### Database Setup

```sql
CREATE DATABASE architect_bot;
CREATE USER architect WITH PASSWORD 'your_password';
GRANT ALL PRIVILEGES ON DATABASE architect_bot TO architect;
GRANT ALL ON SCHEMA public TO architect;
ALTER SCHEMA public OWNER TO architect;
```

### Run

```bash
python main.py
```

To test the website on a Windows PC, double-click `run_local.bat`. Sign-in is off there, so only this PC can open it.

---

## ◆ Environment Variables

| Variable | Description |
|----------|-------------|
| `DISCORD_TOKEN` | Your bot token from Discord Developer Portal |
| `GUILD_ID` | Your Discord server ID |
| `DATABASE_URL` | PostgreSQL connection string |
| `CHANNEL_*` | Channel IDs for each bot function |
| `ROLE_*` | Role IDs for rank and staff hierarchy |
| `YT_CHANNEL_*` | YouTube channel IDs for Spotlight |
| `DISCORD_CH_*` | Discord channel IDs for YouTube notifications |
| `WEBHOOK_*` | Webhook URLs for game news channels |
| `WELCOME_GIF` | Standard welcome banner Tenor/direct GIF link |
| `WELCOME_DM_GIF` | Standard join DMs Tenor/direct GIF link |
| `BOOST_PERKS_GIF` | Server Booster announcement Tenor/direct GIF link |
| `BOT_ONLINE_GIF` | Startup online announcement Tenor/direct GIF link |

See `.env.example` for the full list.

---

## ◆ Staff Hierarchy

```
👑 The Godfather      — Full administrator, all commands (Godfather role ID or Admin bypass)
💼 The Underboss      — Full moderation, all commands
🏛️ The Consigliere   — Ban, kick, clear warnings, lockdown
⚖️ The Lawyer         — Ban, kick, manage warnings
🛡️ The Enforcer      — Kick, timeout (24h max), warnings
🔰 The Soldier        — Timeout (1h max), basic warnings
🔹 The Associate      — Issue warnings, monitor channels
🔸 The Prospect       — Issue warnings only
```

---

## ◆ Rank Progression

```
Level  0  →  The Castaway
Level  1  →  The Deckhand
Level  5  →  The Cabin Boy
Level 10  →  The Rookie
Level 15  →  The Supernova
Level 20  →  The Vice Admiral
Level 25  →  The Fleet Admiral
Level 30  →  The Warlord
Level 35  →  The Yonko
Level 40  →  The King of The Richmen's
```

XP Formula: `100 × level^1.5` per level threshold

---

## ◆ Command Reference

### 🎮 Leveling
| Command | Access | Description |
|---------|--------|-------------|
| `/rank [member]` | Everyone | View rank card and XP progress |
| `/leaderboard` | Everyone | Top 10 members by XP in The Richmen's |
| `/stats [member]` | Everyone | View personal stats card |
| `/streak check [member]` | Everyone | View daily activity streak |
| `/streak leaderboard` | Everyone | Top streaks in the server |
| `/givexp @member amount` | Staff | Award XP manually |
| `/setlevel @member level` | Staff | Set member level directly |
| `/resetxp @member` | Staff | Wipe member XP and reset to Level 0 |
| `/xpmultiplier multiplier duration` | Staff | Toggle a multiplier XP event (e.g. 2.0 for 24h) |
| `/xpstatus` | Everyone | Check active XP multiplier status |
| `/channelxp #channel multiplier` | Staff | Set channel XP multiplier. Set multiplier to 0 to remove |
| `/channelxplist` | Staff | View all channel XP multipliers |
| `/xpignore #channel` | Staff | Toggle XP earning on/off for a channel |
| `/xpignorelist` | Staff | View all XP-ignored channels |
| `/test-weekly-leaderboard` | Staff | 🛠️ **[Test Command]** Force the weekly leaderboard to post immediately |

### 🛡️ Moderation
| Command | Access | Description |
|---------|--------|-------------|
| `/warn @member reason` | All Staff | Issue warning (5-strike escalation) |
| `/warnings @member` | All Staff | View member warnings |
| `/clearwarnings @member` | Consigliere+ | Clear all warnings for a member |
| `/timeout @member duration reason` | Soldier+ | Apply timeout |
| `/untimeout @member reason` | Soldier+ | Remove timeout |
| `/kick @member reason` | Enforcer+ | Kick member |
| `/ban @member reason [delete_days]` | Lawyer+ | Permanent ban |
| `/tempban @member duration reason` | Lawyer+ | Temporary ban with auto-unban |
| `/unban user_id reason` | Lawyer+ | Unban user |
| `/purge amount` | Soldier+ | Delete messages in bulk |
| `/report @member reason` | Everyone | Report a member to staff |
| `/case @member` | All Staff | Full case history (warnings, actions, notes) |
| `/note @member note_text` | All Staff | Add a persistent staff note |
| `/clearnotes @member` | All Staff | Clear all staff notes for a member |
| `/slowsuggest #channel` | Staff | Analyze a channel and suggest a slowmode setting |
| `/wordfilter add word` | Moderator+ | Add a word to the filter |
| `/wordfilter remove word` | Moderator+ | Remove a word from the filter |
| `/wordfilter list` | Moderator+ | View all filtered words |
| `/wordfilter exempt #channel` | Staff | Toggle word filter exemption for a channel |

### 🔧 Server Management
| Command | Access | Description |
|---------|--------|-------------|
| `/announce title message #channel [ping_everyone]` | Staff | Post announcement embed |
| `/schedule title message delay #channel [ping_everyone]` | Staff | Schedule a future announcement |
| `/scheduled` | Staff | View all pending scheduled announcements |
| `/lock #channel [reason]` | Staff | Lock channel |
| `/unlock #channel [reason]` | Staff | Unlock channel |
| `/slowmode seconds #channel` | Soldier+ | Set channel slowmode |
| `/slowmodeall seconds` | Staff | Apply slowmode to all channels |
| `/lockdown [reason]` | Consigliere+ | Lock every channel in the server |
| `/unlockdown` | Consigliere+ | Lift server lockdown |
| `/massrole action @role` | Godfather+ | Mass assign/remove role to all members |
| `/pin message_id` | Staff | Pin a message by ID |
| `/move @member #voice-channel` | Staff | Move member to a voice channel |
| `/setnick @member nickname` | Soldier+ | Change a member's nickname |
| `/memberinfo @member` | Everyone | View detailed info about a member |
| `/roleinfo @role` | Everyone | View info about a role |
| `/serverinfo` | Everyone | Server statistics |
| `/botinfo` | Everyone | Bot uptime and status |
| `/sync` | Godfather | Force sync slash commands |
| `/shutdown` | Godfather | Clean bot shutdown |
| `/reboot` | Godfather | Reboot server by clearing all message contents |
| `/serverrules #channel` | Staff | Post the formatted server rules embed |
| `/setup-boost-perks #channel` | Staff | Post the premium booster perks directory card |
| `/test-raid` | Staff | 🛠️ **[Test Command]** Simulate a mock raid storm and trigger server lockdown |

### 🎉 Engagement
| Command | Access | Description |
|---------|--------|-------------|
| `/giveaway start prize duration [winners]` | Staff | Start timed giveaway in `#active-giveaways` |
| `/giveaway reroll message_id` | Staff | Reroll giveaway winner |
| `/trivia` | Everyone | Start live trivia question |
| `/triviascore [member]` | Everyone | View trivia score |
| `/poll question option1 option2 [option3] [option4]` | Staff | Create reaction poll |
| `/suggest suggestion` | Everyone | Submit suggestion to staff |
| `/reminder duration message` | Everyone | Set personal DM reminder |
| `/coinflip` | Everyone | Flip a coin |
| `/8ball question` | Everyone | Magic 8 ball |
| `/quote` | Everyone | Random luxury empire quote |
| `/highfive @member` | Everyone | Send a high five |
| `/rps choice` | Everyone | Rock paper scissors |
| `/roast @member` | Everyone | Playful roast |
| `/compliment @member` | Everyone | Luxury compliment |
| `/topic` | Everyone | Random conversation starter |
| `/afk [reason]` | Everyone | Set AFK status |

### 🎬 YouTube Spotlight
| Command | Access | Description |
|---------|--------|-------------|
| `/spotlight list` | Everyone | View featured creators |
| `/spotlight check` | Staff | Manual feed check now |
| `/spotlight test creator` | Staff | Force post latest video |
| `/spotlight add channel_id name #channel slogan` | Staff | Add a YouTube creator to The Spotlight |
| `/spotlight remove name` | Staff | Remove a creator from The Spotlight |
| `/spotlight setup #channel` | Staff | Post the formatted creator spotlight directory |

### 🎙️ Voice Channel Text-to-Speech (TTS)
| Command | Access | Description |
|---------|--------|-------------|
| `/tts [language]` | In-VC Members | Summon Franklin to join your Voice Channel and read text chat out loud (optional: select narrator voice in one step) |
| `/leave` | In-VC Members / Staff | Disconnects Franklin from the Voice Channel and terminates TTS session |

### 🎙️ Franklin Records — Anywhere Music Bot
*High-fidelity music bot capable of joining any voice channel (except the 3 reserved radio stations).*
*Commands strictly execute inside the dedicated **`#music-commands`** (`1545642874358472715`) channel.*

| Command | Access | Description |
|---------|--------|-------------|
| `/records` | In-VC Members | Summon Franklin Records to your current Voice Channel (run in `#music-commands`) |
| `/music join` | In-VC Members | Summon Franklin Records to your current Voice Channel (run in `#music-commands`) |
| `/music play query` | In-VC Members | Join Voice Channel and stream/queue audio via YouTube, SoundCloud, or URL |
| `/music pause` | In-VC Members | Pause Franklin Records playback |
| `/music resume` | In-VC Members | Resume Franklin Records playback |
| `/music skip` | In-VC Members | Skip the currently playing track |
| `/music stop` | In-VC Members | Stop playback and clear the Franklin Records queue |
| `/music queue` | In-VC Members | View upcoming tracks in the Franklin Records queue |
| `/music nowplaying` | In-VC Members | Display active track dial card with interactive playback controls |
| `/music loop` | In-VC Members | Toggle repeat loop for the current track |
| `/music leave` | In-VC Members | Disconnect Franklin Records from the Voice Channel |
| `/setup-music-info` | Staff | Post or refresh the official music directory guide in `#music-commands-info` |

### 📻 GTA V 24/7 Radio Station Music Network
*3 dedicated bots locked to their assigned Voice Channels (`Radio Los Santos`, `West Coast Classics`, `Non-Stop-Pop FM`).*
*Commands strictly execute inside each station's Voice Channel built-in text chat only.*

| Command | Access | Description |
|---------|--------|-------------|
| `/play query` | Connected VC Members | Search and queue/play audio via YouTube, SoundCloud, or URL on this radio station |
| `/pause` | Connected VC Members | Pause current station audio stream |
| `/resume` | Connected VC Members | Resume paused audio stream |
| `/skip` | Connected VC Members | Skip the currently playing track |
| `/stop` | Connected VC Members | Stop playback and purge the station's track queue |
| `/queue` | Connected VC Members | View up to 10 upcoming tracks in the station queue |
| `/nowplaying` | Connected VC Members | Display active track dial card with interactive button deck (`⏯️`, `⏭️`, `⏹️`, `🔁`, `📜`) |

### 📰 Game News Network
| Command | Access | Description |
|---------|--------|-------------|
| `/check-news` | Staff | Manually force news polling |
| `/publish-news-manual game title content [image]` | Staff | Post a manual, custom game news update |
| `/test-news game` | Staff | 🛠️ **[Test Command]** Fetch and print the latest actual live news for a game, styled as the character |

### 🎂 Welcome, Roles, Starboard, & Tickets
| Command | Access | Description |
|---------|--------|-------------|
| `/setup-verify` | Staff | Post verification panel to #verify |
| `/setup-info` | Staff | Post the server information directory card |
| `/verify-stats` | Staff | View verification statistics |
| `/setup-tickets` | Staff | Post ticket panel |
| `/setup-roles` | Staff | Post role selection panels |
| `/starboard-setup threshold` | Staff | Configure starboard reaction threshold |
| `/birthday set day month year` | Everyone | Set your birthday (requires year to calculate exact age announcements) |
| `/birthday remove` | Everyone | Remove birthday |
| `/birthday next` | Everyone | Upcoming birthdays |
| `/myroles` | Everyone | View your selected roles |
| `/setup-roles` | Staff | Post role selection panels |
| `/setup-tickets` | Staff | Post ticket panel |
| `/setup-verify` | Staff | Post verification panel |
| `/setup-info` | Staff | Post the server information directory card |
| `/verify-stats` | Staff | Verification statistics |
| `/setup-boost-perks` | Staff | Post the premium booster perks directory card |

---

## ◆ Project Structure

```
architect-bot/
├── main.py                  # Launcher: the host runs `python main.py`, which starts bot/main.py
├── run_local.bat / .py      # Local testing only, with sign-in off
├── requirements.txt         # Dependencies
├── .env                     # Secrets (never commit)
├── .env.example             # Template
├── readme.md                # User manual
├── aboutme.md               # System architectural blueprints
├── testing.md               # step-by-step feature testing guide
├── AUDIT.md                 # What was tested, found and fixed
├── ERROR_CODES.md           # Every error code, its cause and what to do. Made by `python bot/utils/error_codes.py`
├── tests/                   # Run one with: python -m tests.test_records
│
├── bot/
│   ├── main.py              # The bot (global check, error dispatcher, web server)
│   ├── config.py            # Central configuration (Single Source of Truth config tokens)
│   ├── cogs/                # Feature modules, listed in COGS in bot/main.py
│   ├── database/            # Connection pool, tables, failover, migrator
│   ├── radio/               # Music bots and audio
│   ├── utils/               # Embeds, permission checks, level cards, error codes
│   └── assets/              # Festival banners and fonts
│
└── web/
    ├── backend/             # Website routes, Discord sign-in and data, served by the bot
    │   └── pages/staff.html # Only sent after a sign-in check
    └── frontend/            # Public pages. Vercel's Root Directory; its settings are in vercel.json
```

---

## ◆ Auto Systems

| System | Trigger | Action |
|--------|---------|--------|
| XP Award | Every message (60s cooldown) | +15–25 XP per message |
| Daily Bonus | First message of the day | +50 XP bonus |
| Streak Tracking | Daily activity | Multiplier up to 2x at 30 days |
| Voice XP | Every 5 minutes in voice | +25 XP per interval |
| XP Decay | Daily at 3:00 UTC | −2% XP after 30 days inactive |
| Weekly Leaderboard | Every Sunday 12:00 UTC | Posts to rank-board |
| Anti-Spam | 5+ messages in 3 seconds | Auto-warn issued |
| Mass Mention | 5+ mentions in one message | Auto-mute 10 minutes |
| Raid Detection | 10+ joins in 60 seconds | Auto server lockdown |
| YouTube Polling | Every 5 minutes | Posts new uploads to Spotlight |
| Birthday Check | Daily at 8:00 UTC | Announces birthdays |
| Temp Ban Expiry | After set duration | Auto-unban |
| Word Filter | Every message + edits | Auto-delete violations |
| Starboard | ⭐ reaction threshold | Posts to highlights channel |
| Game News Polling & Mirroring | Every 30 minutes / On Message | Checks Rockstar RSS, Valorant page scripts, Mojang JSON API for updates. Real-time mirroring of GTA and Valorant news from external channels. |
| Live Stats updates | Every 30 minutes | Concurrently scrapes sub counts, video counts, and update directory cards |

---

<div align="center">

*Built for The Richmen's Estate · A luxury Discord community*

**The Architect Bot** — *Every empire needs an architect.*

</div>