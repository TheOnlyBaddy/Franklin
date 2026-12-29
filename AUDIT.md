# Audit

Work in progress. Phases 1 to 3 only look for problems; nothing is fixed yet.

**How it is tested.** The real bot code, all its cogs and the real py-cord library run against a fake Discord that enforces Discord's own limits, with a temporary SQLite database. The network is blocked except for this PC. `.env`, Discord and the live database were never opened. The harness is in `tests/audit/`.


## Phase 1: inventory

Every part of the project that can be run, with its test status. Line numbers are those of commit `8cc5a9f`.

`scratch/` is ignored by Git and is not part of the project, so it is not listed. The `!` prefix commands in `bot/cogs/music.py` repeat the slash commands.

| Kind | failed | not testable | tested |
|---|---|---|---|
| commands | 50 | 0 | 67 |
| views | 8 | 5 | 36 |
| modals | 3 | 0 | 2 |
| listeners | 15 | 3 | 49 |
| loops | 4 | 2 | 9 |
| tasks | 4 | 11 | 12 |
| routes | 0 | 0 | 21 |
| pages | 1 | 1 | 8 |
| scripts | 2 | 0 | 5 |

### Slash commands (117)

| Command | Where | Status | Notes |
|---|---|---|---|
| `/8ball` | `bot/cogs/fun.py:63` | failed | Text that is too long gives a raw error |
| `/afk` | `bot/cogs/afk.py:24` | failed | Text that is too long gives a raw error |
| `/analytics` | `bot/cogs/stats.py:561` | tested |  |
| `/announce` | `bot/cogs/admin.py:939` | failed | Longest allowed title is refused by Discord |
| `/antiraid agefilter` | `bot/cogs/server_tools.py:237` | tested |  |
| `/antiraid config` | `bot/cogs/server_tools.py:205` | tested |  |
| `/antiraid status` | `bot/cogs/server_tools.py:164` | tested |  |
| `/antiraid toggle` | `bot/cogs/server_tools.py:187` | tested |  |
| `/automod config` | `bot/cogs/automod.py:346` | tested |  |
| `/automod status` | `bot/cogs/automod.py:316` | tested |  |
| `/autopost` | `bot/cogs/auto_poster.py:303` | tested |  |
| `/avatar` | `bot/cogs/utility.py:830` | tested |  |
| `/ban` | `bot/cogs/moderation.py:934` | failed | Always fails: the member gets the ban DM but is not banned |
| `/birthday next` | `bot/cogs/birthday.py:136` | failed | Order is January first, not the next birthday |
| `/birthday remove` | `bot/cogs/birthday.py:123` | tested |  |
| `/birthday set` | `bot/cogs/birthday.py:83` | failed | 29 February is never announced in normal years |
| `/botinfo` | `bot/cogs/admin.py:1289` | failed | Any member can press Refresh; dead after a restart |
| `/case` | `bot/cogs/cases.py:128` | tested |  |
| `/celebrate_festival` | `bot/cogs/festivals.py:558` | failed | Very long name: post is lost |
| `/channelguard` | `bot/cogs/channel_guard.py:220` | tested |  |
| `/claim` | `bot/cogs/utility.py:991` | tested |  |
| `/clearwarnings` | `bot/cogs/moderation.py:586` | tested |  |
| `/coinflip` | `bot/cogs/fun.py:49` | tested |  |
| `/compliment` | `bot/cogs/interactions.py:150` | tested |  |
| `/dm` | `bot/cogs/utility.py:759` | failed | Text that is too long gives a raw error |
| `/elevate` | `bot/cogs/admin.py:1669` | failed | Always fails (`time` is not imported) |
| `/embed` | `bot/cogs/utility.py:722` | failed | Text that is too long gives a raw error; picture that is not a link fails |
| `/festival_preview` | `bot/cogs/festivals.py:524` | failed | Text that is too long gives a raw error |
| `/gear` | `bot/cogs/setups.py:1472` | tested |  |
| `/giveaway` | `bot/cogs/giveaway.py:952` | failed | Picture that is not a link stops the launch; reroll can pick the last winner again |
| `/guide-post` | `bot/cogs/channel_guide.py:1038` | failed | Fails without options (`YouTube` is not defined) |
| `/heist` | `bot/cogs/utility.py:911` | failed | Text that is too long gives a raw error |
| `/highfive` | `bot/cogs/interactions.py:77` | tested |  |
| `/kick` | `bot/cogs/moderation.py:817` | failed | Text that is too long gives a raw error |
| `/leaderboard` | `bot/cogs/leveling.py:861` | tested |  |
| `/lock` | `bot/cogs/admin.py:984` | failed | Text that is too long gives a raw error |
| `/lockdown` | `bot/cogs/server_tools.py:69` | failed | Text that is too long gives a raw error; one refused channel stops it halfway |
| `/memberinfo` | `bot/cogs/admin.py:1136` | tested |  |
| `/modstats` | `bot/cogs/automod.py:394` | tested |  |
| `/music` | `bot/cogs/music.py:940` | tested | Refusals and panels only; real voice and song search need the internet |
| `/myroles` | `bot/cogs/roles.py:882` | tested |  |
| `/new` | `bot/cogs/tickets.py:294` | failed | Twice at once opens two tickets |
| `/news` | `bot/cogs/news.py:829` | tested |  |
| `/newssync` | `bot/cogs/news.py:1178` | tested |  |
| `/note add` | `bot/cogs/cases.py:42` | failed | Very long note: log post is lost |
| `/note clear` | `bot/cogs/cases.py:84` | tested |  |
| `/pfp` | `bot/cogs/utility.py:787` | tested |  |
| `/play` | `bot/cogs/music.py:876` | tested | Refusals and panels only; real voice and song search need the internet |
| `/poll` | `bot/cogs/utility.py:546` | failed | Text that is too long gives a raw error |
| `/purge` | `bot/cogs/moderation.py:1125` | failed | 0 deletes 1 message |
| `/qna` | `bot/cogs/utility.py:888` | failed | Text that is too long gives a raw error |
| `/quests` | `bot/cogs/utility.py:964` | tested |  |
| `/quote` | `bot/cogs/fun.py:81` | tested |  |
| `/radio` | `bot/cogs/music.py:921` | tested | Refusals and panels only; real voice and song search need the internet |
| `/rank` | `bot/cogs/leveling.py:620` | tested |  |
| `/rankcard background` | `bot/cogs/leveling.py:717` | tested |  |
| `/rankcard color` | `bot/cogs/leveling.py:781` | tested |  |
| `/rankcard customize` | `bot/cogs/leveling.py:680` | tested |  |
| `/rankcard reset` | `bot/cogs/leveling.py:843` | tested |  |
| `/records` | `bot/cogs/music.py:970` | tested | Refusals and panels only; real voice and song search need the internet |
| `/reminder` | `bot/cogs/utility.py:608` | failed | Negative time fires at once, huge time fails, lost after a restart |
| `/report` | `bot/cogs/moderation.py:1178` | failed | Text that is too long gives a raw error |
| `/reset` | `bot/cogs/admin.py:1309` | failed | Never ends when Discord refuses to delete a message |
| `/revoke_dot` | `bot/cogs/admin.py:1794` | tested |  |
| `/roast` | `bot/cogs/interactions.py:127` | tested |  |
| `/roleinfo` | `bot/cogs/admin.py:1206` | tested |  |
| `/rps` | `bot/cogs/interactions.py:95` | tested |  |
| `/schedule create` | `bot/cogs/announcements.py:33` | failed | Negative time fires at once, huge time fails, lost after a restart |
| `/schedule list` | `bot/cogs/announcements.py:134` | tested |  |
| `/serverinfo` | `bot/cogs/admin.py:1235` | tested |  |
| `/setnick` | `bot/cogs/admin.py:1105` | failed | Text that is too long gives a raw error; no rank check |
| `/shadowmute` | `bot/cogs/automod.py:454` | failed | Text that is too long gives a raw error; refused for the Lawyer |
| `/slowmode` | `bot/cogs/admin.py:1072` | tested |  |
| `/slowsuggest` | `bot/cogs/moderation.py:1864` | tested |  |
| `/spotlight add` | `bot/cogs/youtube.py:1650` | failed | A long name breaks `/spotlight list` and `/spotlight check` for everyone |
| `/spotlight broadcast` | `bot/cogs/youtube.py:1515` | tested |  |
| `/spotlight check` | `bot/cogs/youtube.py:1485` | failed | Fails after a long name was added |
| `/spotlight list` | `bot/cogs/youtube.py:1625` | failed | Fails after a long name was added |
| `/spotlight remove` | `bot/cogs/youtube.py:1708` | failed | Text that is too long gives a raw error |
| `/squad` | `bot/cogs/utility.py:845` | failed | Discord failure leaves the form unanswered |
| `/stage` | `bot/cogs/utility.py:857` | failed | Text that is too long gives a raw error |
| `/starboard-setup` | `bot/cogs/starboard.py:163` | tested |  |
| `/start` | `bot/cogs/admin.py:1571` | failed | After a choice, Cancel no longer answers |
| `/stats` | `bot/cogs/stats.py:432` | tested |  |
| `/stop` | `bot/cogs/admin.py:1464` | failed | After a choice, Cancel no longer answers |
| `/streak check` | `bot/cogs/streaks.py:199` | tested |  |
| `/streak leaderboard` | `bot/cogs/streaks.py:249` | tested |  |
| `/suggest` | `bot/cogs/utility.py:493` | failed | Always fails (`CHANNEL_SUGGESTIONS` is not defined) |
| `/tempban` | `bot/cogs/moderation.py:1617` | failed | Always fails like `/ban`; no rank or self check |
| `/ticket` | `bot/cogs/tickets.py:299` | failed | Twice at once opens two tickets |
| `/timeout` | `bot/cogs/moderation.py:634` | failed | Negative or over 28 days: success or DM shown, nothing done; huge number fails |
| `/topic` | `bot/cogs/interactions.py:166` | tested |  |
| `/trivia play` | `bot/cogs/trivia.py:30` | tested |  |
| `/trivia score` | `bot/cogs/trivia.py:110` | tested |  |
| `/tts` | `bot/cogs/tts.py:714` | tested | Refusals and panels only; real voice and song search need the internet |
| `/unban` | `bot/cogs/moderation.py:1054` | tested |  |
| `/unlock` | `bot/cogs/admin.py:1028` | failed | Text that is too long gives a raw error |
| `/unlockdown` | `bot/cogs/server_tools.py:117` | failed | Opens read-only channels for everyone; one refused channel stops it halfway |
| `/unshadowmute` | `bot/cogs/automod.py:531` | failed | No staff check in the code |
| `/untimeout` | `bot/cogs/moderation.py:761` | failed | Text that is too long gives a raw error |
| `/verify-stats` | `bot/cogs/verification.py:238` | tested |  |
| `/warn` | `bot/cogs/moderation.py:431` | failed | Text that is too long gives a raw error; no rank check; auto-ban at 10 strikes fails |
| `/warnings` | `bot/cogs/moderation.py:530` | tested |  |
| `/wishlist` | `bot/cogs/setups.py:1501` | tested |  |
| `/wordfilter add` | `bot/cogs/wordfilter.py:140` | failed | Text that is too long gives a raw error |
| `/wordfilter exempt` | `bot/cogs/wordfilter.py:222` | tested |  |
| `/wordfilter list` | `bot/cogs/wordfilter.py:204` | tested |  |
| `/wordfilter remove` | `bot/cogs/wordfilter.py:177` | failed | Text that is too long gives a raw error |
| `/xp channelmultiplier` | `bot/cogs/leveling.py:1068` | tested |  |
| `/xp give` | `bot/cogs/leveling.py:901` | failed | Huge number fails on PostgreSQL |
| `/xp globalmultiplier` | `bot/cogs/leveling.py:1043` | failed | Huge number fails |
| `/xp ignore` | `bot/cogs/leveling.py:1093` | tested |  |
| `/xp ignorelist` | `bot/cogs/leveling.py:1116` | tested |  |
| `/xp reset` | `bot/cogs/leveling.py:999` | tested |  |
| `/xp setlevel` | `bot/cogs/leveling.py:951` | tested |  |
| `/xp status` | `bot/cogs/leveling.py:1137` | tested |  |
| `/xp syncall` | `bot/cogs/leveling.py:1162` | tested |  |

