# Audit

Work in progress. Phases 1 to 3 only look for problems; nothing is fixed yet.

**How it is tested.** The real bot code, all its cogs and the real py-cord library run against a fake Discord that enforces Discord's own limits, with a temporary SQLite database. The network is blocked except for this PC. `.env`, Discord and the live database were never opened. The harness is in `tests/audit/`.


## Phase 1: inventory

Every part of the project that can be run, with its test status. Line numbers are those of commit `8cc5a9f`.

`scratch/` is ignored by Git and is not part of the project, so it is not listed. The `!` prefix commands in `bot/cogs/music.py` repeat the slash commands.

| Kind | not tested yet |
|---|---|
| commands | 117 |
| views | 49 |
| modals | 5 |
| listeners | 67 |
| loops | 15 |
| tasks | 27 |
| routes | 21 |
| pages | 10 |
| scripts | 7 |

### Slash commands (117)

| Command | Where | Status | Notes |
|---|---|---|---|
| `/8ball` | `bot/cogs/fun.py:63` | not tested yet |  |
| `/afk` | `bot/cogs/afk.py:24` | not tested yet |  |
| `/analytics` | `bot/cogs/stats.py:561` | not tested yet |  |
| `/announce` | `bot/cogs/admin.py:939` | not tested yet |  |
| `/antiraid agefilter` | `bot/cogs/server_tools.py:237` | not tested yet |  |
| `/antiraid config` | `bot/cogs/server_tools.py:205` | not tested yet |  |
| `/antiraid status` | `bot/cogs/server_tools.py:164` | not tested yet |  |
| `/antiraid toggle` | `bot/cogs/server_tools.py:187` | not tested yet |  |
| `/automod config` | `bot/cogs/automod.py:346` | not tested yet |  |
| `/automod status` | `bot/cogs/automod.py:316` | not tested yet |  |
| `/autopost` | `bot/cogs/auto_poster.py:303` | not tested yet |  |
| `/avatar` | `bot/cogs/utility.py:830` | not tested yet |  |
| `/ban` | `bot/cogs/moderation.py:934` | not tested yet |  |
| `/birthday next` | `bot/cogs/birthday.py:136` | not tested yet |  |
| `/birthday remove` | `bot/cogs/birthday.py:123` | not tested yet |  |
| `/birthday set` | `bot/cogs/birthday.py:83` | not tested yet |  |
| `/botinfo` | `bot/cogs/admin.py:1289` | not tested yet |  |
| `/case` | `bot/cogs/cases.py:128` | not tested yet |  |
| `/celebrate_festival` | `bot/cogs/festivals.py:558` | not tested yet |  |
| `/channelguard` | `bot/cogs/channel_guard.py:220` | not tested yet |  |
| `/claim` | `bot/cogs/utility.py:991` | not tested yet |  |
| `/clearwarnings` | `bot/cogs/moderation.py:586` | not tested yet |  |
| `/coinflip` | `bot/cogs/fun.py:49` | not tested yet |  |
| `/compliment` | `bot/cogs/interactions.py:150` | not tested yet |  |
| `/dm` | `bot/cogs/utility.py:759` | not tested yet |  |
| `/elevate` | `bot/cogs/admin.py:1669` | not tested yet |  |
| `/embed` | `bot/cogs/utility.py:722` | not tested yet |  |
| `/festival_preview` | `bot/cogs/festivals.py:524` | not tested yet |  |
| `/gear` | `bot/cogs/setups.py:1472` | not tested yet |  |
| `/giveaway` | `bot/cogs/giveaway.py:952` | not tested yet |  |
| `/guide-post` | `bot/cogs/channel_guide.py:1038` | not tested yet |  |
| `/heist` | `bot/cogs/utility.py:911` | not tested yet |  |
| `/highfive` | `bot/cogs/interactions.py:77` | not tested yet |  |
| `/kick` | `bot/cogs/moderation.py:817` | not tested yet |  |
| `/leaderboard` | `bot/cogs/leveling.py:861` | not tested yet |  |
| `/lock` | `bot/cogs/admin.py:984` | not tested yet |  |
| `/lockdown` | `bot/cogs/server_tools.py:69` | not tested yet |  |
| `/memberinfo` | `bot/cogs/admin.py:1136` | not tested yet |  |
| `/modstats` | `bot/cogs/automod.py:394` | not tested yet |  |
| `/music` | `bot/cogs/music.py:940` | not tested yet |  |
| `/myroles` | `bot/cogs/roles.py:882` | not tested yet |  |
| `/new` | `bot/cogs/tickets.py:294` | not tested yet |  |
| `/news` | `bot/cogs/news.py:829` | not tested yet |  |
| `/newssync` | `bot/cogs/news.py:1178` | not tested yet |  |
| `/note add` | `bot/cogs/cases.py:42` | not tested yet |  |
| `/note clear` | `bot/cogs/cases.py:84` | not tested yet |  |
| `/pfp` | `bot/cogs/utility.py:787` | not tested yet |  |
| `/play` | `bot/cogs/music.py:876` | not tested yet |  |
| `/poll` | `bot/cogs/utility.py:546` | not tested yet |  |
| `/purge` | `bot/cogs/moderation.py:1125` | not tested yet |  |
| `/qna` | `bot/cogs/utility.py:888` | not tested yet |  |
| `/quests` | `bot/cogs/utility.py:964` | not tested yet |  |
| `/quote` | `bot/cogs/fun.py:81` | not tested yet |  |
| `/radio` | `bot/cogs/music.py:921` | not tested yet |  |
| `/rank` | `bot/cogs/leveling.py:620` | not tested yet |  |
| `/rankcard background` | `bot/cogs/leveling.py:717` | not tested yet |  |
| `/rankcard color` | `bot/cogs/leveling.py:781` | not tested yet |  |
| `/rankcard customize` | `bot/cogs/leveling.py:680` | not tested yet |  |
| `/rankcard reset` | `bot/cogs/leveling.py:843` | not tested yet |  |
| `/records` | `bot/cogs/music.py:970` | not tested yet |  |
| `/reminder` | `bot/cogs/utility.py:608` | not tested yet |  |
| `/report` | `bot/cogs/moderation.py:1178` | not tested yet |  |
| `/reset` | `bot/cogs/admin.py:1309` | not tested yet |  |
| `/revoke_dot` | `bot/cogs/admin.py:1794` | not tested yet |  |
| `/roast` | `bot/cogs/interactions.py:127` | not tested yet |  |
| `/roleinfo` | `bot/cogs/admin.py:1206` | not tested yet |  |
| `/rps` | `bot/cogs/interactions.py:95` | not tested yet |  |
| `/schedule create` | `bot/cogs/announcements.py:33` | not tested yet |  |
| `/schedule list` | `bot/cogs/announcements.py:134` | not tested yet |  |
| `/serverinfo` | `bot/cogs/admin.py:1235` | not tested yet |  |
| `/setnick` | `bot/cogs/admin.py:1105` | not tested yet |  |
| `/shadowmute` | `bot/cogs/automod.py:454` | not tested yet |  |
| `/slowmode` | `bot/cogs/admin.py:1072` | not tested yet |  |
| `/slowsuggest` | `bot/cogs/moderation.py:1864` | not tested yet |  |
| `/spotlight add` | `bot/cogs/youtube.py:1650` | not tested yet |  |
| `/spotlight broadcast` | `bot/cogs/youtube.py:1515` | not tested yet |  |
| `/spotlight check` | `bot/cogs/youtube.py:1485` | not tested yet |  |
| `/spotlight list` | `bot/cogs/youtube.py:1625` | not tested yet |  |
| `/spotlight remove` | `bot/cogs/youtube.py:1708` | not tested yet |  |
| `/squad` | `bot/cogs/utility.py:845` | not tested yet |  |
| `/stage` | `bot/cogs/utility.py:857` | not tested yet |  |
| `/starboard-setup` | `bot/cogs/starboard.py:163` | not tested yet |  |
| `/start` | `bot/cogs/admin.py:1571` | not tested yet |  |
| `/stats` | `bot/cogs/stats.py:432` | not tested yet |  |
| `/stop` | `bot/cogs/admin.py:1464` | not tested yet |  |
| `/streak check` | `bot/cogs/streaks.py:199` | not tested yet |  |
| `/streak leaderboard` | `bot/cogs/streaks.py:249` | not tested yet |  |
| `/suggest` | `bot/cogs/utility.py:493` | not tested yet |  |
| `/tempban` | `bot/cogs/moderation.py:1617` | not tested yet |  |
| `/ticket` | `bot/cogs/tickets.py:299` | not tested yet |  |
| `/timeout` | `bot/cogs/moderation.py:634` | not tested yet |  |
| `/topic` | `bot/cogs/interactions.py:166` | not tested yet |  |
| `/trivia play` | `bot/cogs/trivia.py:30` | not tested yet |  |
| `/trivia score` | `bot/cogs/trivia.py:110` | not tested yet |  |
| `/tts` | `bot/cogs/tts.py:714` | not tested yet |  |
| `/unban` | `bot/cogs/moderation.py:1054` | not tested yet |  |
| `/unlock` | `bot/cogs/admin.py:1028` | not tested yet |  |
| `/unlockdown` | `bot/cogs/server_tools.py:117` | not tested yet |  |
| `/unshadowmute` | `bot/cogs/automod.py:531` | not tested yet |  |
| `/untimeout` | `bot/cogs/moderation.py:761` | not tested yet |  |
| `/verify-stats` | `bot/cogs/verification.py:238` | not tested yet |  |
| `/warn` | `bot/cogs/moderation.py:431` | not tested yet |  |
| `/warnings` | `bot/cogs/moderation.py:530` | not tested yet |  |
| `/wishlist` | `bot/cogs/setups.py:1501` | not tested yet |  |
| `/wordfilter add` | `bot/cogs/wordfilter.py:140` | not tested yet |  |
| `/wordfilter exempt` | `bot/cogs/wordfilter.py:222` | not tested yet |  |
| `/wordfilter list` | `bot/cogs/wordfilter.py:204` | not tested yet |  |
| `/wordfilter remove` | `bot/cogs/wordfilter.py:177` | not tested yet |  |
| `/xp channelmultiplier` | `bot/cogs/leveling.py:1068` | not tested yet |  |
| `/xp give` | `bot/cogs/leveling.py:901` | not tested yet |  |
| `/xp globalmultiplier` | `bot/cogs/leveling.py:1043` | not tested yet |  |
| `/xp ignore` | `bot/cogs/leveling.py:1093` | not tested yet |  |
| `/xp ignorelist` | `bot/cogs/leveling.py:1116` | not tested yet |  |
| `/xp reset` | `bot/cogs/leveling.py:999` | not tested yet |  |
| `/xp setlevel` | `bot/cogs/leveling.py:951` | not tested yet |  |
| `/xp status` | `bot/cogs/leveling.py:1137` | not tested yet |  |
| `/xp syncall` | `bot/cogs/leveling.py:1162` | not tested yet |  |

