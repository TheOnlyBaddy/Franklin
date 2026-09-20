# Master Privacy Policy

**Effective Date:** September 20, 2026  
**Last Updated:** September 20, 2026

---

## 1. Preamble & Privacy Commitment
This Master Privacy Policy ("Privacy Policy") governs how the **Franklin Discord Application Suite**—including **Franklin**, **Franklin Records**, **Architect Bot**, and all associated music, administration, ticket, and utility bots (collectively referred to as "the Application Suite", "We", "Us", or "Our")—collects, uses, processes, stores, and safeguards data obtained from Discord users and Discord servers (Guilds).

We are committed to maintaining strict data privacy standards, transparency, and compliance with the [Discord Developer Terms of Service & Developer Policy](https://discord.com/developers/docs/policies-and-agreements/terms-of-service), as well as global privacy frameworks such as the General Data Protection Regulation (GDPR) and the California Consumer Privacy Act (CCPA).

---

## 2. Definitions & Roles
- **Data Subject / User:** Any individual Discord account holder interacting with or present in a server where the Bot is deployed.
- **Guild / Server Owner:** The administrator or entity managing the Discord Guild.
- **Data Processor:** The Application Suite, operating automated software tasks to fulfill user commands and server administration workflows.
- **Persistent Data:** Information stored long-term in secure database storage to preserve server settings, tickets, and user progress.
- **Transient Data:** Temporary data held strictly in volatile memory (RAM) during active sessions and deleted upon task completion or bot restart.

---

## 3. Comprehensive Breakdown of Data Collected

### Category A: Core Discord Identifiers
- **User IDs & Usernames:** Unique 64-bit numerical Discord Identifiers (e.g., `123456789012345678`) and account handles. Collected to map user profiles, level progress, streaks, warning histories, ticket assignments, and giveaway entries.
- **Guild (Server) IDs:** Unique numerical identifiers for Discord servers. Collected to link server settings, custom prefixes, moderation rules, news channels, and ticket configurations.
- **Channel & Role IDs:** Channel identifiers (text, voice, category) and role IDs used to restrict command access, deliver announcements, assign support tickets, and direct moderation logs.

### Category B: Feature-Specific Persistent Data
- **Support Ticket Records:** Ticket channel IDs, creator User IDs, claimed staff IDs, ticket category types, resolution status, and rendered text transcripts.
- **Moderation & Warning Logs:** Infraction records, warning reasons, moderator IDs, timestamped timeouts, kicks, and ban logs.
- **Community & Gamification Progress:** User XP levels, total message counts, active daily streak counters, AFK status messages/timestamps, giveaway entry lists, starboard entry IDs, and server poll/suggestion records.
- **Server Configurations:** Custom prefixes, welcome/goodbye embed templates, auto-role assignments, word filter blacklists, and channel guard settings.

### Category C: Voice & Audio Streaming Data (Franklin Records)
- **Voice State & Channel Information:** Active Voice Channel IDs and member counts evaluated dynamically to manage connection lifecycle, voice channel join/leave operations, and automatic idle disconnects.
- **Music Playback Queue Data:** Song titles, audio stream URLs, search queries, track duration metadata, and requesting User IDs stored strictly in volatile memory during an active music playback session.
- **STRICT ZERO-VOICE-RECORDING GUARANTEE:**  
  The Application Suite operates **exclusively in outbound audio transmission mode**. The Bot:
  - **NEVER** records, captures, transcribes, or stores microphone audio or voice conversations.
  - **NEVER** monitors or eavesdrops on users in Voice Channels.
  - **NEVER** transmits voice conversation data to external servers or third parties.

### Category D: Absolute Exclusions (What We NEVER Collect)
We explicitly do **NOT** collect, request, store, or process:
- Real names, physical home addresses, or phone numbers.
- Financial data, credit card information, or payment credentials.
- Government-issued identification numbers or social security numbers.
- Biometric data or raw human voice audio recordings.
- Passwords or credentials for Discord or off-platform services.

---

## 4. Legal Basis & Operational Purpose of Processing
We process data strictly based on the performance of a contract (delivering requested Bot features to users) and legitimate operational interests:
1. **Executing Commands & Service Delivery:** Delivering moderation tools, ticket workflows, news announcements, squad matchmaking, and music streaming.
2. **Maintaining Guild Preferences:** Remembering server custom setups, role permissions, and channel configurations across restarts.
3. **Security & Abuse Prevention:** Enforcing rate limits, detecting command exploits, preventing spam, and enforcing blacklists against malicious accounts.

---

## 5. Data Storage, Security & Retention Schedule

### A. Security Standards
- Persistent data is stored in isolated, secure database environments (`architect_bot.db` / SQL storage) protected by network firewalls and access controls.
- All API keys, tokens, and credentials are strictly isolated within environment configuration files (`.env`) and are never exposed in public repositories or logs.

### B. Retention Schedule
- **Transient Memory:** Active music queues, search caches, and temporary button states are held in volatile RAM and automatically cleared when playback ends or when the Bot process restarts.
- **Persistent Guild Data:** Server configurations, ticket records, and moderation logs are retained for as long as the Bot remains in the Discord Guild to maintain service continuity.
- **Purge on Removal:** When the Bot is kicked or removed from a Discord Guild, server configurations are flagged for automatic database cleanup or manual purge upon request.

---

## 6. Third-Party Data Sharing & APIs
We **do not sell, rent, trade, lease, or monetize** user or server data to any third-party advertisers, data brokers, or commercial entities under any circumstances.

Data is communicated only with essential platform infrastructure:
- **Discord API:** All bot interactions pass securely through official Discord gateway endpoints in accordance with [Discord's Privacy Policy](https://discord.com/privacy).
- **Audio Provider APIs (YouTube, Spotify, Internet Radio):** Search queries or track URLs are processed dynamically to retrieve public audio streams. No personal user identification data (User ID, username) is transmitted to these external media providers.

---

## 7. User Data Rights & Control (GDPR / CCPA Compliance)
Users and Server Owners possess full control over their stored data:

1. **Right to Access:** You may request a copy of all persistent data associated with your Discord User ID or Discord Guild.
2. **Right to Erasure (Right to be Forgotten):** You may request the permanent deletion of your stored user records, ticket history, AFK statuses, or server configuration data.
3. **How to Submit a Request:**
   - Open an issue or discussion on our official repository: [https://github.com/TheOnlyBaddy/architect-discord-bot](https://github.com/TheOnlyBaddy/architect-discord-bot)
   - Or submit a data request directly to the Bot Owner via Discord DM.
   - Erasure requests are processed within 7 business days.

---

## 8. Children's Privacy
The Application Suite is not directed toward children under the age of 13 (or under 16 in certain European jurisdictions). We do not knowingly collect personal data from children under the legal age of digital consent. If we become aware that a child under the applicable legal age has provided us with personal data, we will take immediate steps to purge such data from our systems.

---

## 9. Amendments to Privacy Policy
We reserve the right to revise or update this Master Privacy Policy at any time to reflect software updates, legal requirements, or Discord platform policy changes. All revisions will be published to our official repository with an updated "Last Updated" timestamp.

---

## 10. Contact Information & Data Protection Enquiries
If you have any questions, concerns, or requests regarding this Privacy Policy or Our data handling practices, please contact us at:
- **GitHub Repository:** [https://github.com/TheOnlyBaddy/architect-discord-bot](https://github.com/TheOnlyBaddy/architect-discord-bot)
