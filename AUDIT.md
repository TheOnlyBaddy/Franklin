# Audit

All five phases are done. `ERROR_CODES.md` lists the error codes from Phase 5.

There are 73 findings: 71 from Phase 3 and 2 more found while fixing. Of the 65 confirmed ones, 64 are fixed and 1 (F51) waits for a decision. The other 8 are only suspected and were not changed.

**This is not a promise that no errors are left.** See "What could not be tested".

**How it is tested.** The real bot code, all its cogs and the real py-cord library run against a fake Discord that enforces Discord's own limits, with a temporary SQLite database. The network is blocked except for this PC. `.env`, Discord and the live database were never opened. The harness is in `tests/audit/`.



## Phase 1: inventory

Every part of the project that can be run, with its test status in Phase 2, before the fixes. Line numbers are those of commit `8cc5a9f`.

`scratch/` is ignored by Git and is not part of the project, so it is not listed.

| Kind | failed | not testable | tested |
|---|---|---|---|
| commands | 53 | 0 | 64 |
| views | 10 | 5 | 34 |
| modals | 3 | 0 | 2 |
| listeners | 15 | 3 | 49 |
| loops | 5 | 2 | 8 |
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
| `/music` | `bot/cogs/music.py:940` | failed | Text that is too long gives a raw error; real voice and song search need the internet |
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
| `/trivia play` | `bot/cogs/trivia.py:30` | failed | Channel stays locked when the question service gives no question |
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
| `/wishlist` | `bot/cogs/setups.py:1501` | failed | A long list fails |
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
| `SetupAdviceSolvedView` | `bot/cogs/setups.py:529` | Mark as Solved | failed | The member who asked is refused |
| `GearCardActionView` | `bot/cogs/setups.py:588` | Recommend, Want This, Details, Discussion | tested |  |
| `WishlistRemoveSelect` | `bot/cogs/setups.py:914` | made in code | tested |  |
| `WishlistRemoveView` | `bot/cogs/setups.py:983` | made in code | tested |  |
| `GearPreviewView` | `bot/cogs/setups.py:1083` | Publish to Store, Edit Form, Cancel | failed | Cancel does not cancel; Publish twice posts twice |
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
| `news_poll_loop` | `bot/cogs/news.py:814` | `tasks.loop(minutes=30)` | failed | Never started |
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
| `bot/utils/command_indexer.py` | failed | Marks 18 staff commands, such as `/timeout`, as open to everyone |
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
| Situations | `tests/audit/scenarios.py` | 30 situations, such as a raid, the strike ladder, a restart, tickets, birthdays and rerolls |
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

## Phase 3: findings

The last column says what happened to each finding in Phase 4. Tests are in `tests/test_fixes.py`. **Suspected** means it was only seen while reading. Line numbers are those of commit `76d7878`, before the fixes.

Run a test with `python -m <name>`, for example `python -m tests.audit.scenarios raid`.

### Critical

| No. | Where | What goes wrong | How to reproduce | Result |
|---|---|---|---|---|
| F01 | bot/cogs/moderation.py:353, 1008, 1672; server_tools.py:304, 374 | **No ban works.** `/ban`, `/tempban`, the ban at strike 10, the raid ban and the new-account ban all fail, because the installed py-cord (2.8.1, the version `requirements.txt` asks for) no longer accepts `delete_message_days`. The member has already been told they are banned, and raid reports say "Enforced BAN" | `tests.audit.scenarios raid strikes` | Fixed (`test_f01_ban_commands_ban`, `test_f01_strike_ten_bans`, `test_f01_young_account_is_banned`, `test_f01_staff_are_told_when_a_removal_fails`) |
| F02 | bot/cogs/server_tools.py:335-374 | **A raid is only partly stopped.** After the first raiders trigger the lockdown, later ones are ignored: with KICK, 5 of 12 were removed | `tests.audit.scenarios raid_kick` | Fixed (`test_f02_every_raider_is_removed`, `test_f02_someone_who_joins_after_the_raid_is_safe`) |
| F03 | bot/cogs/server_tools.py:37, 335-353 | **Another server can switch off raid protection.** 12 people joining any other server Franklin is in sets the same lockdown flag, and your server is then unprotected until `/unlockdown` or a restart | `tests.audit.scenarios other_server` | Fixed (`test_f03_another_server_does_not_switch_protection_off`) |