### Buttons and menus (49)

| View | Where | Buttons | Status | Notes |
|---|---|---|---|---|
| `AnnouncementRoleSelect` | `bot/cogs/admin.py:321` | made in code | not tested yet |  |
| `AnnouncementSetupView` | `bot/cogs/admin.py:352` | made in code | not tested yet |  |
| `GodfatherApprovalButtonView` | `bot/cogs/admin.py:836` | Approve Elevation, Deny Request | not tested yet |  |
| `SoleGodfatherConfirmView` | `bot/cogs/admin.py:855` | Confirm & Grant . Role, Cancel | not tested yet |  |
| `ConfirmResetView` | `bot/cogs/admin.py:1314` | Yes, Reset Server, Cancel | not tested yet |  |
| `StopPlatformSelect` | `bot/cogs/admin.py:1479` | made in code | not tested yet |  |
| `StopPlatformView` | `bot/cogs/admin.py:1534` | Cancel | not tested yet |  |
| `StartPlatformSelect` | `bot/cogs/admin.py:1585` | made in code | not tested yet |  |
| `StartPlatformView` | `bot/cogs/admin.py:1636` | Cancel | not tested yet |  |
| `ChannelDirectoryDropdown` | `bot/cogs/channel_guide.py:974` | made in code | not tested yet |  |
| `ChannelDirectoryView` | `bot/cogs/channel_guide.py:1018` | made in code | not tested yet |  |
| `_GiveawayButtons` | `bot/cogs/giveaway.py:383` | made in code | not tested yet |  |
| `GiveawaySetupView` | `bot/cogs/giveaway.py:528` | made in code | not tested yet |  |
| `RankCardThemeSelect` | `bot/cogs/leveling.py:166` | made in code | not tested yet |  |
| `RankCardStyleSelect` | `bot/cogs/leveling.py:224` | made in code | not tested yet |  |
| `RankCardCustomizerView` | `bot/cogs/leveling.py:267` | made in code | not tested yet |  |
| `FranklinRecordsControlView` | `bot/cogs/music.py:33` | Pause / Resume, Skip, Loop Track, Queue, Stop, Leave | not tested yet |  |
| `EstateNewsRoleSelect` | `bot/cogs/news.py:177` | made in code | not tested yet |  |
| `EstateNewsSetupView` | `bot/cogs/news.py:208` | made in code | not tested yet |  |
| `RankButton` | `bot/cogs/roles.py:548` | made in code | not tested yet |  |
| `ClearRankButton` | `bot/cogs/roles.py:600` | made in code | not tested yet |  |
| `GameRankClaimView` | `bot/cogs/roles.py:647` | made in code | not tested yet |  |
| `RoleButton` | `bot/cogs/roles.py:335` | made in code | not tested yet |  |
| `ExclusiveRoleButton` | `bot/cogs/roles.py:453` | made in code | not tested yet |  |
| `GenderRoleButton` | `bot/cogs/roles.py:671` | made in code | not tested yet |  |
| `SetupStarRatingButton` | `bot/cogs/setups.py:226` | made in code | not tested yet |  |
| `SetupRatingSelectorView` | `bot/cogs/setups.py:366` | made in code | not tested yet |  |
| `SetupActionView` | `bot/cogs/setups.py:374` | Details & Specs | not tested yet |  |
| `SetupRatingButton` | `bot/cogs/setups.py:505` | made in code | not tested yet |  |
| `SetupRatingView` | `bot/cogs/setups.py:520` | made in code | not tested yet |  |
| `SetupAdviceSolvedView` | `bot/cogs/setups.py:529` | Mark as Solved | not tested yet |  |
| `GearCardActionView` | `bot/cogs/setups.py:588` | Recommend, Want This, Details, Discussion | not tested yet |  |
| `WishlistRemoveSelect` | `bot/cogs/setups.py:914` | made in code | not tested yet |  |
| `WishlistRemoveView` | `bot/cogs/setups.py:983` | made in code | not tested yet |  |
| `GearPreviewView` | `bot/cogs/setups.py:1083` | Publish to Store, Edit Form, Cancel | not tested yet |  |
| `OperationsCenterView` | `bot/cogs/stats.py:253` | 🔄 Refresh, 🎛 Audio, 🛡 Failover, 📊 Details | not tested yet |  |
| `OpenTicketButton` | `bot/cogs/tickets.py:147` | Open a Ticket | not tested yet |  |
| `TicketControlView` | `bot/cogs/tickets.py:161` | Claim Ticket, Close Ticket | not tested yet |  |
| `_TTSOwnedView` | `bot/cogs/tts.py:151` | made in code | not tested yet |  |
| `TTSLanguageSelect` | `bot/cogs/tts.py:173` | made in code | not tested yet |  |
| `TTSRegionSelect` | `bot/cogs/tts.py:217` | made in code | not tested yet |  |
| `TTSLanguageView` | `bot/cogs/tts.py:251` | Back | not tested yet |  |
| `TTSControlView` | `bot/cogs/tts.py:271` | Language, Leave | not tested yet |  |
| `SquadSetupView` | `bot/cogs/utility.py:299` | made in code | not tested yet |  |
| `JoinSquadView` | `bot/cogs/utility.py:166` | Join Squad | not tested yet |  |
| `HeistCrewView` | `bot/cogs/utility.py:933` | Join Crew 💰 | not tested yet |  |
| `VerifyButton` | `bot/cogs/verification.py:53` | I have read the rules — Verify Me | not tested yet |  |
| `WelcomeEntranceView` | `bot/cogs/welcome.py:67` | Verify, My Status, Explore Estate | not tested yet |  |
| `RadioControlView` | `bot/radio/manager.py:40` | Pause / Resume, Skip, Loop Track, Queue, Stop | not tested yet |  |

