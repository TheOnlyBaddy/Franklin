# ============================================================
#  THE ARCHITECT BOT — database/models.py
#  SQLAlchemy async models for all bot data
# ============================================================

from datetime import datetime
from sqlalchemy import (
    BigInteger, Boolean, DateTime, Float, ForeignKey, Integer,
    String, Text, UniqueConstraint, func
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# ── Member XP & Levels ───────────────────────────────────────
class MemberXP(Base):
    __tablename__ = "member_xp"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    total_xp: Mapped[int]        = mapped_column(Integer, default=0, nullable=False)
    current_level: Mapped[int]   = mapped_column(Integer, default=0, nullable=False)
    messages_sent: Mapped[int]   = mapped_column(Integer, default=0, nullable=False)
    last_xp_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    joined_at: Mapped[datetime]  = mapped_column(DateTime, default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "user_id", name="uq_member_guild"),
    )

    def __repr__(self) -> str:
        return f"<MemberXP user={self.user_id} level={self.current_level} xp={self.total_xp}>"


# ── Moderation Actions ────────────────────────────────────────
class ModerationAction(Base):
    __tablename__ = "moderation_actions"

    id: Mapped[int]           = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]     = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]      = mapped_column(BigInteger, nullable=False, index=True)
    moderator_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str]       = mapped_column(String(32), nullable=False)  # warn | mute | kick | ban
    reason: Mapped[str]       = mapped_column(Text, nullable=True)
    duration: Mapped[str]     = mapped_column(String(32), nullable=True)   # e.g. "1h", "7d"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    active: Mapped[bool]      = mapped_column(Boolean, default=True, nullable=False)

    def __repr__(self) -> str:
        return f"<ModerationAction {self.action} user={self.user_id}>"


# ── Warnings ─────────────────────────────────────────────────
class Warning(Base):
    __tablename__ = "warnings"

    id: Mapped[int]           = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]     = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]      = mapped_column(BigInteger, nullable=False, index=True)
    moderator_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str]       = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<Warning id={self.id} user={self.user_id}>"


# ── YouTube Feed Tracking ─────────────────────────────────────
class YouTubeFeed(Base):
    __tablename__ = "youtube_feeds"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[str]      = mapped_column(String(64), nullable=False)   # YouTube channel ID
    channel_name: Mapped[str]    = mapped_column(String(128), nullable=False)
    discord_channel_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_video_id: Mapped[str]   = mapped_column(String(64), nullable=True)
    added_at: Mapped[datetime]   = mapped_column(DateTime, default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "channel_id", name="uq_yt_guild_channel"),
    )


# ── Role Menu Tracking ────────────────────────────────────────
class RoleMenu(Base):
    __tablename__ = "role_menus"

    id: Mapped[int]           = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]     = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]   = mapped_column(BigInteger, nullable=False)
    message_id: Mapped[int]   = mapped_column(BigInteger, nullable=False, unique=True)
    menu_type: Mapped[str]    = mapped_column(String(64), nullable=False)  # interest | game | region | ping
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)


# ── Birthdays ─────────────────────────────────────────────────
class Birthday(Base):
    __tablename__ = "birthdays"

    id: Mapped[int]          = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]    = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]     = mapped_column(BigInteger, nullable=False, index=True)
    birth_month: Mapped[int] = mapped_column(Integer, nullable=False)
    birth_day: Mapped[int]   = mapped_column(Integer, nullable=False)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "guild_id", name="uq_birthday_user_guild"),
    )


# ── Word Filter ───────────────────────────────────────────────
class FilteredWord(Base):
    __tablename__ = "filtered_words"

    id: Mapped[int]       = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    word: Mapped[str]     = mapped_column(String(100), nullable=False)
    added_by: Mapped[int] = mapped_column(BigInteger, nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "word", name="uq_filtered_word"),
    )


# ── Exempt Channels (Word Filter) ────────────────────────────
class FilterExemptChannel(Base):
    __tablename__ = "filter_exempt_channels"

    id: Mapped[int]        = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]  = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "channel_id", name="uq_exempt_channel"),
    )


