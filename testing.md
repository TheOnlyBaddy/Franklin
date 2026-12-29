# The Architect Bot — Complete Testing Guide
### Complete Systems Verification Manual

This step-by-step guide is designed to verify that every single system, automated background routine, and slash command of **The Architect Bot** is operating flawlessly.

---

## ◆ Pre-Test Checklist

Before beginning, ensure the bot compiles with zero errors and shows this startup sequence in your terminal:
```text
[INFO] architect.db: Database connected and tables verified.
[INFO] architect:   Cogs loaded: 26
[INFO] architect.roles: Persistent role menu views registered.
[INFO] architect.logging: Invite cache populated.
[INFO] architect.youtube: Seeding YouTube feeds...
[INFO] architect.news: Seeding Game News feeds database table...
```

---

## MODULE 1 — Verification System

**Commands Tested:** `/setup-verify`, `/verify-stats`

1. **Setup Verification Panel:**
   ```text
   /setup-verify
   ```
   * *Expected:* A prestigious gold-embellished verification panel is printed in `#verify` featuring a green "I have read the rules — Verify Me" button.
2. **Onboarding Role Assignment:**
   * Have an alt account join the server.
   * *Expected:* The alt automatically receives **The Stranger** role. All channels except `#verify` are locked.
3. **Verification Flow:**
   * Have the alt click the verification button.
   * *Expected:* **The Stranger** role is removed. **The Gentlemen** role is assigned. Full server access is unlocked immediately.
   * *Expected:* A detailed verification audit log posts instantly to `#verify-logs` with username, ID, and datetime.
4. **Verification Stats Check:**
   ```text
   /verify-stats
   ```
   * *Expected:* Displays a clean embed showing total verified vs pending member statistics. Staff only.

---

## MODULE 2 — Welcome & Onboarding

1. **New Join Announcement:**
   * Have a new member join the server:
   * *Expected:* Post a gorgeous welcome card in `#grand-entrance` displaying the member's avatar, join count, and the whitelisted One Piece Gear 5 `WELCOME_GIF`.
2. **Onboarding Direct Message:**
   * *Expected:* The target member receives a structured onboarding direct message detailing:
     * **Step 1:** Verifying in `#verify`.
     * **Step 2:** Selecting roles in `#claim-your-status`.
     * **Step 3:** Accessing `#the-lounge` to earn XP.
     * Displays the whitelisted gold gates `WELCOME_DM_GIF`.

---

## MODULE 3 — Button Role Menus

**Commands Tested:** `/setup-roles`, `/myroles`

1. **Role Selectors Setup:**
   ```text
   /setup-roles
   ```
   * *Expected:* Posts the elegant categorized role selection panels to `#claim-your-status` with persistent button grids.
2. **Category Selection Rules:**
   * **Interest Roles (Toggleable):** Click a game role button (e.g. *Valorant*). Role is assigned, ephemeral success prints. Click again, role is removed.
   * **Game Master Role Rule:** Toggle *Minecraft*. Confirm **Gamer** master role is automatically assigned.
   * **Exclusive Roles (Strict Single Selection):**
     * Click *North America* ocean region, then click *Europe*. Confirm *North America* is removed and *Europe* stays.
     * Click *Age Under 18*, then click *Age 18-25*. Confirm only the second remains.
     * Click *Male*, then *Female*. Confirm only the second remains.
   * **Ranks Selector Grid:** Click a rank selection role. Verify a clean ephemeral grid pops up allowing selection, and clicking the striking red `❌ Clear Rank Role` clears it.
3. **My Roles Audit:**
   ```text
   /myroles
   ```
   * *Expected:* Prints a beautiful embed listing all currently selected interest, region, age, gender, and level roles.

---

## MODULE 4 — XP & Leveling

**Commands Tested:** `/rank`, `/leaderboard`, `/stats`, `/xp give`, `/xp setlevel`, `/xp reset`, `/test-weekly-leaderboard`

> [!TIP]
> Set `XP_COOLDOWN = 0` in `bot/cogs/leveling.py` temporarily for fast manual testing of message XP generation.

1. **XP Generation:**
   * Send several messages in chat.
   * *Expected:* XP increases by 15–25 XP per message (with a standard 60-second cooldown).