### Buttons and menus (49)

| View | Where | Buttons | Status | Notes |
|---|---|---|---|---|
| `AnnouncementRoleSelect` | `bot/cogs/admin.py:321` | made in code | tested |  |
| `AnnouncementSetupView` | `bot/cogs/admin.py:352` | made in code | tested |  |
| `GodfatherApprovalButtonView` | `bot/cogs/admin.py:836` | Approve Elevation, Deny Request | tested |  |
| `SoleGodfatherConfirmView` | `bot/cogs/admin.py:855` | Confirm & Grant . Role, Cancel | tested |  |
| `ConfirmResetView` | `bot/cogs/admin.py:1314` | Yes, Reset Server, Cancel | tested |  |
| `StopPlatformSelect` | `bot/cogs/admin.py:1479` | made in code | tested |  |
| `StopPlatformView` | `bot/cogs/admin.py:1534` | Cancel | failed | Cancel stays but does not answer after a choice |
| `StartPlatformSelect` | `bot/cogs/admin.py:1585` | made in code | tested |  |
| `StartPlatformView` | `bot/cogs/admin.py:1636` | Cancel | failed | Cancel stays but does not answer after a choice |
| `ChannelDirectoryDropdown` | `bot/cogs/channel_guide.py:974` | made in code | not testable | Only in the unused ChannelDirectoryView |
| `ChannelDirectoryView` | `bot/cogs/channel_guide.py:1018` | made in code | not testable | Never used by the bot |
| `_GiveawayButtons` | `bot/cogs/giveaway.py:383` | made in code | tested |  |
| `GiveawaySetupView` | `bot/cogs/giveaway.py:528` | made in code | tested |  |
| `RankCardThemeSelect` | `bot/cogs/leveling.py:166` | made in code | failed | No answer when the database is down |
| `RankCardStyleSelect` | `bot/cogs/leveling.py:224` | made in code | failed | No answer when the database is down |
| `RankCardCustomizerView` | `bot/cogs/leveling.py:267` | made in code | tested |  |
| `FranklinRecordsControlView` | `bot/cogs/music.py:33` | Pause / Resume, Skip, Loop Track, Queue, Stop, Leave | not testable | Needs a voice connection; not registered again after a restart (read) |
| `EstateNewsRoleSelect` | `bot/cogs/news.py:177` | made in code | tested |  |
| `EstateNewsSetupView` | `bot/cogs/news.py:208` | made in code | tested |  |
| `RankButton` | `bot/cogs/roles.py:548` | made in code | tested |  |
| `ClearRankButton` | `bot/cogs/roles.py:600` | made in code | tested |  |
| `GameRankClaimView` | `bot/cogs/roles.py:647` | made in code | tested |  |
| `RoleButton` | `bot/cogs/roles.py:335` | made in code | tested |  |
| `ExclusiveRoleButton` | `bot/cogs/roles.py:453` | made in code | tested |  |
| `GenderRoleButton` | `bot/cogs/roles.py:671` | made in code | tested |  |
| `SetupStarRatingButton` | `bot/cogs/setups.py:226` | made in code | tested |  |
| `SetupRatingSelectorView` | `bot/cogs/setups.py:366` | made in code | not testable | Never used by the bot |
| `SetupActionView` | `bot/cogs/setups.py:374` | Details & Specs | tested |  |
| `SetupRatingButton` | `bot/cogs/setups.py:505` | made in code | tested |  |
| `SetupRatingView` | `bot/cogs/setups.py:520` | made in code | tested |  |
| `SetupAdviceSolvedView` | `bot/cogs/setups.py:529` | Mark as Solved | tested |  |
| `GearCardActionView` | `bot/cogs/setups.py:588` | Recommend, Want This, Details, Discussion | tested |  |
| `WishlistRemoveSelect` | `bot/cogs/setups.py:914` | made in code | tested |  |
| `WishlistRemoveView` | `bot/cogs/setups.py:983` | made in code | tested |  |
| `GearPreviewView` | `bot/cogs/setups.py:1083` | Publish to Store, Edit Form, Cancel | tested |  |
| `OperationsCenterView` | `bot/cogs/stats.py:253` | 🔄 Refresh, 🎛 Audio, 🛡 Failover, 📊 Details | failed | Dead after a restart until the #bot-status card is refreshed; any member can press Refresh |
| `OpenTicketButton` | `bot/cogs/tickets.py:147` | Open a Ticket | tested |  |
| `TicketControlView` | `bot/cogs/tickets.py:161` | Claim Ticket, Close Ticket | tested |  |
| `_TTSOwnedView` | `bot/cogs/tts.py:151` | made in code | tested |  |
| `TTSLanguageSelect` | `bot/cogs/tts.py:173` | made in code | tested |  |
| `TTSRegionSelect` | `bot/cogs/tts.py:217` | made in code | tested |  |
| `TTSLanguageView` | `bot/cogs/tts.py:251` | Back | tested |  |
| `TTSControlView` | `bot/cogs/tts.py:271` | Language, Leave | tested |  |
| `SquadSetupView` | `bot/cogs/utility.py:299` | made in code | tested |  |
| `JoinSquadView` | `bot/cogs/utility.py:166` | Join Squad | failed | Dead after a restart (read, not run) |
| `HeistCrewView` | `bot/cogs/utility.py:933` | Join Crew 💰 | failed | Dead after a restart (read, not run) |
| `VerifyButton` | `bot/cogs/verification.py:53` | I have read the rules — Verify Me | tested |  |
| `WelcomeEntranceView` | `bot/cogs/welcome.py:67` | Verify, My Status, Explore Estate | failed | My Status and Explore Estate always fail (`datetime` is not imported) |
| `RadioControlView` | `bot/radio/manager.py:40` | Pause / Resume, Skip, Loop Track, Queue, Stop | not testable | Needs a voice connection; not registered again after a restart (read) |

