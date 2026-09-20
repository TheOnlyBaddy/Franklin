# Privacy Policy for Franklin & Associated Discord Application Suite

**Effective Date:** September 20, 2026

This Privacy Policy explains how the **Franklin Discord Application Suite** ("the Services", including **Franklin**, **Franklin Records**, **Architect Bot**, and associated music, administration, ticket, and utility bots, collectively referred to as "the Bots") collects, uses, stores, and protects user, server, and technical data.

---

## 1. Information We Collect

### A. Core Server & User Identifiers
- **Discord User IDs & Usernames:** Collected to manage user profiles, leveling XP, streaks, AFK statuses, warning cases, ticket assignments, giveaway entries, and squad matchmaking rosters.
- **Discord Guild (Server) IDs & Channel IDs:** Collected to store server configurations, custom prefixes, moderation logs, ticket categories, starboard settings, and news feeds.
- **Role IDs:** Collected to manage permission checks, staff overrides, news ping selections, and auto-role assignments.

### B. Message Content & Command Interactions
- **Command Logs & Interactions:** Processed temporarily to execute slash commands, render interactive buttons/dropdowns, and log moderation actions.
- **Ticket & Announcement Content:** Processed during active ticket sessions, custom announcement building, or poll creations to generate embeds and transcripts.

### C. Voice & Audio Player Data
- **Voice Channel & Voice State Data:** Temporary processing of Voice Channel IDs and member lists to manage voice connections, radio stations, and automatic disconnection when channels are empty.
- **Music Queue Data:** Track titles, audio URLs, search terms, and requesting User IDs stored in temporary memory while a music/audio session is active.
- **ZERO VOICE RECORDING GUARANTEE:** The Bots operate exclusively in outbound audio transmission mode. The Bots **NEVER record, listen to, transcribe, monitor, process, store, or transmit human voice conversations or microphone inputs**.

## 2. How We Use Collected Data
We use the collected information solely for the following purposes:
- Delivering core bot features: server moderation, ticket management, giveaways, squad matching, announcements, starboard tracking, and leveling.
- Connecting to Voice Channels to play requested music streams, 24/7 radio stations, or Text-to-Speech (TTS) audio.
- Maintaining server-specific configurations and preferences in our secure database.
- Ensuring compliance with Discord's Developer Policies and preventing abusive command exploitation.

## 3. Data Storage, Retention & Security

### A. Database Storage
- All persistent data (server settings, tickets, user streaks, AFK statuses, moderation cases) is stored securely in isolated database systems with restricted access.

### B. Transient / Volatile Data
- Active music queues, voice states, and temporary interaction payloads are stored strictly in volatile memory and are permanently cleared when audio playback ends or when the bot restarts.

### C. Protection & Third-Party Selling
- Sensitive credentials (tokens, API keys) are managed using encrypted environment variables and are never exposed publicly.
- **No Data Selling:** We do not sell, rent, trade, lease, or monetize user or server data to any third parties or advertisers.

## 4. Third-Party Services & APIs
The Bots interact with external platforms to provide extended functionality:
- **Discord API:** Governed by [Discord's Privacy Policy](https://discord.com/privacy).
- **Third-Party Audio & Data Providers (e.g., YouTube, Spotify, Radio Streams):** Search terms or public URLs are processed dynamically to retrieve audio streams. No private Discord user data is transferred to these external platforms.

## 5. Data Control, Deletion & User Rights
- **Data Deletion Requests:** Server owners or individual users may request the full deletion of all their stored data (e.g., ticket records, server profiles, user preferences) by opening an issue on our [GitHub Repository](https://github.com/TheOnlyBaddy/architect-discord-bot) or contacting the bot developer.
- **Bot Removal:** Kicking or banning any Bot from a server immediately ceases all data collection for that server.

## 6. Changes to This Privacy Policy
We may revise this Privacy Policy periodically to reflect new bot capabilities or regulatory requirements. Any updates will be posted to our repository with an updated effective date.

## 7. Contact Us
For any privacy inquiries, data deletion requests, or questions regarding our Application Suite, please contact:
- GitHub Repository: [https://github.com/TheOnlyBaddy/architect-discord-bot](https://github.com/TheOnlyBaddy/architect-discord-bot)