2. **Rank Status:**
   ```text
   /rank
   ```
   * *Expected:* Renders an embed card showing your level, exact XP progress bar, rank title, and server leaderboard position.
3. **Weekly Leaderboard Audit:**
   ```text
   /test-weekly-leaderboard
   ```
   * *Expected:* Immediately queries the database, generates, and posts the prestigious top-10 leaderboard embed showing levels, XP, and rank cogs to `#rank-board`.
4. **Leaderboard Command:**
   ```text
   /leaderboard
   ```
   * *Expected:* Prints the top 10 rankings card directly to chat.
5. **Personal Statistics Card:**
   ```text
   /stats
   ```
   * *Expected:* Generates a luxury personal profile card compiling level, XP, message count, server rank, and moderation warnings.
6. **Staff Management Triggers:**
   * Award XP manually:
     ```text
     /xp give member:@member amount:500
     ```
     * *Expected:* Target member's XP increases by 500.
   * Override member level directly:
     ```text
     /xp setlevel member:@member level:5
     ```
     * *Expected:* Sets member level directly to 5. Automatically grants **The Cabin Boy** role, removing Level 0 roles. Logs level up to `#rank-board`.
   * Reset member progress:
     ```text
     /xp reset member:@member
     ```
     * *Expected:* Wipes all XP records, reverting them back to Level 0 (The Castaway).

---

## MODULE 5 — Streaks & Daily Activity

**Commands Tested:** `/streak check`, `/streak leaderboard`

1. **Daily Bonus Check:**
   * Send the first message of the day.
   * *Expected:* Awarded a +50 XP activity bonus.
2. **Streak Card:**
   * ```text
     /streak check
     ```
   * *Expected:* Displays your consecutive activity streak, next milestone progress, and active streak XP multipliers.
3. **Streak Leaderboard:**
   * ```text
     /streak leaderboard
     ```
   * *Expected:* Lists top active streaks in the guild.

---

## MODULE 6 — XP Events & System Checks

**Commands Tested:** `/xpmultiplier`, `/xpstatus`, `/channelxp set`, `/channelxp list`, `/test-xp voice`, `/test-xp decay`

1. **Server-wide Multiplier Event:**
   ```text
   /xpmultiplier multiplier:2.0 duration:1h
   ```
   * *Expected:* Golden notification posts to `#rank-board` declaring a 2.0x XP boost.
2. **XP Status Audit:**
   ```text
   /xpstatus
   ```
   * *Expected:* Ephemerally reports active multiplier status and time remaining.
3. **Channel-Specific Multipliers:**
   ```text
   /channelxp set channel:#the-lounge multiplier:3.0
   ```
   * *Expected:* Sets a 3x multiplier specifically for `#the-lounge`.
   * View multipliers list:
     ```text
     /channelxp list
     ```
     * *Expected:* Displays `#the-lounge` mapped to 3.0x.
   * Remove multiplier:
     ```text
     /channelxp set channel:#the-lounge multiplier:0
     ```
     * *Expected:* Multiplier removed.
4. **Voice XP Simulation:**
   * Join any voice channel (unmuted).
   * Run the voice XP award trigger:
     ```text
     /test-xp voice
     ```
   * *Expected:* Immediately executes the voice check logic and awards voice interval XP (+25 XP multiplied by active events) to all eligible users.
5. **XP Inactive Decay Simulation:**
   * Run the database decay check manually:
     ```text
     /test-xp decay
     ```
   * *Expected:* Applies a 2% XP decay to any member above Level 5 who has been inactive (no XP gains) for over 30 days. Outputs a complete audit report embed of affected members ephemerally.

---

## MODULE 7 — Moderation Commands

**Commands Tested:** `/warn`, `/warnings`, `/clearwarnings`, `/timeout`, `/untimeout`, `/kick`, `/ban`, `/tempban`, `/unban`, `/purge`, `/report`, `/slowsuggest`