### Modals (5)

| Modal | Where | Status | Notes |
|---|---|---|---|
| `PublishAnnouncementFormModal` | `bot/cogs/admin.py:261` | failed | Longest allowed title is refused |
| `LaunchGiveawayFormModal` | `bot/cogs/giveaway.py:453` | failed | Picture that is not a link stops the launch |
| `CreateEstateNewsModal` | `bot/cogs/news.py:119` | tested |  |
| `SubmitGearModal` | `bot/cogs/setups.py:991` | tested |  |
| `SquadDetailsModal` | `bot/cogs/utility.py:97` | failed | No answer when Discord fails |

### Event listeners (67)

| Event | Where | Status | Notes |
|---|---|---|---|
| `on_message` | `bot/cogs/afk.py:47` | tested |  |
| `on_message` | `bot/cogs/automod.py:151` | failed | Deletes normal emoji and Hindi or Persian text |
| `on_message` | `bot/cogs/cases.py:210` | failed | One spam burst gives two warnings |
| `on_message` | `bot/cogs/channel_guard.py:129` | failed | Deletes any message that starts with `-` |
| `on_raw_message_delete` | `bot/cogs/giveaway.py:899` | tested |  |
| `on_ready` | `bot/cogs/giveaway.py:906` | failed | Running giveaways are not restarted if the database is down at start |
| `on_ready` | `bot/cogs/leveling.py:291` | tested |  |
| `on_message` | `bot/cogs/leveling.py:353` | failed | One refused request skips the level role |
| `on_ready` | `bot/cogs/logging.py:118` | tested |  |
| `on_member_update` | `bot/cogs/logging.py:132` | failed | A refused post raises an error |
| `on_guild_role_create` | `bot/cogs/logging.py:177` | tested |  |
| `on_guild_role_delete` | `bot/cogs/logging.py:193` | tested |  |
| `on_guild_role_update` | `bot/cogs/logging.py:207` | tested |  |
| `on_voice_state_update` | `bot/cogs/logging.py:235` | tested |  |
| `on_invite_create` | `bot/cogs/logging.py:327` | tested |  |
| `on_invite_delete` | `bot/cogs/logging.py:352` | tested |  |
| `on_member_join` | `bot/cogs/logging.py:369` | tested |  |
| `on_message_delete` | `bot/cogs/moderation.py:1211` | tested |  |
| `on_message_edit` | `bot/cogs/moderation.py:1231` | tested |  |
| `on_member_join` | `bot/cogs/moderation.py:1252` | failed | A refused role or post skips the rest |
| `on_member_remove` | `bot/cogs/moderation.py:1282` | tested |  |
| `on_member_ban` | `bot/cogs/moderation.py:1487` | tested |  |
| `on_member_unban` | `bot/cogs/moderation.py:1555` | tested |  |
| `on_message` | `bot/cogs/moderation.py:1765` | failed | One spam burst gives two warnings |
| `on_voice_state_update` | `bot/cogs/music.py:1089` | tested | No voice connection in the test |
| `on_message` | `bot/cogs/music.py:1108` | tested |  |
| `on_ready` | `bot/cogs/news.py:412` | tested |  |
| `on_message` | `bot/cogs/news.py:1168` | tested |  |
| `on_ready` | `bot/cogs/roles.py:869` | tested |  |
| `on_member_join` | `bot/cogs/server_tools.py:267` | failed | Raid protection does not ban, misses raiders and listens to other servers |
| `on_ready` | `bot/cogs/setups.py:1197` | tested |  |
| `on_message` | `bot/cogs/setups.py:1541` | failed | One refused request skips the rest |
| `on_raw_reaction_add` | `bot/cogs/starboard.py:35` | failed | Posts the same message again after a restart |
| `on_raw_reaction_remove` | `bot/cogs/starboard.py:111` | tested |  |
| `on_ready` | `bot/cogs/streaks.py:55` | tested |  |
| `on_message` | `bot/cogs/streaks.py:121` | tested |  |
| `on_ready` | `bot/cogs/tickets.py:246` | tested |  |
| `on_raw_thread_delete` | `bot/cogs/tickets.py:282` | tested |  |
| `on_raw_thread_update` | `bot/cogs/tickets.py:287` | tested |  |
| `on_ready` | `bot/cogs/tts.py:390` | tested |  |
| `on_message` | `bot/cogs/tts.py:550` | tested |  |
| `on_voice_state_update` | `bot/cogs/tts.py:596` | failed | Moving leaves two reading tasks |
| `on_raw_message_delete` | `bot/cogs/utility.py:483` | tested |  |
| `on_raw_bulk_message_delete` | `bot/cogs/utility.py:487` | tested |  |
| `on_ready` | `bot/cogs/verification.py:180` | tested |  |
| `on_member_join` | `bot/cogs/verification.py:184` | failed | One refused request skips the rest |
| `on_ready` | `bot/cogs/welcome.py:276` | tested |  |
| `on_member_join` | `bot/cogs/welcome.py:284` | failed | One refused request skips the rest |
| `on_ready` | `bot/cogs/wordfilter.py:40` | failed | Filter stays empty if the database is down at start |
| `on_message` | `bot/cogs/wordfilter.py:107` | tested |  |
| `on_message_edit` | `bot/cogs/wordfilter.py:120` | tested |  |
| `on_ready` | `bot/cogs/youtube.py:691` | tested |  |
| `on_voice_state_update` | `bot/cogs/youtube.py:1275` | tested |  |
| `on_ready` | `bot/main.py:546` | not testable | Needs a real login (the start order is covered by test_full_start) |
| `on_disconnect` | `bot/main.py:746` | tested |  |
| `on_resumed` | `bot/main.py:753` | tested |  |
| `on_member_join` | `bot/main.py:761` | tested |  |
| `on_member_remove` | `bot/main.py:765` | tested |  |
| `on_guild_join` | `bot/main.py:769` | tested |  |
| `on_application_command` | `bot/main.py:773` | tested |  |
| `on_application_command_completion` | `bot/main.py:787` | tested |  |
| `on_command` | `bot/main.py:793` | tested |  |
| `on_command_completion` | `bot/main.py:799` | tested |  |
| `on_command_error` | `bot/main.py:803` | tested |  |
| `on_application_command_error` | `bot/main.py:808` | tested |  |
| `on_ready` | `bot/radio/manager.py:164` | not testable | Needs a real radio bot login |
| `on_voice_state_update` | `bot/radio/manager.py:353` | not testable | Needs a real radio bot login |

