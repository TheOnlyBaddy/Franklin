# The Architect Bot — System Architecture & Overview
### The Master Controller of The Richmen's Estate

Welcome to the official developer manual and architectural blueprint of **The Architect Bot**, the premier master controller designed from the ground up for **The Richmen's Estate** Discord community. 

This document provides a highly detailed system scan, highlighting the unified cogs, database schemas, custom styling engines, the secure, non-blocking asynchronous event loop, and the developer-exclusive simulation testing framework that powers the server's premium user experience (UX) and operations.

---

## ⚜️ Brand Curation & Design System

The Architect Bot is styled to look extremely premium, visual-heavy, and high-end, aligning with the luxury aesthetic of the server:
- **Typography:** Uses prestigious bold Roman-serif mathematical unicode fonts (e.g., `𝐆𝐄𝐍𝐄𝐑𝐀𝐋 𝐈𝐍𝐓𝐄𝐑𝐄𝐒𝐓𝐒`, `𝐆𝐀𝐌𝐄 𝐓𝐈𝐓𝐋𝐄𝐒`, `𝐏𝐋𝐀𝐓𝐅𝐎𝐑𝐌 𝐑𝐄𝐒𝐈𝐃𝐄𝐍𝐂𝐘`) for distinct panel headers and menus.
- **Curated Color Palettes:** Harmonious hex color tokens matching contextual themes:
  - **Estate Gold (`0xC9A84C`):** Standard brand colors, butler restrictions, and premium announcements.
  - **Fire Red (`0xE74C3C`):** Valorant news, warnings, incident logs, access denied, and critical errors.
  - **Emerald Green (`0x2ECC71`):** Minecraft news, streak milestones, and success logs.
- **Tenor Page Resolver:** Programmed a dynamic, built-in metadata parser that scans `.env` GIF configurations at startup. If a standard Tenor web page URL (e.g. `tenor.com/view/...`) is defined, the bot connects to the page, extracts the raw `.gif` direct source link, and registers it dynamically to ensure correct embed rendering without client-side failure.

---

## 🛠️ Complete System Scan

The Architect Bot is modularly structured into **26 Cogs (Feature Modules)**, a robust PostgreSQL async database connector, and central utility checks:

### 1. Central Cogs Directory (`/cogs`)
- **`welcome.py`:** Handles member entry and exit events, rendering a constant, One Piece themed entrance embed banner (`WELCOME_GIF`) in `#grand-entrance` and dispatching a premium separate onboarding DM (`WELCOME_DM_GIF`). Includes join simulation triggers.
- **`verification.py`:** A locked button gate inside `#🔐・verify`. Restricts new members under the custom `Stranger` role, logs secure verification statistics, and grants the `Gentlemen` role with a dynamic, clean, account-age log pushed to `#verify-logs`.
- **`leveling.py`:** A premium async chat engagement ledger. Calculates member XP thresholds, triggers beautiful rank level-ups in `#📊・rank-board` with custom progression titles, and handles 2x XP multipliers for Server Boosters automatically. Supports immediate weekly leaderboard manual posts.
- **`roles.py`:** Renders self-assignable interest, region, age, and gender roles inside `#claim-your-status`.
  - *Integrated Game Titling:* Selecting any game title automatically grants the `Gamer` role.
  - *Interactive Ephemeral Grid:* Triggers a private, ephemeral button-grid to select game ranks directly rather than clunky dropdown lists.
- **`moderation.py`:** Complete moderation arsenal including `/warn`, `/timeout`, `/kick`, `/ban`, and `/tempban` (with background automatic unban sweeps). Supports a 5-strike warning escalation system that auto-timeouts violators. Includes `/slowsuggest` to dynamically analyze and suggest optimal channel slowmodes.
- **`cases.py`:** Moderation history and case tracking. Allows staff to maintain persistent, private notes on a member's file via `/note` and `/case`.
- **`logging.py`:** Server-wide audit mirror logging changes: deleted messages, edit history, role adjustments, voice state intervals, invite link usage, and booster logs.
- **`tickets.py`:** Rebuilds customer care via Discord threads. Provides claim, close, and complete HTML transcript logging sent to `#🔔・concierge-logs`.
- **`announcements.py` & `xp_events.py`:** Admin scheduling systems supporting delayed embeds (`/schedule`) and global server multiplier adjustments. Includes manual test triggers for active voice XP and inactive XP decay pass sweeps.
- **`news.py` (The Multiverse News Network):** Sources and publishes automated, masqueraded game news updates:
  - **GTA 5 (Lester Crest):** Polls RockstarINTEL RSS.
  - **Valorant (Brimstone):** Parses pre-rendered Gatsby props scripts from playvalorant.com.
  - **Minecraft (Steve):** Hooks directly into Mojang's official Launcher Content API (`launchercontent.mojang.com/news.json`) to fetch perfect updates, high-res graphics, and clean dates.
  - **GTA Weekly Update Mirroring:** Mirroring announcements in real-time from TGG's official GTA Discord server via the weekly webhook.
  - **Valorant News Mirroring:** Real-time mirroring of Valorant Patch Notes, Esports News, and Skin Bundles from the official Valorant Discord server via Brimstone-styled webhooks straight into the Richmens server.