# ── Staff Notes ───────────────────────────────────────────────
class StaffNote(Base):
    __tablename__ = "staff_notes"

    id: Mapped[int]           = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]     = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]      = mapped_column(BigInteger, nullable=False, index=True)
    moderator_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str]         = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)


# ── XP Ignored Channels ───────────────────────────────────────
class XPIgnoredChannel(Base):
    __tablename__ = "xp_ignored_channels"

    id: Mapped[int]         = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]   = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "channel_id", name="uq_xp_ignored_channel"),
    )


# ── Published News Tracking ────────────────────────────────────
class PublishedNews(Base):
    __tablename__ = "published_news"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    game: Mapped[str]            = mapped_column(String(32), nullable=False, index=True)  # GTA | Valorant | Minecraft
    article_id: Mapped[str]      = mapped_column(String(512), nullable=False, index=True)  # Unique article link or guid
    published_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("game", "article_id", name="uq_published_news_article"),
    )



# ── Bot Leader Lock for Multi-Host Automated Failover ────────
class BotLeaderLock(Base):
    __tablename__ = "bot_leader_lock"

    id: Mapped[int]                 = mapped_column(Integer, primary_key=True, default=1)
    leader_name: Mapped[str]        = mapped_column(String(64), nullable=False)
    priority: Mapped[int]           = mapped_column(Integer, nullable=False)
    last_heartbeat: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)


# ── Host Telemetry & Monthly Runtime Usage Tracking ─────────
class HostTelemetry(Base):
    __tablename__ = "host_telemetry"

    instance_name: Mapped[str]       = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str]        = mapped_column(String(64), nullable=False)
    status: Mapped[str]              = mapped_column(String(32), default="OFFLINE", nullable=False)  # "ACTIVE" | "STANDBY" | "OFFLINE"
    seconds_this_month: Mapped[int]  = mapped_column(BigInteger, default=0, nullable=False)
    month_key: Mapped[str]           = mapped_column(String(16), nullable=False)  # e.g. "2026-09"
    last_heartbeat: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)


# ── User TTS Voice Preferences ────────────────────────────────
class UserTTSVoice(Base):
    __tablename__ = "user_tts_voices"

    user_id: Mapped[int]        = mapped_column(BigInteger, primary_key=True)
    voice_code: Mapped[str]     = mapped_column(String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<UserTTSVoice user={self.user_id} voice={self.voice_code}>"


# ── Godfather's Daily Syndicate Quests ─────────────────────────
class UserQuest(Base):
    __tablename__ = "user_quests"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    quest_key: Mapped[str]       = mapped_column(String(64), nullable=False)
    title: Mapped[str]           = mapped_column(String(128), nullable=False)
    progress: Mapped[int]        = mapped_column(Integer, default=0, nullable=False)
    target: Mapped[int]          = mapped_column(Integer, nullable=False)
    completed: Mapped[bool]       = mapped_column(Boolean, default=False, nullable=False)
    claimed: Mapped[bool]         = mapped_column(Boolean, default=False, nullable=False)
    date_key: Mapped[str]        = mapped_column(String(16), nullable=False)



# ── Bot Command Registry (Categorized Directory) ───────────────
class BotCommandRegistry(Base):
    __tablename__ = "bot_commands"

    id: Mapped[int]               = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str]             = mapped_column(String(64), unique=True, nullable=False, index=True)
    category: Mapped[str]         = mapped_column(String(64), nullable=False)
    category_emoji: Mapped[str]   = mapped_column(String(16), nullable=False, default="🔧")
    description: Mapped[str]      = mapped_column(Text, nullable=False)
    options_summary: Mapped[str]  = mapped_column(Text, nullable=True)
    permission_level: Mapped[str] = mapped_column(String(64), nullable=False, default="Everyone")
    updated_at: Mapped[datetime]  = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)