### High

| No. | Where | What goes wrong | How to reproduce | Result |
|---|---|---|---|---|
| F04 | bot/utils/reboot_cleaner.py:65 | **`/reset` can run for ever.** If Discord refuses to delete a message, the cleaning loop never ends and keeps sending requests | `tests.audit.scripts` (channel cleaner) | Fixed (`test_f04_cleaning_a_channel_ends_when_discord_refuses`) |
| F05 | bot/cogs/admin.py:1737, 1766 | `/elevate` always fails when there is more than one Godfather: `time` is never imported | `tests.audit.commands` | Fixed (`test_f05_elevate_with_two_godfathers`) |
| F06 | bot/cogs/utility.py:508 | `/suggest` always fails: `CHANNEL_SUGGESTIONS` doesn't exist | `tests.audit.commands` | Fixed (`test_f06_suggest_is_posted_and_saved`) |
| F07 | bot/cogs/welcome.py:133, 215, 264 | The welcome card's "My Status" and "Explore Estate" buttons always fail: `datetime` is never imported | `tests.audit.scenarios buttons_after_restart` | Fixed (`test_f07_welcome_card_buttons_answer`) |
| F08 | bot/cogs/xp_events.py:66-108 | One database error stops voice XP for good, until Franklin restarts | `tests.audit.scenarios timers_survive` | Fixed (`test_f08_voice_xp_goes_on_after_a_database_error`) |
| F09 | bot/cogs/birthday.py:31-82 | One failed post or database error stops birthday messages for good, and the other birthdays that day are lost | `tests.audit.scenarios birthdays` | Fixed (`test_f09_one_failed_birthday_does_not_stop_the_others`, `test_f09_birthdays_survive_a_database_error`) |
| F10 | bot/cogs/utility.py:666-679; announcements.py:92-116 | Reminders and scheduled announcements are only kept in memory. After a restart they never arrive | `tests.audit.scenarios after_restart` | Fixed (`test_f10_a_reminder_arrives_after_a_restart`, `test_f10_an_announcement_arrives_after_a_restart`, `test_f10_timed_messages_try_again_only_when_it_can_help`, `test_f10_very_old_ones_are_dropped`, `test_f10_scheduled_list_after_a_restart`) |
| F11 | bot/cogs/leveling.py:296-301 | The weekly leaderboard only posts if Franklin was started between 12:00 and 12:59 UTC | `tests.audit.scenarios weekly` | Fixed (`test_f11_f12_daily_timers_run_at_their_hour`, `test_f11_leaderboard_is_posted_on_sunday_only`, `test_f11_f12_daily_timers_survive_a_database_error`) |
| F12 | bot/cogs/xp_events.py:118-127 | XP decay only runs if Franklin was started between 03:00 and 03:59 UTC | `tests.audit.scenarios weekly` | Fixed (`test_f11_f12_daily_timers_run_at_their_hour`, `test_f11_f12_daily_timers_survive_a_database_error`) |
| F13 | bot/cogs/automod.py:29, 280 | The zalgo filter deletes normal messages: keycap, family, burning-heart and rainbow-flag emoji, and some Hindi and Persian text | `tests.audit.scenarios zalgo` | Fixed (`test_f13_f14_normal_messages_stay`, `test_f13_real_zalgo_and_hidden_text_are_removed`) |
| F14 | bot/cogs/channel_guard.py:12-24 | Any message that starts with `-`, such as a list, is deleted outside the Pokémon channel | `tests.audit.scenarios zalgo` | Fixed (`test_f13_f14_normal_messages_stay`, `test_f14_other_bots_commands_are_still_guarded`) |
| F15 | bot/cogs/server_tools.py:137 | `/unlockdown` lets members write in channels that were read-only before `/lockdown` | `tests.audit.scenarios unlockdown` | Fixed (`test_f15_unlockdown_keeps_read_only_channels_read_only`) |
| F16 | bot/cogs/moderation.py:431-470; admin.py:1105; moderation.py:1617 | A Soldier can `/warn` and `/setnick` the Godfather. `/tempban` has no rank or self check at all | `tests.audit.scenarios rank_order` | Fixed (`test_f16_nobody_punishes_a_higher_rank`, `test_f16_tempban_not_on_yourself`, `test_f16_lower_ranks_can_still_be_punished`) |
| F17 | bot/cogs/news.py:889-893 | A mirrored news post is marked as done before it is sent. If Discord fails once, it is never posted | `tests.audit.scenarios news_lost` | Fixed (`test_f17_news_is_posted_after_a_failure`) |
| F18 | bot/cogs/youtube.py:1427-1447 | The same for a creator's new video: it is remembered as posted before it is sent, so one failure loses it | `tests.audit.scenarios video_lost` | Fixed (`test_f18_a_video_is_posted_after_a_failure`) |
| F19 | bot/database/failover.py:100-165 | Two hosts that start at the same moment both become active for about 5 seconds, in 30 of 30 tries, so commands can be answered twice | `tests.audit.hosts` | Fixed (`test_f19_two_hosts_never_lead_together`) |