### Timers (repeating tasks) (15)

| Timer | Where | Runs | Status | Notes |
|---|---|---|---|---|
| `temp_ban_checker` | `bot/cogs/automod.py:84` | `tasks.loop(seconds=60)` | tested |  |
| `birthday_check` | `bot/cogs/birthday.py:31` | `tasks.loop(time=time(8, tzinfo=timezone.utc))` | failed | Stops for good after one failure |
| `daily_festival_loop` | `bot/cogs/festivals.py:418` | `tasks.loop(minutes=30)` | tested |  |
| `weekly_leaderboard` | `bot/cogs/leveling.py:297` | `tasks.loop(hours=24)` | failed | Posts only if Franklin was started in the 12:00 UTC hour |
| `census_topic_loop` | `bot/cogs/moderation.py:402` | `tasks.loop(minutes=15)` | tested |  |
| `deafen_watchdog` | `bot/cogs/music.py:620` | `tasks.loop(seconds=15)` | not testable | Needs a voice connection |
| `news_poll_loop` | `bot/cogs/news.py:814` | `tasks.loop(minutes=30)` | tested | Its web lookups were blocked in the test |
| `live_status_updater` | `bot/cogs/stats.py:713` | `tasks.loop(seconds=30)` | tested |  |
| `expire_squads` | `bot/cogs/utility.py:473` | `tasks.loop(minutes=15)` | tested |  |
| `voice_xp_loop` | `bot/cogs/xp_events.py:66` | `tasks.loop(minutes=VOICE_XP_INTERVAL)` | failed | Stops for good after one database error; gives no level or role |
| `decay_loop` | `bot/cogs/xp_events.py:118` | `tasks.loop(hours=24)` | failed | Runs only if Franklin was started in the 03:00 UTC hour |
| `youtube_poll` | `bot/cogs/youtube.py:962` | `tasks.loop(minutes=POLL_INTERVAL)` | tested | Its web lookups were blocked in the test |
| `spotlight_updater` | `bot/cogs/youtube.py:974` | `tasks.loop(minutes=30)` | tested |  |
| `broadcast_vc_scanner` | `bot/cogs/youtube.py:1222` | `tasks.loop(seconds=15)` | tested | Its web lookups were blocked in the test |
| `voice_watchdog` | `bot/radio/manager.py:369` | `tasks.loop(seconds=20)` | not testable | Needs a voice connection |