# ── Setup Lounge Showcase Posts & Ratings ───────────────────────
class SetupPost(Base):
    __tablename__ = "setup_posts"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]      = mapped_column(BigInteger, nullable=False, index=True)
    message_id: Mapped[int]      = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    user_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    category_name: Mapped[str]   = mapped_column(String(64), nullable=False)
    image_url: Mapped[str]       = mapped_column(Text, nullable=False)
    description: Mapped[str]     = mapped_column(Text, nullable=True)
    cpu: Mapped[str | None]      = mapped_column(String(128), nullable=True)
    gpu: Mapped[str | None]      = mapped_column(String(128), nullable=True)
    ram: Mapped[str | None]      = mapped_column(String(128), nullable=True)
    storage: Mapped[str | None]  = mapped_column(String(128), nullable=True)
    monitor: Mapped[str | None]  = mapped_column(String(128), nullable=True)
    other_specs: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_votes: Mapped[int]     = mapped_column(Integer, default=0, nullable=False)
    sum_stars: Mapped[int]       = mapped_column(Integer, default=0, nullable=False)
    avg_rating: Mapped[float]    = mapped_column(Float, default=0.0, nullable=False)
    thread_id: Mapped[int]       = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<SetupPost msg={self.message_id} category='{self.category_name}' avg={self.avg_rating:.1f}>"


class SetupRating(Base):
    __tablename__ = "setup_ratings"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int]      = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    stars: Mapped[int]           = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("message_id", "user_id", name="uq_setup_rating_user"),
    )

    def __repr__(self) -> str:
        return f"<SetupRating msg={self.message_id} user={self.user_id} stars={self.stars}>"


# ── Hardware & Gear Wishlist ────────────────────────────────────
class GearWishlist(Base):
    __tablename__ = "gear_wishlists"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    item_name: Mapped[str]       = mapped_column(String(256), nullable=False)
    product_url: Mapped[str]     = mapped_column(Text, nullable=True)
    message_id: Mapped[int]      = mapped_column(BigInteger, nullable=True, index=True)
    added_at: Mapped[datetime]   = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<GearWishlist user={self.user_id} item='{self.item_name}'>"


class GearProduct(Base):
    __tablename__ = "gear_products"

    id: Mapped[int]                   = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]             = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]           = mapped_column(BigInteger, nullable=False, index=True)
    message_id: Mapped[int]           = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    user_id: Mapped[int]              = mapped_column(BigInteger, nullable=False, index=True)
    product_name: Mapped[str]         = mapped_column(String(256), nullable=False)
    category: Mapped[str]             = mapped_column(String(64), nullable=False, default="Hardware / Gear")
    store: Mapped[str]                = mapped_column(String(64), nullable=False, default="Store")
    product_url: Mapped[str]          = mapped_column(Text, nullable=False)
    image_url: Mapped[str | None]     = mapped_column(Text, nullable=True)
    member_review: Mapped[str | None]  = mapped_column(Text, nullable=True)
    scraped_desc: Mapped[str | None]   = mapped_column(Text, nullable=True)
    recommend_count: Mapped[int]      = mapped_column(Integer, default=0, nullable=False)
    want_count: Mapped[int]           = mapped_column(Integer, default=0, nullable=False)
    thread_id: Mapped[int | None]     = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime]      = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<GearProduct msg={self.message_id} name='{self.product_name}'>"


class GearReaction(Base):
    __tablename__ = "gear_reactions"

    id: Mapped[int]                 = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]            = mapped_column(BigInteger, nullable=False, index=True)
    reaction_type: Mapped[str]      = mapped_column(String(32), nullable=False)  # "RECOMMEND" | "WANT_THIS"
    created_at: Mapped[datetime]    = mapped_column(DateTime, default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("product_message_id", "user_id", "reaction_type", name="uq_gear_reaction_user"),
    )

    def __repr__(self) -> str:
        return f"<GearReaction msg={self.product_message_id} user={self.user_id} type={self.reaction_type}>"


