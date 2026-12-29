# 🧪 The Architect Bot — Test & Simulation Commands Manual
### Complete Reference & Diagnostic Verification Guide

This document catalogs all developer test commands, simulation triggers, and diagnostic verification tools for **The Architect Bot**. It provides exact parameter specifications, target systems, expected behaviors, and implementation details in structured table format.

---

## 1. 📋 Master Table of Test & Simulation Commands

The following table documents the dedicated simulation commands designed to test automated background tasks, external webhooks, automated direct messages, and security fail-safes on demand:

| Command | Module / Cog | Access Level | Parameters & Options | What It Simulates / Tests | Production Trigger Equivalent |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `/test-welcome` | [`WelcomeCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/welcome.py) | Staff (`is_staff`) | `member` *(Optional, discord.Member, default: self)* | Simulates a member join event: posts the luxury welcome card to `#grand-entrance` with One Piece Gear 5 GIF and delivers the 3-step onboarding DM with gold gates GIF. | Fires automatically on Discord event `on_member_join`. |
| `/test-farewell` | [`WelcomeCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/welcome.py) | Staff (`is_staff`) | `member` *(Optional, discord.Member, default: self)* | Simulates a voluntary member departure: attempts to dispatch a luxury departure farewell DM containing server invite and formal exit decree. | Fires automatically on Discord event `on_member_remove` (when not kicked/banned). |
| `/test-weekly-leaderboard` | [`LevelingCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/leveling.py) | Staff (`is_staff`) | *None* | Queries the top 10 members by total XP in PostgreSQL and immediately posts the formatted gold-medaled weekly leaderboard embed to `#rank-board`. | Scheduled background task: `@tasks.loop` running every Sunday at 18:00 UTC. |
| `/test-raid` | [`ServerToolsCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/server_tools.py) | Consigliere+ | *None* | Fills the internal recent join deque to threshold (`10 joins / 10s`) and immediately triggers automated server lockdown across public channels, posting alert to `#audit-logs`. | Fires automatically in `on_member_join` when join velocity exceeds `RAID_JOIN_THRESHOLD`. |
| `/test-xp voice` | [`XPEventsCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/xp_events.py) | Staff (`is_staff`) | *None* | Immediately triggers a voice XP reward cycle, granting 10–20 XP (scaled by active channel/server multipliers) to all unmuted, undeafened members in voice lounges. | Scheduled background task: `@tasks.loop(minutes=5)` running continuously. |
| `/test-xp decay` | [`XPEventsCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/xp_events.py) | Staff (`is_staff`) | *None* | Queries all accounts with Level > 5 and > 30 days inactivity, subtracts 5% XP decay, commits to database, and outputs a detailed execution log. | Scheduled background task: `@tasks.loop(hours=24)` running daily at midnight UTC. |
| `/spotlight test` | [`YouTubeCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/youtube.py) | Staff (`is_staff`) | `creator` *(Required, Choice: Manket, KnownasDK, TheOnlyBaddy)* | Bypasses cached video IDs and force-posts the creator's latest YouTube video embed to their dedicated showcase text channel. | Background loop: polls YouTube RSS feeds every 10 minutes. |
| `/spotlight test_broadcast` | [`YouTubeCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/youtube.py) | Staff (`is_staff`) | `creator` *(Required)*<br>`is_live` *(Optional, bool, default: True)* | Simulates a YouTube livestream broadcast alert, posting to `#broadcast-alerts` with `@The Creator` and `@Ping Creators` role pings and live status badges. | Background loop: detects `<entry>` with live streaming metadata in RSS. |
| `/news test` | [`NewsCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/news.py) | Staff (`is_staff`) | `game` *(Required, Choice: GTA, GTA Weekly, Valorant, Minecraft, Free Loot)* | Fetches the latest message from the game's mirror channel, strips emojis, parses components, attaches game role pings, and outputs an ephemeral preview. | Fires automatically via `on_message` mirror listener from upstream announcement feeds. |

---

## 2. 🔍 Staff Diagnostic & Operational Inspection Commands

In addition to test simulation commands, The Architect includes production diagnostic commands that allow staff to inspect system state, force data synchronization, and verify functionality safely:

| Command | Cog Module | Permitted Ranks | Purpose & Diagnostic Output |
| `#bot-status` Dashboard | [`StatsCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/stats.py) | Automated Monitor | Autonomous real-time persistent telemetry dashboard in `#bot-status`. Auto-refreshes every 30s with active node, uptime, monthly hours used, and failover succession projection. |
| `/recommend-gear` / `/gear` | [`SetupsCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/setups.py) | Everyone | `link` *(Optional, string)*<br>`item_name` *(Optional, string)*<br>`thoughts` *(Optional, string)* | Formats and publishes an interactive hardware & gear card with high-res product photo, store link, and interactive `[Recommend]` / `[Want This]` buttons into `#setup-shopping-list`. If arguments are omitted, presents a native pop-up form. |
| `/spotlight check` | [`YouTubeCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/youtube.py) | Staff | Manually triggers an immediate scan of all creator YouTube RSS feeds without waiting for the 10-minute loop. |
| `/news check` | [`NewsCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/news.py) | Staff | Forces an immediate scan and reconciliation of all game news feeds and webhooks. |
| `/slowsuggest` | [`AntiSpamCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/antispam.py) | Staff | Analyzes recent channel message velocity (messages/sec) and recommends optimal slowmode cooldowns. |
| `/verify-stats` | [`VerificationCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/verification.py) | Staff | Displays total verified citizens, pending gate pass holders, and daily verification flow volume. |
| `/xpstatus` | [`XPEventsCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/xp_events.py) | Everyone | Displays active global XP multiplier (e.g. 2.0x Double XP Event), remaining duration, and active channel boosts. |
| `/new` | [`ChannelGuideCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/channel_guide.py) | Staff | Post official channel introduction cards. Run bare (`/new`) to deploy across all 78 public text and voice channels, `/new channel:#ch` for a single channel, or `/new refresh:True` to purge and republish. |
| `/autopost` | [`AutoPosterCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/auto_poster.py) | Staff | Populate or refresh official estate embeds. Run bare (`/autopost`) across all 15 managed channels, `/autopost channel:#ch` for single channel, or `/autopost refresh:True` to purge & republish. |
| `/sync` | [`AdminCog`](file:///c:/Users/barnw/OneDrive/Documents/Projects/architect-bot/bot/cogs/admin.py) | The Godfather | Force-synchronizes all application slash commands with the Discord API gateway. |

---

## 3. 🛠️ Code Implementations & Recreation Blueprint

If developer test commands are ever needed in a staging/sandbox environment, the exact functional implementations are preserved below:

### 3.1. Welcome & Farewell Simulation (`bot/cogs/welcome.py`)
```python
@discord.slash_command(name="test-welcome", description="Simulate a welcome event. Staff only.")
@is_staff()
async def test_welcome(self, ctx: discord.ApplicationContext, member: discord.Option(discord.Member, required=False)):
    target = member or ctx.author
    await ctx.defer(ephemeral=True)
    await self.on_member_join(target)
    await ctx.respond(f"✅ Welcome simulation triggered for {target.mention}.", ephemeral=True)

@discord.slash_command(name="test-farewell", description="Simulate a departure farewell DM. Staff only.")
@is_staff()
async def test_farewell(self, ctx: discord.ApplicationContext, member: discord.Option(discord.Member, required=False)):
    target = member or ctx.author
    await ctx.defer(ephemeral=True)
    delivered = await send_farewell_dm(target, ctx.guild)
    status = "delivered" if delivered else "blocked/restricted by Discord"
    await ctx.respond(f"ℹ️ Farewell DM status for {target.mention}: {status}.", ephemeral=True)
```

### 3.2. XP Decay & Voice XP Loop (`bot/cogs/xp_events.py`)
```python
test_xp_group = discord.SlashCommandGroup(name="test-xp", description="Test voice XP and decay routines. Staff only.")

@test_xp_group.command(name="voice", description="Award voice XP to active voice members immediately.")
@is_staff()
async def test_voice_xp(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    await self.voice_xp_loop()
    await ctx.respond("✅ Voice XP cycle executed immediately.", ephemeral=True)

@test_xp_group.command(name="decay", description="Force an XP decay check cycle immediately.")
@is_staff()
async def test_xp_decay(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    cutoff = datetime.utcnow() - timedelta(days=DECAY_INACTIVE_DAYS)
    async with await get_session() as session:
        result = await session.execute(
            select(MemberXP).where(MemberXP.last_xp_at < cutoff, MemberXP.current_level > DECAY_MIN_LEVEL)
        )
        inactive = result.scalars().all()
        for r in inactive:
            r.total_xp = max(0, r.total_xp - int(r.total_xp * DECAY_PERCENT))
        await session.commit()
    await ctx.respond(f"✅ Applied decay to {len(inactive)} inactive members.", ephemeral=True)
```

### 3.3. YouTube Spotlight Video & Livestream Broadcast (`bot/cogs/youtube.py`)
```python
@spotlight_group.command(name="test", description="Force post the latest video from a creator.")
@is_staff()
async def testnotification(self, ctx: discord.ApplicationContext, creator: str):
    await ctx.defer(ephemeral=True)
    target = next((c for c in CREATORS if c[1] == creator), None)
    if not target:
        return await ctx.respond("❌ Creator not found.", ephemeral=True)
    async with aiohttp.ClientSession() as session:
        posted = await self._check_and_post(session, target[0], target[1], target[2], force=True)
    await ctx.respond("✅ Video notification posted." if posted else "❌ Failed.", ephemeral=True)

@spotlight_group.command(name="test_broadcast", description="Simulate a live stream broadcast alert.")
@is_staff()
async def test_broadcast(self, ctx: discord.ApplicationContext, creator: str, is_live: bool = True):
    await ctx.defer(ephemeral=True)
    broadcast_ch = self.bot.get_channel(config.Channels.BROADCAST_ALERTS)
    # Builds broadcast embed with LIVE badge, thumbnail, and role pings
    embed = build_broadcast_alert_embed(creator, "live" if is_live else "upload", "Live Test", "https://youtube.com", "id", "")
    await broadcast_ch.send(content="<@&1488190760447774780>", embed=embed)
    await ctx.respond("✅ Test broadcast dispatched.", ephemeral=True)
```

---

## 4. 🔒 Security & Safe Testing Guidelines

When testing systems on the live production server:
1. **Never simulate real moderation strikes on innocent members:** Use `/case` and `/warnings` to inspect logs without altering member strike points.
2. **Use dedicated testing text channels:** When testing embeds or formatting, use private staff rooms or specify `ephemeral=True` where available.
3. **Voice Testing:** When testing `/tts`, `/tts leave`, or `/music play`, ensure you are in an open Voice Lounge and not inside one of the 24/7 GTA V Radio rooms (`Radio Los Santos`, `West Coast Classics`, `Non-Stop-Pop FM`).