### One-off background tasks (27)

| Where | Code | Status | Notes |
|---|---|---|---|
| `bot/cogs/admin.py:595` | `asyncio.create_task(self._handle_timeout(seconds))` | tested |  |
| `bot/cogs/announcements.py:92` | `self.bot.loop.create_task(self._fire_announcement(target, embed, ping_` | failed | Lost after a restart |
| `bot/cogs/giveaway.py:942` | `self.bot.loop.create_task(self._end_giveaway(channel.get_partial_messa` | tested |  |
| `bot/cogs/giveaway.py:787` | `self.cog.bot.loop.create_task(self.cog._end_giveaway(msg, self.config_` | tested |  |
| `bot/cogs/moderation.py:1697` | `self.bot.loop.create_task(self._schedule_unban(ctx.guild, member.id, d` | tested |  |
| `bot/cogs/moderation.py:1474` | `asyncio.create_task(send_farewell_dm(member, guild, self.bot))` | tested |  |
| `bot/cogs/music.py:235` | `asyncio.create_task(_idle_countdown())` | tested |  |
| `bot/cogs/music.py:413` | `asyncio.create_task(self._player_worker())` | tested |  |
| `bot/cogs/news.py:415` | `self.bot.loop.create_task(self._seed_news_feeds())` | not testable | Needs the internet or a real login; read only |
| `bot/cogs/news.py:416` | `self.bot.loop.create_task(self._catchup_all_raw_channels())` | not testable | Needs the internet or a real login; read only |
| `bot/cogs/tts.py:336` | `asyncio.create_task(self._generate(text, voice, slots))` | tested |  |
| `bot/cogs/tts.py:802` | `asyncio.create_task(self._queue_worker(guild_id))` | failed | See on_voice_state_update |
| `bot/cogs/tts.py:860` | `asyncio.create_task(self._queue_worker(guild_id))` | failed | See on_voice_state_update |
| `bot/cogs/utility.py:666` | `self.bot.loop.create_task(self._send_reminder(ctx.author, delta, messa` | failed | Lost after a restart |
| `bot/cogs/youtube.py:693` | `self.bot.loop.create_task(self._seed_feeds())` | not testable | Needs the internet or a real login; read only |
| `bot/cogs/youtube.py:694` | `self.bot.loop.create_task(self._cleanup_stale_broadcast_alerts())` | not testable | Needs the internet or a real login; read only |
| `bot/main.py:1488` | `asyncio.create_task(asyncio.to_thread(_probe_udp))` | not testable | Needs the internet or a real login; read only |
| `bot/main.py:1764` | `asyncio.create_task(_launch_radio_network())` | not testable | Needs the internet or a real login; read only |
| `bot/main.py:1767` | `asyncio.create_task(failover.start_heartbeat_loop(bot, radio_bots))` | tested |  |
| `bot/main.py:744` | `asyncio.create_task(_finish_boot())` | tested |  |
| `bot/main.py:1286` | `asyncio.create_task(self._start())` | not testable | Needs the internet or a real login; read only |
| `bot/main.py:1240` | `asyncio.create_task(_self_keepalive())` | not testable | Needs the internet or a real login; read only |
| `bot/main.py:1807` | `asyncio.ensure_future(vc.disconnect(force=True))` | not testable | Needs the internet or a real login; read only |
| `bot/main.py:1762` | `asyncio.create_task(_run_radio(r_bot, (idx + 1) * 5.0))` | not testable | Needs the internet or a real login; read only |
| `bot/main.py:1810` | `asyncio.ensure_future(vc.disconnect(force=True))` | not testable | Needs the internet or a real login; read only |
| `bot/radio/audio.py:572` | `asyncio.create_task(refresh_song_stream(queue[0]))` | tested |  |
| `bot/radio/manager.py:178` | `asyncio.create_task(self._player_worker())` | tested |  |