- **`setups.py` (The Setup Lounge System):** Turns the setup channels category (`#gaming-setups`, `#office-setups`, etc.) into an interactive experience. Features include automated image interception and formatted embed cards, aesthetics and cable rating systems (direct 1-5 button rows), direct potato setup ratings (1-5 buttons), advice thread auto-creation and resolution user-selection menus, and a PCPartPicker/Amazon product link scraper that feeds a community wishlist system.
- **`tts.py` (Voice Channel Text-to-Speech System):** High-fidelity AI narrator engine for Voice Channels. Features include 35+ native female neural voices across Indian regional (Hindi, Bengali, Tamil, Telugu, Marathi, Gujarati, etc.) and global foreign languages, strict VC built-in chat binding, active VC participant verification (only in-VC members are read), and instantaneous auto-leave and queue purging when the VC becomes empty.

---

### 2. Multi-Host Automated Failover Cluster (`database/failover.py`)
To guarantee 99.9% uptime without running into cloud free-tier runtime limits or Discord duplicate bot crashes:
- **Failover Hierarchy:**
  - `local` (Priority 1 — Local Machine / Dev)
  - `render-main` (Priority 2 — Singapore)
  - `render-secondary` (Priority 3 — Frankfurt)
  - `render-baddy` (Priority 4 — Ohio)
  - `render-micheal` (Priority 5 — Virginia)
- **Supabase DB Leader Lock:** Instances maintain a 15-second heartbeat in the `bot_leader_lock` database table. Only the highest-priority active node holds leadership and connects to Discord.
- **Priority Preemption & Hot Standby:** If higher-priority instances come online or reset for the new month, lower-priority nodes gracefully yield leadership and disconnect within seconds, eliminating duplicate events.
- **Cloudflare 429 Graceful Shield:** Catches datacenter IP blocks and automatically yields leadership to backup nodes in other continents.

---

### 3. GTA V 24/7 Radio Station Music Engine (`radio/manager.py` & `radio/audio.py`)
A dedicated multi-bot audio engine operating concurrently alongside Franklin:
- **3 Dedicated Radio Station Bots:**
  - 📻 **Radio Los Santos** (`106.1 FM` · Big Boy · Modern Hip-Hop & Rap) ➡️ Locked to VC `1503441915096469715`
  - 📻 **West Coast Classics** (`95.6 FM` · DJ Pooh · Golden Era 90s) ➡️ Locked to VC `1503441950014177552`
  - 📻 **Non-Stop-Pop FM** (`100.7 FM` · Cara Delevingne · Pop & Dance) ➡️ Locked to VC `1503441986441707631`
- **24/7 Voice Watchdog:** Each station bot auto-connects to its assigned Voice Channel on boot and continuously monitors connection health, auto-reconnecting if disconnected.
- **Strict Channel Enforcement:** Music commands (`/play`, `/pause`, `/resume`, `/skip`, `/stop`, `/queue`, `/nowplaying`) only execute inside that specific Voice Channel's built-in text chat by connected members.
- **Interactive Control Deck:** Real-time `/nowplaying` cards featuring custom GTA dial art and interactive buttons (`⏯️ Pause/Resume`, `⏭️ Skip`, `⏹️ Stop`, `🔁 Loop`, `📜 Queue`).
- **High-Performance Audio Extraction:** Powered by `yt-dlp` and `static-ffmpeg` Opus stream piping with auto-reconnection flags.

---