1. **Warning Striking Escalation Flow:**
   * Apply Warning 1:
     ```text
     /warn member:@alt reason:First strike test
     ```
     * *Expected:* Logged in database, alt receives detailed warning DM.
   * Apply Warning 2:
     ```text
     /warn member:@alt reason:Second strike test
     ```
     * *Expected:* Automatically triggers a **1-hour timeout** on the alt account as strike escalation.
   * View warnings list:
     ```text
     /warnings member:@alt
     ```
     * *Expected:* Lists both warning records with staff names and reasons.
   * Clear warnings history:
     ```text
     /clearwarnings member:@alt
     ```
     * *Expected:* Warnings cleared from database. Consigliere+ only.
2. **General Moderation Triggers:**
   * Timeout manually:
     ```text
     /timeout member:@alt duration:10m reason:Manual test
     ```
   * Lift timeout:
     ```text
     /untimeout member:@alt reason:Lifting test
     ```
   * Kick member:
     ```text
     /kick member:@alt reason:Kick test
     ```
     * *Expected:* Alt kicked from server.
   * Temporary Ban:
     ```text
     /tempban member:@alt duration:10m reason:Tempban test
     ```
     * *Expected:* Alt banned. Background loop automatically unbans them after 10 minutes.
   * Unban manually:
     ```text
     /unban user_id:ALT_ID reason:Unban test
     ```
3. **Chat Cleanups:**
   ```text
   /purge amount:5
   ```
   * *Expected:* Bulk deletes 5 messages in current channel.
4. **Slowmode Suggestion Engine:**
   ```text
   /slowsuggest channel:#the-lounge
   ```
   * *Expected:* Engine scans channel chat activity density and suggests an optimized slowmode configuration.
5. **User Report Submission:**
   ```text
   /report member:@alt reason:Suspicious links
   ```
   * *Expected:* Submits user report embed into `#reports-inbox`.

---

## MODULE 8 — Staff Notes & Moderation Files

**Commands Tested:** `/note add`, `/note clear`, `/case`

1. **Adding Staff Notes:**
   ```text
   /note add member:@member note_text:Very active community contributor
   /note add member:@member note_text:Warned once for light spamming
   ```
   * *Expected:* Persistent staff notes added to database.
2. **Accessing Moderation File:**
   ```text
   /case member:@member
   ```
   * *Expected:* Displays full member dossier including warning records, active timeouts, ban histories, and notes.
3. **Clearing Notes:**
   ```text
   /note clear member:@member
   ```
   * *Expected:* Wipes all persistent notes for the member.

---

## MODULE 9 — Anti-Spam, Mass Mention, & Raid Lockdown

**Commands Tested:** `/lockdown`, `/unlockdown`, `/test-raid`

1. **Auto Anti-Spam Trigger:**
   * Send 6 messages within 3 seconds as a regular member (non-staff).
   * *Expected:* Messages remain, but an automatic warning strike is issued for spam, logged, and staff alerted in `#incident-logs`.
2. **Auto Mass Mention Muting:**
   * Send a message mentioning 5+ members at once.
   * *Expected:* Message is immediately deleted. The sender is timed out for 10 minutes automatically. Logs are pushed to `#incident-logs`.
3. **Auto Everyone/Here Mention Muting:**
   * Send a message containing `@everyone` or `@here` as a regular member (non-staff).
   * *Expected:* Message is immediately deleted. The sender is timed out for 10 minutes automatically. Detailed alert posts to `#incident-logs` showing "Auto-mute: Unauthorized @everyone/@here mention attempt".
4. **Simulated Raid Lockdown:**
   ```text
   /test-raid
   ```
   * *Expected:* Fills the sliding join queue window to trigger a mock raid state.
   * *Expected:* Server automatically enters emergency lockdown. Every channel's `@everyone` send_permissions are disabled.
   * *Expected:* High-priority flashing red incident embed prints to `#incident-logs` advising `/unlockdown` is required.
5. **Lockdown Lift:**
   ```text
   /unlockdown
   ```
   * *Expected:* Server Default permissions are restored to all text channels.

---

## MODULE 10 — Administrative Control

**Commands Tested:** `/announce`, `/schedule create`, `/schedule list`, `/lock`, `/unlock`, `/slowmode`, `/slowmodeall`, `/pin`, `/move`, `/setnick`, `/memberinfo`, `/roleinfo`, `/sync`, `/shutdown`, `/reboot`, `/serverrules`, `/setup-boost-perks`, `/setup-info`