### Web routes (21)

| Route | Who | Status | Notes |
|---|---|---|---|
| `/` | everyone | tested |  |
| `/health` | everyone | tested |  |
| `/ping` | everyone | tested |  |
| `/about` | everyone | tested |  |
| `/signin` | everyone | tested |  |
| `/commands.json` | everyone | tested |  |
| `/css/*, /js/*, /assets/*` | everyone | tested |  |
| `/staff` | staff | tested |  |
| `/staff/login` | everyone | tested |  |
| `/staff/callback` | everyone | tested |  |
| `POST /staff/logout` | everyone | tested |  |
| `/logs` | staff | tested |  |
| `/api/me` | staff | tested |  |
| `/api/public` | everyone | tested |  |
| `/api/overview` | staff | tested |  |
| `/api/moderation` | staff | tested |  |
| `/api/members` | staff | tested |  |
| `/api/community` | staff | tested |  |
| `/api/franklin` | staff | tested |  |
| `/api/members/search` | staff | tested |  |
| `/api/members/{id}/case` | staff | tested |  |

### Pages and browser scripts (10)

| File | Status | Notes |
|---|---|---|
| `web/frontend/about.html` | tested |  |
| `web/frontend/signin.html` | tested |  |
| `web/backend/pages/staff.html` | tested |  |
| `web/frontend/js/api.js` | tested |  |
| `web/frontend/js/public.js` | failed | An impossibly large squad size breaks the squad panel (the bot always sends 4) |
| `web/frontend/js/signin.js` | tested |  |
| `web/frontend/js/staff.js` | tested |  |
| `web/frontend/js/ui.js` | tested |  |
| `web/frontend/css/style.css` | tested |  |
| `web/frontend/vercel.json` | not testable | Checked as a file; Vercel itself was not used |