## 🛠️ Developer Simulation & Testability Engine

To fulfill strict verification constraints, we developed a powerful, developer-exclusive **simulation testing suite** built directly into the cogs. These slash commands allow staff to manually force-execute automated background routines that are otherwise unreachable:

1. **`/test-welcome [@member]`** (`welcome.py`): Simulates a real member join event, posting the entrance card inside general chat and delivering the gates orientation onboarding DM carrying the gold welcome banner.
2. **`/test-raid`** (`server_tools.py`): Fills the join-storm deque queue to the threshold immediately, triggering a mock raid lockdown. Locks all text channels' write permissions for `@everyone` and posts warning alerts to `#incident-logs`.
3. **`/test-voice-xp`** (`xp_events.py`): Forces the active voice channel scanner to execute immediately, awarding voice interval XP (+25 XP per period) to all unmuted voice participants.
4. **`/test-xp-decay`** (`xp_events.py`): Executes an immediate XP decay pass, applying a 2% deduction to members above Level 5 who have been inactive for over 30 days. Returns a complete ephemeral audit report detailing names and decay values.
5. **`/test-weekly-leaderboard`** (`leveling.py`): Bypasses the Sunday 12:00 UTC schedule restriction to immediately generate and broadcast the prestigious top-10 weekly ranking card to `#rank-board`.
6. **`/test-news [game]`** (`news.py`): Connects directly to the live news feeds (Rockstar RSS, playvalorant Gatsby pre-renders, Mojang content JSON API) to fetch the latest actual news article, wraps it in the custom character layout (Lester, Brimstone, or Steve), and shows it to verify the scraper's parsing rules and styling.

---

## 🗄️ Asynchronous Database Design
The bot uses **PostgreSQL** integrated with **SQLAlchemy 2.0 async ORM** and `asyncpg` connection pools.

### Database Tables Schema
- **`member_xp`:** Tracks standard member levels, absolute XP, and message counts.
- **`warnings`:** Stores warning logs, dates, issuers, and strike counts per member.
- **`moderation_actions`:** Persistent logs for kicks, bans, tempbans, and timed-out actions.
- **`staff_notes`:** Tracks persistent, private staff text files attached to members.
- **`filtered_words` & `filter_exempt_channels`:** Manages server-wide auto-moderation word lists.
- **`published_news`:** Tracks unique URL hashes and article IDs to prevent duplicate posts or restart flood postings.
- **`user_setup_profiles`:** Stores setup hardware specifications for monitors, PC specs, peripherals, and desk/furniture.
- **`setup_posts`:** Tracks setup showcase cards and average rating aggregates.
- **`setup_votes`:** Tracks aesthetics, cable, and potato ratings votes to prevent double-voting.
- **`setup_help_records`:** Logs resolved advice threads and helpful community mentors.
- **`setup_wishlist_items` & `setup_wishlist_votes`:** Manages recommended product wishlist items and community votes.

---

## 🔐 Advanced Permissions, Bypasses, & Hygiene

We implemented a robust, **non-blocking exception-based permission architecture**:
1. **Custom Exceptions:** Inherit from `commands.CheckFailure` (`StaffRestrictionError`, `ModeratorRestrictionError`, `GodfatherRestrictionError`).
2. **Exclusion Check Predicates:**
   - Instead of clunky name checks, checking uses exact server **Role IDs** loaded from `.env` dynamically.
   - Automatically grants bypasses to anyone possessing the server's **Administrator** permission, allowing the server owner and lead developers unrestricted access to testing and deployment.
3. **Safe Ephemeral Response Dispatcher:**
   - The global error handler `on_application_command_error` in `main.py` intercepts these custom exceptions.
   - It routes responses using Pycord's `is_done()` check state. If a command is deferred or already responded to, it uses `followup.send()`, otherwise `respond()`, ensuring **zero double-response conflicts** and completely resolving "Interaction expired or not found / The application did not respond" crashes!
4. **Fail-Safe Global Channel Checks:**
   - Checks (`global_channel_check`) are fully guarded against `AttributeError` for partially loaded member caches or thread/DM channel objects, ensuring flawless command execution.
5. **Code Hygiene & Redundancy Prevention:**
   - Removed duplicate registrations for `/channelxp` and `/channelxplist` inside the global `setup()` block of `cogs/xp_events.py` to prevent Pycord slash command conflict warnings.