### Modals (5)

| Modal | Where | Status | Notes |
|---|---|---|---|
| `PublishAnnouncementFormModal` | `bot/cogs/admin.py:261` | not tested yet |  |
| `LaunchGiveawayFormModal` | `bot/cogs/giveaway.py:453` | not tested yet |  |
| `CreateEstateNewsModal` | `bot/cogs/news.py:119` | not tested yet |  |
| `SubmitGearModal` | `bot/cogs/setups.py:991` | not tested yet |  |
| `SquadDetailsModal` | `bot/cogs/utility.py:97` | not tested yet |  |

### Event listeners (67)

| Event | Where | Status | Notes |
|---|---|---|---|
| `on_message` | `bot/cogs/afk.py:47` | not tested yet |  |
| `on_message` | `bot/cogs/automod.py:151` | not tested yet |  |
| `on_message` | `bot/cogs/cases.py:210` | not tested yet |  |
| `on_message` | `bot/cogs/channel_guard.py:129` | not tested yet |  |
| `on_raw_message_delete` | `bot/cogs/giveaway.py:899` | not tested yet |  |
| `on_ready` | `bot/cogs/giveaway.py:906` | not tested yet |  |
| `on_ready` | `bot/cogs/leveling.py:291` | not tested yet |  |
| `on_message` | `bot/cogs/leveling.py:353` | not tested yet |  |
| `on_ready` | `bot/cogs/logging.py:118` | not tested yet |  |
| `on_member_update` | `bot/cogs/logging.py:132` | not tested yet |  |
| `on_guild_role_create` | `bot/cogs/logging.py:177` | not tested yet |  |
| `on_guild_role_delete` | `bot/cogs/logging.py:193` | not tested yet |  |
| `on_guild_role_update` | `bot/cogs/logging.py:207` | not tested yet |  |
| `on_voice_state_update` | `bot/cogs/logging.py:235` | not tested yet |  |
| `on_invite_create` | `bot/cogs/logging.py:327` | not tested yet |  |
| `on_invite_delete` | `bot/cogs/logging.py:352` | not tested yet |  |
| `on_member_join` | `bot/cogs/logging.py:369` | not tested yet |  |
| `on_message_delete` | `bot/cogs/moderation.py:1211` | not tested yet |  |
| `on_message_edit` | `bot/cogs/moderation.py:1231` | not tested yet |  |
| `on_member_join` | `bot/cogs/moderation.py:1252` | not tested yet |  |
| `on_member_remove` | `bot/cogs/moderation.py:1282` | not tested yet |  |
| `on_member_ban` | `bot/cogs/moderation.py:1487` | not tested yet |  |
| `on_member_unban` | `bot/cogs/moderation.py:1555` | not tested yet |  |
| `on_message` | `bot/cogs/moderation.py:1765` | not tested yet |  |
| `on_voice_state_update` | `bot/cogs/music.py:1089` | not tested yet |  |
| `on_message` | `bot/cogs/music.py:1108` | not tested yet |  |
| `on_ready` | `bot/cogs/news.py:412` | not tested yet |  |
| `on_message` | `bot/cogs/news.py:1168` | not tested yet |  |
| `on_ready` | `bot/cogs/roles.py:869` | not tested yet |  |
| `on_member_join` | `bot/cogs/server_tools.py:267` | not tested yet |  |
| `on_ready` | `bot/cogs/setups.py:1197` | not tested yet |  |
| `on_message` | `bot/cogs/setups.py:1541` | not tested yet |  |
| `on_raw_reaction_add` | `bot/cogs/starboard.py:35` | not tested yet |  |
| `on_raw_reaction_remove` | `bot/cogs/starboard.py:111` | not tested yet |  |
| `on_ready` | `bot/cogs/streaks.py:55` | not tested yet |  |
| `on_message` | `bot/cogs/streaks.py:121` | not tested yet |  |
| `on_ready` | `bot/cogs/tickets.py:246` | not tested yet |  |
| `on_raw_thread_delete` | `bot/cogs/tickets.py:282` | not tested yet |  |
| `on_raw_thread_update` | `bot/cogs/tickets.py:287` | not tested yet |  |
| `on_ready` | `bot/cogs/tts.py:390` | not tested yet |  |
| `on_message` | `bot/cogs/tts.py:550` | not tested yet |  |
| `on_voice_state_update` | `bot/cogs/tts.py:596` | not tested yet |  |
| `on_raw_message_delete` | `bot/cogs/utility.py:483` | not tested yet |  |
| `on_raw_bulk_message_delete` | `bot/cogs/utility.py:487` | not tested yet |  |
| `on_ready` | `bot/cogs/verification.py:180` | not tested yet |  |
| `on_member_join` | `bot/cogs/verification.py:184` | not tested yet |  |
| `on_ready` | `bot/cogs/welcome.py:276` | not tested yet |  |
| `on_member_join` | `bot/cogs/welcome.py:284` | not tested yet |  |
| `on_ready` | `bot/cogs/wordfilter.py:40` | not tested yet |  |
| `on_message` | `bot/cogs/wordfilter.py:107` | not tested yet |  |
| `on_message_edit` | `bot/cogs/wordfilter.py:120` | not tested yet |  |
| `on_ready` | `bot/cogs/youtube.py:691` | not tested yet |  |
| `on_voice_state_update` | `bot/cogs/youtube.py:1275` | not tested yet |  |
| `on_ready` | `bot/main.py:546` | not tested yet |  |
| `on_disconnect` | `bot/main.py:746` | not tested yet |  |
| `on_resumed` | `bot/main.py:753` | not tested yet |  |
| `on_member_join` | `bot/main.py:761` | not tested yet |  |
| `on_member_remove` | `bot/main.py:765` | not tested yet |  |
| `on_guild_join` | `bot/main.py:769` | not tested yet |  |
| `on_application_command` | `bot/main.py:773` | not tested yet |  |
| `on_application_command_completion` | `bot/main.py:787` | not tested yet |  |
| `on_command` | `bot/main.py:793` | not tested yet |  |
| `on_command_completion` | `bot/main.py:799` | not tested yet |  |
| `on_command_error` | `bot/main.py:803` | not tested yet |  |
| `on_application_command_error` | `bot/main.py:808` | not tested yet |  |
| `on_ready` | `bot/radio/manager.py:164` | not tested yet |  |
| `on_voice_state_update` | `bot/radio/manager.py:353` | not tested yet |  |