### Medium

| No. | Where | What goes wrong | How to reproduce | Result |
|---|---|---|---|---|
| F20 | bot/cogs/moderation.py:335-353 | `warn_escalation_enabled = False` does nothing: warnings still time out, kick and ban | `tests.audit.scenarios escalation_switch` | Fixed (`test_f20_escalation_can_be_switched_off`) |
| F21 | bot/cogs/automod.py:454-475 | `/shadowmute` refuses the Lawyer, because the code looks for a role called "Lawyer" and the role is called "The Lawyer" | `tests.audit.scenarios rank_order` | Fixed (`test_f21_the_lawyer_can_shadowmute`) |
| F22 | bot/cogs/leveling.py:330-350, 395; moderation.py:1765-1833 | One burst of spam gives two warnings, so the strike ladder goes up twice as fast | `tests.audit.scenarios spam` | Fixed (`test_f22_one_burst_of_spam_is_one_warning`) |
| F23 | bot/cogs/xp_events.py:77-108 | Voice XP never changes the level or gives a rank role: 5,000 XP is saved as level 0 until the member writes a message | `tests.audit.scenarios voice_level` | Fixed (`test_f23_voice_xp_gives_the_level`) |
| F24 | bot/cogs/trivia.py:40-55 | If the question service answers without a question, `/trivia play` fails and that channel stays locked until a restart | `tests.audit.scenarios trivia_stuck` | Fixed (`test_f24_trivia_frees_the_channel`) |
| F25 | bot/cogs/setups.py:546 | The member who asked for setup advice can't mark it as solved, only staff can: the check looks at who opened the thread, and that is always Franklin | `tests.audit.scenarios advice_solved` | Fixed (`test_f25_the_member_who_asked_can_mark_it_solved`) |
| F26 | bot/cogs/setups.py:890-911 | `/wishlist` fails when the list is long (20 items with long names and links) | `tests.audit.scenarios wishlist_long` | Fixed (`test_f26_a_long_wishlist_is_shown`) |
| F27 | bot/cogs/setups.py:1083-1186 | In the `/gear` preview, Cancel doesn't cancel, and pressing Publish twice posts the product twice | `tests.audit.scenarios gear_publish_twice` | Fixed (`test_f27_gear_is_posted_once_and_not_after_cancel`) |
| F28 | bot/cogs/music.py:390-396 | `/music` with a very long song text fails instead of saying that it is too long. `/play` in `radio/manager.py` has the same line, but wasn't reached in the test | `tests.audit.scenarios long_song` | Fixed (`test_f28_a_very_long_song_is_answered`) |
| F29 | bot/cogs/setups.py:900; cases.py:177, 189, 200; tickets.py:117, 220; utils/embeds.py:231 | Dates are shown wrong by the host's time zone: 5.5 hours on a host set to Indian time. Correct on a host set to UTC | `tests.audit.scenarios wishlist_long` | Fixed (`test_f29_dates_are_the_same_in_every_time_zone`, `test_f29_no_time_zone_guess_is_left`) |
| F30 | bot/cogs/channel_guide.py:46-49 | `/guide-post` without options always fails: `YouTube` is never imported | `tests.audit.commands` | Fixed (`test_f30_guide_post_answers`) |
| F31 | bot/cogs/moderation.py:739, 1672; utility.py:608; announcements.py:92 | Odd times are accepted: `-5m` fires at once, `/timeout -1h` says it worked but does nothing, `/timeout 40d` tells the member and then fails, and huge numbers fail | `tests.audit.scenarios negative_times` | Fixed (`test_f31_odd_times_are_refused`, `test_f31_normal_times_still_work`) |
| F32 | about 25 commands, for example fun.py:76, utility.py:577, 746, 775, moderation.py:317, 890, admin.py:996, 1114 | Text longer than Discord allows fails with "Something Went Wrong" instead of a clear message. Full list below the tables | `tests.audit.commands` | Fixed (`test_f32_the_longest_text_is_accepted`, `test_f32_every_text_option_has_a_limit`, `test_f32_embed_needs_a_real_picture_address`, `test_f32_a_long_announcement_title_is_posted`, `test_f32_a_picture_that_is_no_web_address_is_explained`) |
| F33 | bot/cogs/youtube.py:1506, 1644, 1698 | `/spotlight add` accepts a name that is too long and saves it first. `/spotlight list` and `check` then fail for everyone until a restart | `tests.audit.commands` | Fixed (`test_f33_spotlight_names_have_a_limit`) |
| F34 | bot/cogs/leveling.py:937, 1056 | `/xp give` and `/xp globalmultiplier` fail with a huge number | `tests.audit.commands` (PostgreSQL) | Fixed (`test_f34_huge_xp_is_refused`) |
| F35 | bot/cogs/starboard.py:32, 75-107 | The starboard only remembers its posts in memory, so a star after a restart posts the message again. The database table for it is never used | `tests.audit.scenarios starboard` | Fixed (`test_f35_starboard_remembers_after_a_restart`) |
| F36 | bot/cogs/tickets.py:60-160 | Pressing the ticket button twice quickly opens two tickets | `tests.audit.scenarios tickets` | Fixed (`test_f36_a_double_press_opens_one_ticket`) |
| F37 | bot/cogs/tickets.py:186-240 | If the transcript can't be posted, the ticket can't be closed | `tests.audit.scenarios ticket_log_fails` | Fixed (`test_f37_a_ticket_closes_without_the_transcript`) |
| F38 | bot/cogs/tickets.py:169, 189 | The server owner can't claim or close tickets without a staff role | `tests.audit.scenarios tickets` | Fixed (`test_f38_the_owner_runs_tickets`) |
| F39 | bot/cogs/giveaway.py:1140 | A reroll can pick the person who just won (6 of 19 times) | `tests.audit.scenarios reroll` | Fixed (`test_f39_f40_reroll_works_after_a_restart_and_picks_someone_else`, `test_f39_reroll_without_other_entrants_says_so`) |
| F40 | bot/cogs/giveaway.py:1000-1030; stats.py:640 | "Reroll Winner" and the buttons on old Operations Center cards stop answering after a restart | `tests.audit.scenarios buttons_after_restart` | Fixed (`test_f39_f40_reroll_works_after_a_restart_and_picks_someone_else`, `test_f40_f58_operations_center_after_a_restart_for_staff_only`) |
| F41 | bot/cogs/birthday.py:39 | A 29 February birthday is only announced in leap years, and `/birthday next` always starts from January | `tests.audit.scenarios birthdays` | Fixed (`test_f41_29_february_is_celebrated_every_year`, `test_f41_next_birthdays_start_from_today`) |
| F42 | bot/cogs/tts.py:802, 860 | Moving Franklin's reading voice to another channel leaves two reading tasks running | `tests.audit.scenarios two_tts_workers` | Fixed (`test_f42_one_reading_task_after_a_move`) |
| F43 | bot/cogs/wordfilter.py on_ready | If the database is down at start, the word filter stays empty until a restart | `tests.audit.events` | Fixed (`test_f43_the_word_filter_loads_when_the_database_is_back`) |
| F44 | about 20 commands and 12 listeners | A refusal by Discord (403), a Discord failure (500) or a database error isn't handled where it happens. Commands show "Something Went Wrong"; listeners drop the event. Full list below the tables | `tests.audit.commands`, `tests.audit.events` | Fixed. Listeners in Phase 4, commands in Phase 5: each failure has its own code and message (`tests/test_error_codes.py`) |
| F45 | bot/cogs/setups.py `_scrape_product_metadata`; radio/audio.py | Members can make the host open any web address through `/gear`, #setup-shopping-list or a song link, including addresses inside the host's own network, and `/gear` shows the page title back | Reading. Not tried | Suspected. Not confirmed, so not changed |
| F46 | bot/cogs/setups.py:1650-1700 | If the discussion thread can't be made for a setup post, the member's message is deleted anyway and the photo is lost | Reading | Suspected. Not confirmed, so not changed |
| F47 | bot/cogs/music.py:952, 1108 | The log contains the text members type into `/music` and the start of some messages, against your rule never to log message contents. The same listener deletes messages of any bot named like "hydra", "groovy" or "pancake" | Reading; the log line is `log.info(f"... {song}")` | Fixed (`test_f47_the_log_never_holds_what_members_write`). Removing the replies of other music bots is written in the code as intended, so that stays |
| F48 | bot/database/failover.py:77-165 | If one host's clock is 20 seconds ahead, the backup takes over from a healthy main host (10 seconds is fine) | `tests.audit.hosts` | Fixed (`test_f48_a_wrong_clock_does_not_take_over`) |
| F49 | bot/cogs/setups.py, giveaway.py:808, news.py:371, tts.py, admin.py:868 | Some replies show the raw error text to the person, for example "Failed to launch giveaway: ..." | `tests.audit.buttons` | Fixed in Phase 5 (`test_replies_never_hold_the_error_text`) |
| F50 | requirements.txt and the installed packages | `pip-audit` lists 65 known security problems in 5 packages: Pillow 12.3.0 (43), aiohttp 3.14.3 (17), certifi (2), python-dotenv 1.0.0 (2) and multidict (1). SQLAlchemy is 2.0.25 on this PC, but `requirements.txt` asks for at least 2.0.36. HomeDroid may have other versions | `pip-audit` | Fixed in `requirements.txt`. All tests pass on the new versions. 1 known problem is left: Pillow CVE-2026-137940 has no fixed version yet. Each host must install the new versions |