1. **Embed Announcements:**
   * Post immediate announcement:
     ```text
     /announce title:Estate Announcement message:Welcome to our summer season! channel:#announcements ping_everyone:False
     ```
   * Schedule future announcement:
     ```text
     /schedule create title:Delayed Post message:This is scheduled delay:1m channel:#announcements ping_everyone:False
     ```
     * Check pending scheduled posts:
       ```text
       /schedule list
       ```
       * *Expected:* Displays the pending post in the schedules registry queue. Fits inside 1 minute.
2. **Channel Control Toggles:**
   * Lock channel: `/lock reason:Maintenance`
   * Unlock channel: `/unlock`
   * Set slowmode: `/slowmode seconds:10`
   * Remove slowmode: `/slowmode seconds:0`
   * Set slowmode on all channels: `/slowmodeall seconds:5`
3. **Administrative Utilities:**
   * Change nickname: `/setnick member:@member nickname:Lord Estate`
   * Audit member: `/memberinfo member:@member` (Prints comprehensive profile statistics, roles list, dates)
   * Audit role: `/roleinfo role:@role` (Prints role count, color, permissions, hierarchy level)
   * Sync bot commands: `/sync` (Force syncs Discord application slash commands list)
   * Reboot system: `/reboot` (Godfather only. Clears console logs and resets cogs)
   * Shutdown bot safely: `/shutdown` (Godfather only. Disconnects DB pools and shuts down task cycles)
   * Server Guidelines Setup: `/serverrules` (Staff only. Posts formal server rules embeds)
   * Server Booster Perks: `/setup-boost-perks` (Staff only. Posts luxury nitro server booster benefits panel)
   * Server Directory Setup: `/setup-info` (Staff only. Posts server overview, directory, rank system details, and channel link directory)

---

## MODULE 11 — Ticket Systems

**Commands Tested:** `/setup-tickets`

1. **Ticket Panel Placement:**
   ```text
   /setup-tickets
   ```
   * *Expected:* Prints the prestigious concierge ticket embed panel inside `#support` with a blue "Open a Ticket" button.
2. **Opening a Ticket:**
   * Member clicks "Open a Ticket".
   * *Expected:* A private thread named `ticket-username` is opened.
   * *Expected:* Prints a ticket control card with "Claim" and "Close" buttons.
3. **Staff Claims Thread:**
   * Staff clicks "Claim Ticket".
   * *Expected:* Thread is locked to other staff. Prints ticket assignment updates.
4. **Closing Thread & Transcripts:**
   * Click "Close Ticket".
   * *Expected:* Thread is closed and archived.
   * *Expected:* A complete chat log transcript file (.txt) is generated and posted to `#concierge-logs` showing all messages.

---

## MODULE 12 — Giveaway Engine

**Commands Tested:** `/giveaway`, `/reroll`

1. **Start Timed Giveaway:**
   ```text
   /giveaway start prize:Luxury Throne duration:1m winners:1
   ```
   * *Expected:* Posts giveaway embed inside `#active-giveaways` with a 🎉 reaction.
2. **Join & Complete Flow:**
   * React with 🎉 on the giveaway post.
   * *Expected:* Once the 1-minute timer expires, the bot picks a winner, updates the embed, pings the winner in `#active-giveaways`, and posts a permanent victory ledger into `#past-winners`.
3. **Rerolling Winner:**
   ```text
   /giveaway reroll message_id:GIVEAWAY_MESSAGE_ID
   ```
   * *Expected:* Bot selects a new random winner from existing reactions and updates `#past-winners`.

---

## MODULE 13 — Engagement Utilities

**Commands Tested:** `/suggest`, `/poll`, `/reminder`, `/embed`, `/dm`

1. **Poll Generation:**
   ```text
   /poll question:Favorite Game Title? option1:GTA option2:Valorant option3:Minecraft
   ```
   * *Expected:* Posts reaction poll containing numbered emoji choices.
2. **Suggestions Box:**
   ```text
   /suggest This server needs a custom emoji vault!
   ```
   * *Expected:* Posts suggestion embed in `#suggestions` with vote reactions (`✅`, `❌`, `🤷`).
3. **Personal Reminders:**
   ```text
   /reminder duration:1m message:Join server trivia event!
   ```
   * *Expected:* The bot direct messages you after 1 minute has elapsed.