### Timers (repeating tasks) (15)

| Timer | Where | Runs | Status | Notes |
|---|---|---|---|---|
| `temp_ban_checker` | `bot/cogs/automod.py:84` | `tasks.loop(seconds=60)` | not tested yet |  |
| `birthday_check` | `bot/cogs/birthday.py:31` | `tasks.loop(time=time(8, tzinfo=timezone.utc))` | not tested yet |  |
| `daily_festival_loop` | `bot/cogs/festivals.py:418` | `tasks.loop(minutes=30)` | not tested yet |  |
| `weekly_leaderboard` | `bot/cogs/leveling.py:297` | `tasks.loop(hours=24)` | not tested yet |  |
| `census_topic_loop` | `bot/cogs/moderation.py:402` | `tasks.loop(minutes=15)` | not tested yet |  |
| `deafen_watchdog` | `bot/cogs/music.py:620` | `tasks.loop(seconds=15)` | not tested yet |  |
| `news_poll_loop` | `bot/cogs/news.py:814` | `tasks.loop(minutes=30)` | not tested yet |  |
| `live_status_updater` | `bot/cogs/stats.py:713` | `tasks.loop(seconds=30)` | not tested yet |  |
| `expire_squads` | `bot/cogs/utility.py:473` | `tasks.loop(minutes=15)` | not tested yet |  |
| `voice_xp_loop` | `bot/cogs/xp_events.py:66` | `tasks.loop(minutes=VOICE_XP_INTERVAL)` | not tested yet |  |
| `decay_loop` | `bot/cogs/xp_events.py:118` | `tasks.loop(hours=24)` | not tested yet |  |
| `youtube_poll` | `bot/cogs/youtube.py:962` | `tasks.loop(minutes=POLL_INTERVAL)` | not tested yet |  |
| `spotlight_updater` | `bot/cogs/youtube.py:974` | `tasks.loop(minutes=30)` | not tested yet |  |
| `broadcast_vc_scanner` | `bot/cogs/youtube.py:1222` | `tasks.loop(seconds=15)` | not tested yet |  |
| `voice_watchdog` | `bot/radio/manager.py:369` | `tasks.loop(seconds=20)` | not tested yet |  |