# ── Active & Concluded Giveaways ──────────────────────────────────
class GiveawayData(Base):
    __tablename__ = "giveaways"

    id: Mapped[int]                 = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]           = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    message_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    host_id: Mapped[int]            = mapped_column(BigInteger, nullable=False)
    prize: Mapped[str]              = mapped_column(String(256), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    winner_count: Mapped[int]       = mapped_column(Integer, default=1, nullable=False)
    ends_at: Mapped[datetime]       = mapped_column(DateTime, nullable=False, index=True)
    status: Mapped[str]             = mapped_column(String(32), default="ACTIVE", nullable=False, index=True)  # ACTIVE | CONCLUDED | CANCELLED
    entrant_ids_json: Mapped[str]   = mapped_column(Text, default="[]", nullable=False)
    winner_ids_json: Mapped[str]    = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime]    = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<GiveawayData msg={self.message_id} prize='{self.prize}' status='{self.status}'>"


# ── Squad Requests & LFG Sessions ──────────────────────────────
class SquadRequestData(Base):
    __tablename__ = "squad_requests"

    id: Mapped[int]                 = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]           = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    message_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    host_id: Mapped[int]            = mapped_column(BigInteger, nullable=False, index=True)
    game_name: Mapped[str]          = mapped_column(String(128), nullable=False)
    party_size: Mapped[int]         = mapped_column(Integer, default=5, nullable=False)
    details: Mapped[str | None]     = mapped_column(Text, nullable=True)
    status: Mapped[str]             = mapped_column(String(32), default="OPEN", nullable=False, index=True)  # OPEN | FULL | CANCELLED
    member_ids_json: Mapped[str]    = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime]    = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<SquadRequestData msg={self.message_id} game='{self.game_name}' status='{self.status}'>"


# ── Server Announcements & Estate News Ledger ───────────────────
class AnnouncementRecord(Base):
    __tablename__ = "announcements_record"

    id: Mapped[int]                 = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]           = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    message_id: Mapped[int | None]  = mapped_column(BigInteger, nullable=True, index=True)
    author_id: Mapped[int]          = mapped_column(BigInteger, nullable=False, index=True)
    category: Mapped[str]           = mapped_column(String(32), default="ANNOUNCEMENT", nullable=False)  # ANNOUNCEMENT | ESTATE_NEWS
    title: Mapped[str]              = mapped_column(String(256), nullable=False)
    content: Mapped[str]            = mapped_column(Text, nullable=False)
    image_url: Mapped[str | None]   = mapped_column(Text, nullable=True)
    pings: Mapped[str | None]       = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime]    = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<AnnouncementRecord id={self.id} title='{self.title}' category='{self.category}'>"


# ── Concierge Support Tickets ──────────────────────────────────
class TicketRecord(Base):
    __tablename__ = "tickets"

    id: Mapped[int]                 = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]           = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    thread_id: Mapped[int]          = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    user_id: Mapped[int]            = mapped_column(BigInteger, nullable=False, index=True)
    status: Mapped[str]             = mapped_column(String(32), default="OPEN", nullable=False, index=True)  # OPEN | CLOSED
    closed_by_id: Mapped[int | None]= mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime]    = mapped_column(DateTime, default=func.now(), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def __repr__(self) -> str:
        return f"<TicketRecord thread={self.thread_id} user={self.user_id} status='{self.status}'>"


# ── AFK Member Status Persistence ────────────────────────────────
class UserAFK(Base):
    __tablename__ = "afk_status"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    reason: Mapped[str]          = mapped_column(String(256), default="AFK", nullable=False)
    afk_since: Mapped[datetime]  = mapped_column(DateTime, default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "user_id", name="uq_afk_user_guild"),
    )

    def __repr__(self) -> str:
        return f"<UserAFK user={self.user_id} reason='{self.reason}'>"


# ── Starboard Entries ───────────────────────────────────────────
class StarboardEntry(Base):
    __tablename__ = "starboard_entries"

    id: Mapped[int]               = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    orig_message_id: Mapped[int]  = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    star_message_id: Mapped[int]  = mapped_column(BigInteger, nullable=False, index=True)
    author_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    star_count: Mapped[int]       = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime]  = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<StarboardEntry orig={self.orig_message_id} star_msg={self.star_message_id} count={self.star_count}>"