4. **Custom Embed Builder:**
   ```text
   /embed title:Rules description:Be polite colour:0xC9A84C channel:#general
   ```
5. **Direct DMs via Bot:**
   ```text
   /dm member:@member message:Please coordinate your roles in #claim-your-status.
   ```

---

## MODULE 14 — Starboard System

**Commands Tested:** `/starboard-setup`

1. **Starboard Configuration:**
   ```text
   /starboard-setup threshold:3
   ```
   * *Expected:* Sets the starboard trigger threshold to 3 stars.
2. **Star Posting Verification:**
   * React with ⭐ on any user message.
   * Add 3 stars total to that message.
   * *Expected:* Message is immediately highlighted and reposted into `#starboard` inside a beautiful gold border.
   * *Expected:* Reacting further updates the star counter in real-time. Removing reactions below 3 removes the highlight post.

---

## MODULE 15 — YouTube Spotlight

**Commands Tested:** `/spotlight list`, `/spotlight check`, `/spotlight add`, `/spotlight remove`, `/spotlight broadcast`

1. **Spotlight Showcase Menu:**
   ```text
   /spotlight list
   ```
   * *Expected:* Renders the beautiful Spotlight directories detailing featured estate creators Manket, KnownasDK, and TheOnlyBaddy.
2. **Managing Creators List:**
   * Add new creator:
     ```text
     /spotlight add youtube_channel_id:UC... creator_name:TestCreator discord_channel:#spotlight slogan:The Gaming Legend
     ```
   * Remove creator:
     ```text
     /spotlight remove creator_name:TestCreator
     ```
3. **Manual Feed Scans:**
   ```text
   /spotlight check
   ```
   * *Expected:* Triggers an immediate scrape check of all Spotlight creator feeds.
4. **Broadcast Alert Diagnostics:**
   ```text
   /spotlight broadcast
   ```
   * *Expected:* A per-gate report. Every line should be a green tick: alerts
     channel resolved to `#broadcast-alerts`, channel visible, bot able to post
     embeds, Estate guild cached, YouTube Data API key present, seeding
     complete, and both loops running. Underneath, each creator shows their
     current YouTube state (`LIVE` / `not live` / `unknown`), whether they are
     in a voice channel, and whether a stream is being tracked.
   * A red cross on **Alerts channel** means `#broadcast-alerts` is missing or
     renamed — the bot resolves it by name, or from `CHANNEL_BROADCAST_ALERTS`.
   * A `❔ unknown` YouTube state means the live check could not be completed.
     This is deliberately *not* treated as "stream ended", so an existing alert
     is held rather than deleted.
5. **Live Broadcast Alert (end to end):**
   * A real alert needs both halves at once: a tracked creator **live on
     YouTube** *and* **inside an Estate voice channel**. There is no way to
     fake the first half, so test it during an actual stream.
   * While a creator is live, join a voice channel as that creator and run
     `/spotlight broadcast` — their row should read `🔴 LIVE · in voice: …`,
     and within 15s an **ON AIR** embed should post to `#broadcast-alerts`.
   * Leave the voice channel: the embed should transition to **STREAM OFFLINE**.
   * If no alert appears, the log now says why — look for
     `📡 Broadcast alert for <name> not sent — <reason>`.

---

## MODULE 16 — Multiverse Game News Network

**Commands Tested:** `/news check`, `/news publish`

1. **Manual Feed Scans:**
   ```text
   /news check
   ```
   * *Expected:* Immediately scans Rockstar RSS, playvalorant API scripts, and Minecraft Mojang JSON feeds for updates. Prints results of scanned tables.
2. **Character Webhook Broadcast:**
   ```text
   /news publish game:Valorant title:New Patch 9.0 content:Valorant patches look absolutely fantastic!
   ```
   * *Expected:* Instantly posts a gorgeous Crimson Steve/Brimstone character themed news embed to `#valorant-news` using the designated Brimstone webhook.