### Scripts and entry points (7)

| File | Status | Notes |
|---|---|---|
| `main.py` | tested |  |
| `bot/main.py` | tested | With a fake login only |
| `run_local.py` | tested | With a fake login only |
| `run_local.bat` | tested | Run earlier with a blank token |
| `bot/database/migrate_db.py` | tested | SQLite to PostgreSQL and back, 143 rows, nothing lost |
| `bot/utils/command_indexer.py` | failed | Marks 17 staff commands, such as `/timeout`, as open to everyone |
| `bot/utils/reboot_cleaner.py` | failed | Never ends when Discord refuses to delete a message |

## Phase 2: test results

### Existing tests, before any change

All 12 test files passed: `test_full_start` (9 tests), `test_stop` (9), `test_music_player`, `test_console_format` (7), `test_local_mode` (8), `test_playlists`, `test_records` (17), `test_tts`, `test_voice_transport`, `test_web_auth` (20), `test_web_data` (16), `test_web_visits` (2).

### What was run

| Part | Script | What it did |
|---|---|---|
| Commands | `tests/audit/commands.py` | All 117 commands in 11 ways each: valid, only required options, no role, the Lawyer, the owner, very long text, odd values, blank, Discord refusing (403), Discord failing (500) and database down. About 1,290 runs on SQLite and again on PostgreSQL |
| Buttons, menus and forms | `tests/audit/buttons.py` | 115 presses of 44 controls, as staff, as another member, and with Discord or the database down |
| Listeners and timers | `tests/audit/events.py` | Every cog listener and timer in 4 ways, on SQLite and PostgreSQL |
| Situations | `tests/audit/scenarios.py` | 23 situations, such as a raid, the strike ladder, a restart, tickets, birthdays and rerolls |
| Two hosts | `tests/audit/hosts.py` | Start, standby, takeover, return, `/stop` and wrong clocks, on PostgreSQL |
| `main.py` | `tests/audit/main_py.py` | Its own events, every error reply, and the channel rules for all 117 commands in 11 channels |
| Scripts | `tests/audit/scripts.py` | The channel cleaner, the command index and the database copier |
| Website server | `tests/audit/backend.py` | Every route signed out, without a role, as staff, with Discord disconnected and with the database down; bad input, wrong methods and 150 requests at once |
| Pages | `tests/audit/browser.mjs` | 119 visits in a headless Chrome: 3 pages, 4 screen sizes and 12 kinds of data or failure, plus every link |