### One-off background tasks (27)

| Where | Code | Status | Notes |
|---|---|---|---|
| `bot/cogs/admin.py:595` | `asyncio.create_task(self._handle_timeout(seconds))` | not tested yet |  |
| `bot/cogs/announcements.py:92` | `self.bot.loop.create_task(self._fire_announcement(target, embed, ping_` | not tested yet |  |
| `bot/cogs/giveaway.py:942` | `self.bot.loop.create_task(self._end_giveaway(channel.get_partial_messa` | not tested yet |  |
| `bot/cogs/giveaway.py:787` | `self.cog.bot.loop.create_task(self.cog._end_giveaway(msg, self.config_` | not tested yet |  |
| `bot/cogs/moderation.py:1697` | `self.bot.loop.create_task(self._schedule_unban(ctx.guild, member.id, d` | not tested yet |  |
| `bot/cogs/moderation.py:1474` | `asyncio.create_task(send_farewell_dm(member, guild, self.bot))` | not tested yet |  |
| `bot/cogs/music.py:235` | `asyncio.create_task(_idle_countdown())` | not tested yet |  |
| `bot/cogs/music.py:413` | `asyncio.create_task(self._player_worker())` | not tested yet |  |
| `bot/cogs/news.py:415` | `self.bot.loop.create_task(self._seed_news_feeds())` | not tested yet |  |
| `bot/cogs/news.py:416` | `self.bot.loop.create_task(self._catchup_all_raw_channels())` | not tested yet |  |
| `bot/cogs/tts.py:336` | `asyncio.create_task(self._generate(text, voice, slots))` | not tested yet |  |
| `bot/cogs/tts.py:802` | `asyncio.create_task(self._queue_worker(guild_id))` | not tested yet |  |
| `bot/cogs/tts.py:860` | `asyncio.create_task(self._queue_worker(guild_id))` | not tested yet |  |
| `bot/cogs/utility.py:666` | `self.bot.loop.create_task(self._send_reminder(ctx.author, delta, messa` | not tested yet |  |
| `bot/cogs/youtube.py:693` | `self.bot.loop.create_task(self._seed_feeds())` | not tested yet |  |
| `bot/cogs/youtube.py:694` | `self.bot.loop.create_task(self._cleanup_stale_broadcast_alerts())` | not tested yet |  |
| `bot/main.py:1488` | `asyncio.create_task(asyncio.to_thread(_probe_udp))` | not tested yet |  |
| `bot/main.py:1764` | `asyncio.create_task(_launch_radio_network())` | not tested yet |  |
| `bot/main.py:1767` | `asyncio.create_task(failover.start_heartbeat_loop(bot, radio_bots))` | not tested yet |  |
| `bot/main.py:744` | `asyncio.create_task(_finish_boot())` | not tested yet |  |
| `bot/main.py:1286` | `asyncio.create_task(self._start())` | not tested yet |  |
| `bot/main.py:1240` | `asyncio.create_task(_self_keepalive())` | not tested yet |  |
| `bot/main.py:1807` | `asyncio.ensure_future(vc.disconnect(force=True))` | not tested yet |  |
| `bot/main.py:1762` | `asyncio.create_task(_run_radio(r_bot, (idx + 1) * 5.0))` | not tested yet |  |
| `bot/main.py:1810` | `asyncio.ensure_future(vc.disconnect(force=True))` | not tested yet |  |
| `bot/radio/audio.py:572` | `asyncio.create_task(refresh_song_stream(queue[0]))` | not tested yet |  |
| `bot/radio/manager.py:178` | `asyncio.create_task(self._player_worker())` | not tested yet |  |