3. **Real External Channel Mirroring:**
   * **GTA Weekly Update Mirroring:** Post a message in the configured `GTA_WEEKLY_CHANNEL_ID` (sourced from TGG's official GTA server) on the external server.
     * *Expected:* The bot intercepts, clones attachments and embeds, wraps it in Lester Crest's golden styling, and dispatches it to the GTA weekly news channel via webhook.
   * **Valorant News Mirroring:** Post a message in any of the configured external Valorant channels on the official Valorant Discord server (`VALO_PATCH_CHANNEL_ID`, `VALO_ESPORTS_CHANNEL_ID`, or `VALO_BUNDLE_CHANNEL_ID`).
     * *Expected:* The bot intercepts the message in real-time, copies attachments and embeds, applies Brimstone's Fire Red (`0xE74C3C`) signature card, sets the appropriate category header (e.g. `🎯  Valorant Patch Notes`), and sends it to the Richmens server's Valorant news channel via `WEBHOOK_VALORANT_NEWS`.

---

## MODULE 17 — Server Booster Vault Perks Directory

**Commands Tested:** `/setup-boost-perks`

1. **Perks Directory Panel:**
   ```text
   /setup-boost-perks channel:#vault-perks
   ```
   * *Expected:* Prints the Vault Perks embed directory outlining all 8 exclusive premium benefits, golden boosters coin banner, and Patron ranks.
2. **Booster Multipliers Test:**
   * Send a chat message while possessing the server booster role.
   * *Expected:* Verify that earned message XP is automatically doubled.

---

## MODULE 18 — Slash Command Bypass & Role Restriction Checks

1. **Staff Channel Constraint:**
   * Try running `/stats` or `/rank` in `#general`.
   * *Expected:* Executes successfully (general command).
   * Try running `/timeout` or `/warn` in `#general` as a staff member.
   * *Expected:* Executes successfully (Staff bypasses channel check).
   * Try running `/timeout` or `/warn` in `#general` as a regular member (non-staff).
   * *Expected:* Ephemerally responds with `🤖 Command Restricted: Bot commands can only be used in the #butler-commands channel.`
2. **Role Restrictions Security:**
   * Try running `/reboot` or `/shutdown` as an Associate or regular member.
   * *Expected:* Ephemerally responds with `🚫 This command is restricted to Godfather only.` Console does not crash.

---

## MODULE 19 — The Setup Lounge System

**Commands Tested:** `/setups edit`, `/setups view`, `/setups leaderboard`, `/wishlist`, `/setup-champion-award`

1. **Specs Profile Setup:**
   * Run `/setups edit`.
   * *Expected:* A Modal popup appears asking for Monitors, PC Components, Peripherals, and Desk & Furniture.
   * Fill in the values and submit.
   * *Expected:* Ephemerally responds with `✅ Successfully updated your setup spec sheet!`.
2. **Interception & Rating Interface:**
   * Upload an image to `#gaming-setups`.
   * *Expected:* The bot deletes the original post, republishes it as a beautiful card embed with author avatar, caption, and direct rating buttons:
     * Row 0: `Aesthetics ✨` label button (disabled).
     * Row 1: Aesthetics rating buttons (`1 💀` to `5 👑` in secondary/grey style).
     * Row 2: `Cables 🔌` label button (disabled).
     * Row 3: Cable rating buttons (`1 💀` to `5 👑` in secondary/grey style).
     * Row 4: `View Specs 🖥️` button.
   * Click any rating button.
   * *Expected:* Ephemerally responds with a vote confirmation, and the embed's footer updates live with the new category score average and vote count.
3. **Potato Showdown:**
   * Upload an image in `#potato-setups`.
   * *Expected:* Reposted card contains direct rating buttons: `1 💀` to `5 👑` (in secondary/grey style).
   * Click any button.
   * *Expected:* Ephemerally responds with a vote confirmation, and the embed's footer updates live with the new potato average and vote count.
4. **Advice Threads Resolution:**
   * Post a question in `#setup-advice`.
   * *Expected:* The bot automatically opens a help thread. Inside the thread, the bot posts a welcome message with a `Mark as Resolved ✅` button.
   * In the thread, click `Mark as Resolved ✅` as the author.
   * *Expected:* Ephemerally prompts with a UserSelect menu. Select a member who helped.
   * *Expected:* Posts resolution message thanking the helper, locks the thread, and archives it.
5. **Product Scraper & Wishlist:**
   * Post an Amazon or PCPartPicker product link in `#setup-shopping-list`.
   * *Expected:* Deletes the link and publishes a rich product card showing price, description, and thumbnail, with buttons: `View Product 🛒` and `Add to Wishlist ⭐`.
   * Click `Add to Wishlist ⭐`.
   * *Expected:* Adds the product to the wishlist and updates the card's vote count. Run `/wishlist` to verify it displays in the top items.
6. **Weekly Champion Rotation:**
   * Run `/setup-champion-award winner:[@member]`.
   * *Expected:* Removes the weekly `🏆 Champion` role from any previous member, assigns it to the winner, and posts a gold-themed victory card to `#setup-chat`.

---

## MODULE 20 — Voice Channel Text-to-Speech (TTS)

**Commands Tested:** `/tts`, `/leave`

1. **Strict Channel Restriction Test:**
   * In a regular text channel (e.g. `#the-lounge`), run `/tts`.
   * *Expected:* The command ephemerally rejects with `❌ /tts must be executed inside your Voice Channel's built-in text chat, not in regular text channels!`.
2. **Joining Voice & Binding Chat:**
   * Join a Voice Channel (e.g. `🔊 Grand Lounge`), click the speech bubble icon to open its built-in chat, and run `/tts`.
   * *Expected:* Franklin joins the Voice Channel, self-deafens, and replies with `🎤 TTS System Active (Bound to built-in VC Chat)`.
3. **Speech Playback & Active Member Filter:**
   * Send a text message inside the VC chat while inside the VC.
   * *Expected:* Franklin speaks the message out loud through your voice channel using the default Indian English female voice.
   * Have a member outside the voice channel send a message in that VC chat.
   * *Expected:* Skipped (only members physically in the VC are vocalized).
4. **Changing Language / Accent:**
   * On the `/tts` panel, click **🌐 Language**.
   * *Expected:* A region picker appears — `🇮🇳 Indian Regional`, `🌍 English Accents`, `🌏 Asian & Middle Eastern`, `🇪🇺 European`. (Discord select menus hold 25 options and there are 34 voices, hence the two steps.)
   * Pick a region, then a voice (`Hindi`, `Japanese`, `Spanish`, `British English`, …). **⬅️ Back** returns to the panel.
   * *Expected:* Voice updates to that language's native female AI voice model with a gold confirmation card, and the preference persists across restarts.
5. **Disconnecting TTS:**
   * On the `/tts` panel, click **👋 Leave**.
   * *Expected:* Franklin disconnects and the panel becomes `🛑 TTS System Deactivated` with the buttons removed.
6. **Auto-Leave on Empty VC:**
   * Disconnect from the Voice Channel so zero human members remain.
   * *Expected:* Franklin instantly cuts off any active speech, empties the pending queue, and cleanly disconnects from the Voice Channel.

---

## MODULE 21 — GTA V 24/7 Radio Station Music Engine

**Commands Tested:** `/play`, `/pause`, `/resume`, `/skip`, `/stop`, `/queue`, `/nowplaying`

1. **24/7 Voice Channel Locking & Auto-Join:**
   * Boot the bot.
   * *Expected:*
     - **Radio Los Santos** joins VC `1503441915096469715` automatically.
     - **West Coast Classics** joins VC `1503441950014177552` automatically.
     - **Non-Stop-Pop FM** joins VC `1503441986441707631` automatically.
     - Rich presences show: `Listening to 106.1 FM · Modern Hip-Hop & Rap`, `Listening to 95.6 FM · Golden Era 90s West Coast`, `Listening to 100.7 FM · Pop, Dance & Hits`.
2. **Strict Voice Channel Chat Binding:**
   * Inside a general channel (e.g. `#the-lounge`), run `/play song_title`.
   * *Expected:* Ephemerally rejects: `❌ Wrong Radio Station Channel! The /play command is for designated 24/7 Radio Voice Channels...`.
3. **Playing Music in VC Built-in Chat:**
   * Join `Radio Los Santos` VC (`1503441915096469715`).
   * Open the VC's built-in text chat.
   * Run `/play Kendrick Lamar - Not Like Us`.
   * *Expected:* Bot acknowledges `🎶 Starting Playback on Radio Los Santos`, extracts stream via `yt-dlp`, and immediately begins playing audio through the voice channel.
   * *Expected:* Posts the GTA V station player card embed with interactive buttons (`⏯️ Pause/Resume`, `⏭️ Skip`, `🔁 Loop`, `📜 Queue`, `⏹️ Stop`).
4. **Interactive Button Controls:**
   * Click `⏯️ Pause / Resume` ➡️ Audio pauses, clicking again resumes.
   * Click `🔁 Loop Track` ➡️ Toggles track loop mode.
   * Click `📜 Queue` ➡️ Ephemerally displays the upcoming tracks.
   * Click `⏭️ Skip` ➡️ Immediately skips to the next track in queue.
   * Click `⏹️ Stop` ➡️ Stops playback and purges station queue.
5. **24/7 Watchdog Recovery:**
   * Server admin disconnects the bot from the VC manually.
   * *Expected:* Within 20 seconds, the 24/7 watchdog loop detects the disconnection and automatically reconnects the bot to its designated Voice Channel!

---

## MODULE 22 — Franklin Records (Anywhere Music Bot)

**Commands Tested:** `/records`, `/music join`, `/music play`, `/music pause`, `/music resume`, `/music skip`, `/music stop`, `/music queue`, `/music nowplaying`, `/music loop`, `/music leave`, `/setup-music-info`

1. **Dedicated Channel Constraint (#music-commands 1545642874358472715):**
   * Run `/music play song:test` in a regular text channel (e.g. `#the-lounge`) or inside a VC built-in chat.
   * *Expected:* Ephemerally rejects: `❌ Command Restricted! Franklin Records /music commands can only be executed in <#1545642874358472715>!`.
   * Run `/music play` inside `#music-commands` (`1545642874358472715`) while NOT connected to any VC.
   * *Expected:* Ephemerally rejects: `❌ You must be connected to a Voice Channel for Franklin Records to join!`.
2. **Reserved 24/7 Radio Station Protection:**
   * Connect to one of the 3 designated Radio Voice Channels (e.g. `Radio Los Santos`).
   * Run `/music play song:test` in `#music-commands`.
   * *Expected:* Ephemerally rejects: `❌ Reserved Radio Channel! Franklin Records cannot join Radio Los Santos because it is permanently reserved for GTA V 24/7 Radio. Connect to that channel and use /play in its voice chat!`.
3. **Any-VC Music Playback via #music-commands:**
   * Join any other Voice Channel (e.g. `🔊 Chill Lounge` or `🔊 Squad 1`).
   * In `#music-commands` (`1545642874358472715`), run:
     ```text
     /music play song:The Weeknd - Blinding Lights
     ```
   * *Expected:* Franklin Records connects to your active VC, self-deafens (`🎧`), and posts the gold-branded vinyl album player card with interactive buttons (`⏯️ Pause/Resume`, `⏭️ Skip`, `🔁 Loop Track`, `📜 Queue`, `⏹️ Stop`) in `#music-commands`!
4. **Interactive Controls & Auto-Leave:**
   * Test buttons (`⏯️ Pause/Resume`, `⏭️ Skip`, `🔁 Loop Track`, `📜 Queue`, `⏹️ Stop`).
   * Disconnect all human members from the VC.
   * *Expected:* Franklin Records automatically leaves the Voice Channel and clears its state after the channel becomes empty.
   * *Expected:* Franklin Records automatically leaves the Voice Channel and clears its state after the channel becomes empty.

---

## MODULE 23 — Bot Cluster Status & Real-Time Telemetry Dashboard

**Component Tested:** `#bot-status` Live Dashboard

1. **Persistent Real-Time Dashboard in `#bot-status`:**
   * Check the pinned status message in `#bot-status` (`1545529959114612757`).
   * *Expected:* Displays a clean, uncluttered real-time telemetry card auto-refreshing every 30s:
     * **Currently Running On:** Active node, status 🟢, process uptime, gateway latency.
     * **Monthly Runtime:** Active month time elapsed, quota limit/unlimited status.
     * **Next Failover Node:** Next standby host, takeover condition / projected switchover date.
2. **Channel Command Restriction:**
   * Run any bot command in `#bot-status`.
   * *Expected:* Blocked with error explaining `#bot-status` is strictly reserved for live system telemetry.

---

*The Richmen's Estate · The Architect Bot Complete Systems Verification Manual*