### Low

| No. | Where | What goes wrong | How to reproduce | Result |
|---|---|---|---|---|
| F51 | bot/cogs/news.py:809-818 | The 30-minute Minecraft news timer is never started. News still arrives if the raw Minecraft channel is set up | `tests.audit.scenarios news_lost` | **Open: your decision.** Starting the timer could post Minecraft news twice when the raw Minecraft channel is also set up |
| F52 | bot/cogs/news.py:908 | If a news attachment can't be read, the error message itself fails (`att.name` doesn't exist) and the post is lost | Reading, and checked in py-cord | Fixed (`test_f52_news_without_its_attachment_still_arrives`) |
| F53 | bot/cogs/youtube.py:273, 429 | The main live-stream check never works, because `json` is never imported and the error is hidden. The simpler fallback is always used | `ruff` (F821) | Fixed (`test_f53_an_ended_stream_is_not_live`) |
| F54 | bot/cogs/youtube.py:800-835 | The newest video published while Franklin was off is marked as posted at start, so it is never announced | `tests.audit.scenarios video_lost` | Fixed (`test_f54_a_video_from_while_franklin_was_off_is_announced`) |
| F55 | bot/cogs/admin.py:1522, 1532, 1634 | After choosing a host in `/start` or `/stop`, the Cancel button stays visible but no longer answers | `tests.audit.buttons` | Fixed (`test_f55_the_start_and_stop_menus_close`) |
| F56 | bot/cogs/moderation.py `/purge` | `/purge 0` deletes 1 message | `tests.audit.scenarios negative_times` | Fixed (`test_f56_purge_needs_a_number_from_1_to_100`) |
| F57 | bot/cogs/automod.py:531 | `/unshadowmute` has no role check in the code. Only Discord's command permissions protect it | `tests.audit.commands` | Fixed (`test_f57_unshadowmute_checks_the_role`) |
| F58 | bot/cogs/stats.py `/botinfo` | Any member can press Refresh on the Operations Center | `tests.audit.buttons` | Fixed (`test_f40_f58_operations_center_after_a_restart_for_staff_only`) |
| F59 | bot/utils/command_indexer.py | The saved command list marks 18 staff commands as open to everyone. Nothing reads that list | `tests.audit.scripts` | Fixed (`test_f59_the_command_list_knows_the_staff_commands`) |
| F60 | bot/database/migrate_db.py | The database copier empties the destination without asking, and says "complete" when a source table is missing | `tests.audit.scripts` | Fixed (`test_f60_the_database_copier_never_empties_a_used_database`) |
| F61 | web/frontend/js/public.js:160 | An impossibly large squad size breaks the squad panel. Franklin always sends 4 | `tests/audit/browser.mjs` | Fixed (`tests/audit/browser.mjs`) |
| F62 | web/frontend/css/style.css | On phones, very wide 32-letter names make the XP table header tall, and a few links are under 24 px high | `tests/audit/browser.mjs` | Fixed (`tests/audit/browser.mjs`). In the overview lists the whole line can be pressed, so those links were large enough already |
| F63 | bot/utils/cards.py:213; festivals.py:236; tts.py:403, 438, 443; main.py:1171 | Drawing the level-up card and some file access block Franklin for a moment | `ruff` (ASYNC230) and reading | Fixed (`test_f63_drawing_a_card_does_not_block`). The festival banner and the small voice list are still written directly: they are too small to notice |
| F64 | bot/main.py:744, 1240; moderation.py:1474 | Background tasks are started without keeping a reference, so Python may drop them early | `ruff` (RUF006) | Suspected. Not confirmed, so not changed |
| F65 | bot/cogs/logging.py `_check_boost` | A booster picture that isn't a web address stops the boost message | `tests.audit.events` | Suspected. Not confirmed, so not changed |
| F66 | bot/radio/manager.py; music.py `_get_target_station` | A voice channel whose name is only an emoji may be matched to the first radio station | Reading | Suspected. Not confirmed, so not changed |
| F67 | bot/radio/manager.py `_player_worker` | An unexpected error ends a radio station until the next reconnect | Reading | Suspected. Not confirmed, so not changed |
| F68 | bot/cogs/cases.py:164; admin.py:1175; stats.py:548; verification.py:117; embeds.py:149 | These fail if Discord doesn't send a member's join date | Reading | Suspected. Not confirmed, so not changed |
| F69 | bot/cogs/moderation.py, on_member_ban and on_member_remove | A ban made by hand in Discord may be recorded twice | Reading | Suspected. Not confirmed, so not changed |
| F70 | bot/cogs/tickets.py:201 | A ticket's transcript only holds its first 200 messages | Reading | Fixed (`test_f70_the_transcript_is_complete`) |
| F71 | admin.py:393; 7 unused functions and classes | Dead code: `update_view` is defined twice, and `vulture` found seven unused parts, such as `ChannelDirectoryView` | `ruff` (F811), `vulture` | Fixed (`ruff`, `vulture`) |