### Web routes (21)

| Route | Who | Status | Notes |
|---|---|---|---|
| `/` | everyone | not tested yet |  |
| `/health` | everyone | not tested yet |  |
| `/ping` | everyone | not tested yet |  |
| `/about` | everyone | not tested yet |  |
| `/signin` | everyone | not tested yet |  |
| `/commands.json` | everyone | not tested yet |  |
| `/css/*, /js/*, /assets/*` | everyone | not tested yet |  |
| `/staff` | staff | not tested yet |  |
| `/staff/login` | everyone | not tested yet |  |
| `/staff/callback` | everyone | not tested yet |  |
| `POST /staff/logout` | everyone | not tested yet |  |
| `/logs` | staff | not tested yet |  |
| `/api/me` | staff | not tested yet |  |
| `/api/public` | everyone | not tested yet |  |
| `/api/overview` | staff | not tested yet |  |
| `/api/moderation` | staff | not tested yet |  |
| `/api/members` | staff | not tested yet |  |
| `/api/community` | staff | not tested yet |  |
| `/api/franklin` | staff | not tested yet |  |
| `/api/members/search` | staff | not tested yet |  |
| `/api/members/{id}/case` | staff | not tested yet |  |

### Pages and browser scripts (10)

| File | Status | Notes |
|---|---|---|
| `web/frontend/about.html` | not tested yet |  |
| `web/frontend/signin.html` | not tested yet |  |
| `web/backend/pages/staff.html` | not tested yet |  |
| `web/frontend/js/api.js` | not tested yet |  |
| `web/frontend/js/public.js` | not tested yet |  |
| `web/frontend/js/signin.js` | not tested yet |  |
| `web/frontend/js/staff.js` | not tested yet |  |
| `web/frontend/js/ui.js` | not tested yet |  |
| `web/frontend/css/style.css` | not tested yet |  |
| `web/frontend/vercel.json` | not tested yet |  |

### Scripts and entry points (7)

| File | Status | Notes |
|---|---|---|
| `main.py` | not tested yet |  |
| `bot/main.py` | not tested yet |  |
| `run_local.py` | not tested yet |  |
| `run_local.bat` | not tested yet |  |
| `bot/database/migrate_db.py` | not tested yet |  |
| `bot/utils/command_indexer.py` | not tested yet |  |
| `bot/utils/reboot_cleaner.py` | not tested yet |  |

## Phase 2: test results

### Existing tests, before any change

All 12 test files passed: `test_full_start` (9 tests), `test_stop` (9), `test_music_player`, `test_console_format` (7), `test_local_mode` (8), `test_playlists`, `test_records` (17), `test_tts`, `test_voice_transport`, `test_web_auth` (20), `test_web_data` (16), `test_web_visits` (2).