# ── Member Daily Message Streaks ──────────────────────────────────
class UserStreak(Base):
    __tablename__ = "user_streaks"

    id: Mapped[int]               = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]          = mapped_column(BigInteger, nullable=False, index=True)
    current_streak: Mapped[int]   = mapped_column(Integer, default=0, nullable=False)
    max_streak: Mapped[int]       = mapped_column(Integer, default=0, nullable=False)
    last_date_str: Mapped[str | None] = mapped_column(String(16), nullable=True)
    today_claimed: Mapped[bool]   = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime]  = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "user_id", name="uq_streak_user_guild"),
    )

    def __repr__(self) -> str:
        return f"<UserStreak user={self.user_id} streak={self.current_streak}>"


# ── Verified Members Ledger ─────────────────────────────────────
class VerifiedMember(Base):
    __tablename__ = "verified_members"

    id: Mapped[int]               = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]          = mapped_column(BigInteger, nullable=False, index=True)
    verified_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "user_id", name="uq_verified_user_guild"),
    )

    def __repr__(self) -> str:
        return f"<VerifiedMember user={self.user_id} verified_at={self.verified_at}>"


# ── Personal Member Reminders ──────────────────────────────────
class UserReminder(Base):
    __tablename__ = "reminders"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    message: Mapped[str]         = mapped_column(Text, nullable=False)
    remind_at: Mapped[datetime]  = mapped_column(DateTime, nullable=False, index=True)
    status: Mapped[str]          = mapped_column(String(32), default="PENDING", nullable=False, index=True)  # PENDING | SENT | CANCELLED
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<UserReminder id={self.id} user={self.user_id} remind_at={self.remind_at}>"


# ── Server Suggestions Ledger ──────────────────────────────────
class ServerSuggestion(Base):
    __tablename__ = "suggestions"

    id: Mapped[int]                 = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]           = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    message_id: Mapped[int | None]  = mapped_column(BigInteger, nullable=True, unique=True, index=True)
    user_id: Mapped[int]            = mapped_column(BigInteger, nullable=False, index=True)
    suggestion_text: Mapped[str]    = mapped_column(Text, nullable=False)
    status: Mapped[str]             = mapped_column(String(32), default="PENDING", nullable=False, index=True)  # PENDING | APPROVED | REJECTED
    created_at: Mapped[datetime]    = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<ServerSuggestion id={self.id} user={self.user_id} status='{self.status}'>"


# ── Server Polls Ledger ───────────────────────────────────────
class ServerPoll(Base):
    __tablename__ = "polls"

    id: Mapped[int]                 = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]           = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    message_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    author_id: Mapped[int]          = mapped_column(BigInteger, nullable=False, index=True)
    question: Mapped[str]           = mapped_column(String(256), nullable=False)
    options_json: Mapped[str]       = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime]    = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<ServerPoll msg={self.message_id} question='{self.question}'>"


# ── Server Anti-Raid Configuration ───────────────────────────
class ServerAntiRaidConfig(Base):
    __tablename__ = "anti_raid_configs"

    id: Mapped[int]                    = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]              = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    enabled: Mapped[bool]              = mapped_column(Boolean, default=True, nullable=False)
    join_threshold: Mapped[int]        = mapped_column(Integer, default=10, nullable=False)   # Joins within time window
    time_window: Mapped[int]           = mapped_column(Integer, default=60, nullable=False)   # Time window in seconds
    raid_action: Mapped[str]           = mapped_column(String(32), default="LOCKDOWN", nullable=False) # LOCKDOWN | KICK | BAN
    min_account_age_days: Mapped[int]  = mapped_column(Integer, default=0, nullable=False)    # 0 = disabled, >0 = min age in days
    age_action: Mapped[str]            = mapped_column(String(32), default="FLAG", nullable=False)    # FLAG | KICK | BAN
    updated_at: Mapped[datetime]       = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<ServerAntiRaidConfig guild={self.guild_id} threshold={self.join_threshold}/{self.time_window}s action='{self.raid_action}'>"