### Found while fixing

| No. | Where | What goes wrong | Severity | Result |
|---|---|---|---|---|
| F72 | bot/cogs/server_tools.py, `/lock` and `/lockdown` | Locking a channel wiped its other rules for @everyone, so a hidden channel could become visible | High | Fixed (`test_f72_locking_keeps_a_hidden_channel_hidden`) |
| F73 | bot/cogs/automod.py | `/shadowmute` and the automatic timeouts for mention spam and repeated messages never worked: py-cord wants a date there, not a length of time | High | Fixed (`test_f73_shadowmute_really_times_the_member_out`, `test_f73_automod_timeouts_work`) |

### Full lists

**Text that is too long** (each fails with Discord's error 400): `/8ball`, `/afk`, `/dm`, `/embed` (also a picture that isn't a web address), `/festival_preview`, `/heist`, `/kick`, `/lock`, `/lockdown`, `/poll`, `/qna`, `/report`, `/setnick`, `/shadowmute`, `/spotlight add`, `/spotlight remove`, `/stage`, `/unlock`, `/untimeout`, `/warn`, `/wordfilter add`, `/wordfilter remove`. For `/note add` and `/celebrate_festival` the post is lost and only the log says so.

**Refused by Discord (403), not handled:** `/ban`, `/tempban`, `/lockdown`, `/unlockdown`, `/poll`, `/report`, `/slowsuggest`, `/shadowmute`, `/suggest`, `/elevate`, `/spotlight list`, `/spotlight check`.