### What worked

- **Website server:** no failures. Every route gave the right answer in every state. The 16 data tests also pass on PostgreSQL. Sign-in, sign-out, cookies and limits pass (`test_web_auth`).
- **Local bypass:** it is a constant in `web/backend/auth.py` that only `run_local.py` changes. No environment variable or `.env` line can turn it on (`test_local_mode`).
- **Pages:** no broken links, nothing wider than the screen, no missing names on buttons, and a "Try again" button after every failure. Text such as `<script>` is always shown as text.
- **Pings:** no command, button or form could be made to ping everyone.
- **Failover:** standby, takeover (13 seconds), return and release (4 seconds) work.
- **Channel rules and error replies:** work as written, and never show the error text to the member.
- **Database copier:** 143 rows from SQLite to PostgreSQL and back, identical.

### What could not be tested

- **Discord itself:** the fake server copies Discord's documented limits, but it is not Discord.
- **Voice:** joining a channel, playing sound, the music bots' own logins and their buttons.
- **The internet:** YouTube, news, streams, song search, Gemini and real TTS voices. Only their failure paths ran.
- **The hosts:** HomeDroid, the Cloudflare tunnel and Vercel.
- **The live database:** never opened, so problems in its existing data are unknown.

The failures are marked in the tables above and explained in Phase 3.