# ── AutoMod & Spam Configuration ──────────────────────────────
class AutoModConfig(Base):
    __tablename__ = "automod_configs"

    id: Mapped[int]                     = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]               = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    mention_limit: Mapped[int]          = mapped_column(Integer, default=5, nullable=False)        # 0 = disabled
    caps_percentage: Mapped[int]        = mapped_column(Integer, default=70, nullable=False)       # 0 = disabled, e.g. 70 = >70% caps
    repeat_spam_limit: Mapped[int]      = mapped_column(Integer, default=3, nullable=False)        # 0 = disabled, e.g. 3 = 3 identical msgs
    zalgo_filter_enabled: Mapped[bool]  = mapped_column(Boolean, default=True, nullable=False)
    warn_escalation_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime]        = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<AutoModConfig guild={self.guild_id} mentions={self.mention_limit} caps={self.caps_percentage}%>"


# ── Temporary Bans Ledger ──────────────────────────────────────
class TempBanRecord(Base):
    __tablename__ = "temp_bans"

    id: Mapped[int]               = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]          = mapped_column(BigInteger, nullable=False, index=True)
    moderator_id: Mapped[int]     = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str]           = mapped_column(Text, nullable=False)
    unban_at: Mapped[datetime]    = mapped_column(DateTime, nullable=False, index=True)
    active: Mapped[bool]          = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime]  = mapped_column(DateTime, default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<TempBanRecord user={self.user_id} unban_at={self.unban_at} active={self.active}>"


# ── Scheduled Announcements ────────────────────────────────────
class ScheduledAnnouncement(Base):
    __tablename__ = "scheduled_announcements"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    channel_id: Mapped[int]      = mapped_column(BigInteger, nullable=False)
    title: Mapped[str]           = mapped_column(Text, nullable=False)
    message: Mapped[str]         = mapped_column(Text, nullable=False)
    ping: Mapped[bool]           = mapped_column(Boolean, default=False, nullable=False)
    author_name: Mapped[str]     = mapped_column(String(64), nullable=False)
    author_icon: Mapped[str | None] = mapped_column(Text, nullable=True)
    fire_at: Mapped[datetime]    = mapped_column(DateTime, nullable=False, index=True)
    status: Mapped[str]          = mapped_column(String(32), default="PENDING", nullable=False, index=True)  # PENDING | SENT | CANCELLED


# ── Locked Channels ────────────────────────────────────────────
class LockedChannel(Base):
    """What @everyone could do in a channel before Franklin locked it, so that unlocking puts exactly that back."""
    __tablename__ = "locked_channels"

    channel_id: Mapped[int]          = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    guild_id: Mapped[int]            = mapped_column(BigInteger, nullable=False, index=True)
    could_send: Mapped[bool | None]  = mapped_column(Boolean, nullable=True)
    lockdown: Mapped[bool]           = mapped_column(Boolean, default=False, nullable=False)


# ── User Rank Card Customization ──────────────────────────────
class UserRankCardConfig(Base):
    __tablename__ = "user_rank_card_configs"

    id: Mapped[int]              = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int]        = mapped_column(BigInteger, nullable=False, index=True)
    user_id: Mapped[int]         = mapped_column(BigInteger, nullable=False, index=True)
    theme: Mapped[str]           = mapped_column(String(64), default="default", nullable=False)
    accent_color: Mapped[str]    = mapped_column(String(16), default="default", nullable=False)
    border_style: Mapped[str]    = mapped_column(String(32), default="blocks", nullable=False)
    background_url: Mapped[str]  = mapped_column(String(512), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("guild_id", "user_id", name="uq_rank_card_user"),
    )

    def __repr__(self) -> str:
        return f"<UserRankCardConfig user={self.user_id} theme='{self.theme}' style='{self.border_style}'>"