**Listeners that drop the event** when Discord fails or refuses: welcome.py:304, leveling.py:462 and 489, moderation.py:343, 353 and 1277, logging.py:123, 378 and 428, verification.py:227, cases.py:226, starboard.py:57, setups.py:1694. With the database down: leveling, anti-spam, automod, server tools and the word filter.

### Scanner results

| Tool | Result |
|---|---|
| `python -m compileall` | No errors |
| `ruff` | 679 notes. Real problems: 12 undefined names (all listed above). The rest is mostly broad `except Exception` (344), silent `pass` (101), `utcnow` (64) and unused imports (68) |
| `pyflakes` | The same undefined names |
| `bandit` | 0 high, 6 medium, 122 low. The 6 are checked: fixed SQL text, fixed web addresses, and the host needing to listen on all addresses |
| `pip-audit` | 65 known problems in 5 packages (see the findings) |
| `vulture` | 7 unused functions and classes that are certain |
| `eslint` | 1 unused variable (`duration` in staff.js:6) |

No unawaited coroutine was found. No member text is ever put into SQL directly; only fixed table names are.

## Phase 4: fixes

Every fix has a test that failed on the old code first, except the page, package and dead-code fixes, which were checked with the tool that found them. `tests/test_fixes.py` has 80 tests; 5 of them only guard behaviour that already worked.

### Checks after the fixes

| Check | Before | After |
|---|---|---|
| All 117 commands, 11 ways each | 53 commands failed in some way | None fails with normal, long or odd input, on SQLite and PostgreSQL. With Discord or the database down each failure shows its own code (Phase 5) |
| Buttons, menus and forms | 13 failed | After Phase 5 all give an answer |
| Raid of 12, rule KICK from 5 | 5 removed | 12 removed |
| Two hosts starting at the same moment | both active in 30 of 30 tries | 0 of 30 |
| One host's clock 20 seconds ahead | the backup took over | it stays on standby |
| Pages in a headless Chrome | 2 problems | 120 visits, no problems |
| Test files | 12 pass | 13 pass, on the old and on the new package versions |
| `pip-audit` | 65 known problems | 1, without a fixed version |

### What behaves differently now

- Two new database tables, `locked_channels` and `scheduled_announcements`, are made at the next start.
- Reminders and scheduled announcements arrive up to 30 seconds late, and are dropped when more than a day late.
- `/unlockdown` only opens channels that the new version locked. Use `/unlock` for older ones.
- Spam gives one warning instead of two.
- The Operations Center buttons are for staff only.
- Text options have length limits, and `/purge` takes 1 to 100.
- Starboard posts from before this version aren't in the table, so an old message can be posted once more.
- The database copier refuses a destination that isn't empty, unless `--replace` is given.

## Phase 5: error codes

`bot/utils/error_codes.py` is the only place where codes are defined. It has 74 codes in three groups: `BOT-1xx`, `API-2xx` and `WEB-3xx`. `ERROR_CODES.md` and `web/frontend/js/error_codes.js` are made from it, and a test fails when they are out of date.

- **People see** the code, a plain message and a reference such as `4F7A2C`. The log line has the same code and reference, with the details.
- **Global handlers** cover commands, buttons, forms, events, timers, the music bots, web requests and browser errors.
- **The browser** reports a script error to the new address `POST /api/browser-error`. It is open to everyone, so it accepts only known codes, pages and script names, and at most 20 reports a minute.
- **Every ERROR line in the log** has a code, and so does every warning about an exception.

### Checks

| Check | Result |
|---|---|
| Test files | 14 pass, on the old and on the new package versions. `tests/test_error_codes.py` is new and has 20 tests |
| Commands with Discord or the database failing (`tests/audit/codes.py`) | 348 runs. Every code that was shown is also in the log with the same reference |
| Buttons and forms, the same way | 121 presses. This found a raw error in the `/botinfo` Refresh button, now fixed |
| Pages in Chrome | Server failure, script failure, a wrong answer and no answer each show the right code |
| A real PostgreSQL that is stopped while in use | Gives the "database can't be reached" codes |

### Without a code, on purpose

- Advice about what someone typed, such as "Invalid duration" or "already in the filter", and refusals that a command words itself, such as "Only staff can claim tickets".
- Extra steps that fail after the action itself worked, such as the incident log after `/warn`: the person sees the success, and the log has the code.
- Pages that Vercel can't find: Vercel answers those itself.
