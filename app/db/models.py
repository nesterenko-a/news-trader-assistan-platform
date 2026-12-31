from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import UniqueConstraint

from app.db.connection import Base

security_entity = Table(
    "security_entity",
    Base.metadata,
    Column("security_id", ForeignKey("securities.id"), primary_key=True),
    Column("entity_id", ForeignKey("entities.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), default="user")
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserProfile(Base):
    __tablename__ = "user_profiles"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    avatar_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ScriptRun(Base):
    __tablename__ = "script_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    script_name: Mapped[str] = mapped_column(String(50))
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="running")
    exit_code: Mapped[int | None] = mapped_column(nullable=True)
    output: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    stopped_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TelegramLinkCode(Base):
    __tablename__ = "telegram_link_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class WatchlistItem(Base):
    __tablename__ = "watchlist"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "security_id", name="ix_watchlist_user_security"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserFavorite(Base):
    __tablename__ = "user_favorites"
    __table_args__ = (UniqueConstraint("user_id", "security_id", name="uq_user_favorites_user_security"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PortfolioPosition(Base):
    __tablename__ = "portfolio_positions"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "security_id", name="ix_portfolio_user_security"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    quantity: Mapped[float] = mapped_column(Float)
    avg_price: Mapped[float] = mapped_column(Float)
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class BrokerConnection(Base):
    __tablename__ = "broker_connections"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", "environment", name="uq_broker_connection_user_provider_environment"),
        CheckConstraint("environment IN ('production', 'sandbox')", name="ck_broker_environment"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(30))
    environment: Mapped[str] = mapped_column(String(20), default="production", server_default="production")
    token_ciphertext: Mapped[str] = mapped_column(Text)
    token_nonce: Mapped[str] = mapped_column(String(40))
    token_key_id: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer, default=1)
    selected_account_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="connected")
    last_error: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class BrokerBadgeStyle(Base):
    __tablename__ = "broker_badge_styles"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", "environment", name="uq_broker_badge_user_provider_environment"),
        CheckConstraint("environment IN ('production', 'sandbox')", name="ck_broker_badge_environment"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(30), default="t_invest")
    environment: Mapped[str] = mapped_column(String(20))
    color: Mapped[str] = mapped_column(String(7), default="#6897ff")
    image_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class BrokerAccount(Base):
    __tablename__ = "broker_accounts"
    __table_args__ = (UniqueConstraint("connection_id", "external_id", name="uq_broker_account_connection_external"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("broker_connections.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200), default="")
    account_type: Mapped[str] = mapped_column(String(60), default="")
    status: Mapped[str] = mapped_column(String(60), default="")
    access_level: Mapped[str] = mapped_column(String(60), default="")


class BrokerPortfolioSnapshot(Base):
    __tablename__ = "broker_portfolio_snapshots"
    __table_args__ = (UniqueConstraint("account_id", name="uq_broker_snapshot_account"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("broker_accounts.id", ondelete="CASCADE"))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSON)


class BrokerConnectionEvent(Base):
    __tablename__ = "broker_connection_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    connection_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    result: Mapped[str] = mapped_column(String(30))
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BrokerSandboxAction(Base):
    __tablename__ = "broker_sandbox_actions"
    __table_args__ = (UniqueConstraint("user_id", "operation_key", name="uq_sandbox_action_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("broker_connections.id", ondelete="SET NULL"), index=True)
    connection_version: Mapped[int] = mapped_column(Integer)
    operation_key: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(20))
    request_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "article_id", "security_id", name="ix_alerts_user_article_security"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    headline: Mapped[str] = mapped_column(String(500), default="")
    url: Mapped[str] = mapped_column(String(1000), default="")
    impact: Mapped[float] = mapped_column(Float, default=0.0)
    is_ambiguous: Mapped[bool] = mapped_column(Boolean, default=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AlertSettings(Base):
    __tablename__ = "alert_settings"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    min_impact: Mapped[float] = mapped_column(Float, default=0.7)
    channels: Mapped[list] = mapped_column(JSON, default=list)


macro_event_security = Table(
    "macro_event_securities",
    Base.metadata,
    Column("event_id", ForeignKey("macro_events.id"), primary_key=True),
    Column("security_id", ForeignKey("securities.id"), primary_key=True),
)


class MacroEvent(Base):
    __tablename__ = "macro_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    region: Mapped[str] = mapped_column(String(20), default="RU")
    expected_impact: Mapped[str] = mapped_column(String(10), default="medium")
    market_wide: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(Text, default="")


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    kind: Mapped[str] = mapped_column(String(50))
    reputation_score: Mapped[float] = mapped_column(Float, default=0.5)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    category: Mapped[str] = mapped_column(String(50), default="")
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_status: Mapped[str | None] = mapped_column(String(10), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    use_llm: Mapped[bool] = mapped_column(Boolean, default=False)
    use_browser: Mapped[bool] = mapped_column(Boolean, default=False)


class UserSource(Base):
    __tablename__ = "user_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (UniqueConstraint("user_id", "source_id"),)


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    text: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(String(1000), unique=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    source_reputation: Mapped[float] = mapped_column(Float, default=0.5)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    language: Mapped[str] = mapped_column(String(10), default="ru")
    cluster_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"), nullable=True)
    analysis_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Entity(Base):
    __tablename__ = "entities"

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(50), index=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class EntityWatchMetric(Base):
    __tablename__ = "entity_watch_metrics"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), index=True)
    label: Mapped[str] = mapped_column(String(200))
    metric: Mapped[str] = mapped_column(String(500))
    sort_order: Mapped[int] = mapped_column(default=0)


class Influence(Base):
    __tablename__ = "influences"

    id: Mapped[int] = mapped_column(primary_key=True)
    from_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), index=True)
    to_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), index=True)
    direction: Mapped[str] = mapped_column(String(10))
    strength: Mapped[str] = mapped_column(String(10), default="medium")
    kind: Mapped[str] = mapped_column(String(10), default="direct")
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    rationale: Mapped[str] = mapped_column(Text, default="")
    source_ref: Mapped[str] = mapped_column(String(1000), default="")
    created_by: Mapped[str] = mapped_column(String(20), default="curator")
    is_approved: Mapped[bool] = mapped_column(Boolean, default=True)


class GraphCandidate(Base):
    __tablename__ = "graph_candidates"
    __table_args__ = (
        Index(
            "uq_graph_candidates_active_pair",
            "from_entity_id", "to_entity_id", "direction", "kind",
            unique=True,
            postgresql_where=text("status IN ('needs_evidence', 'pending')"),
            sqlite_where=text("status IN ('needs_evidence', 'pending')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    from_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), index=True)
    to_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), index=True)
    direction: Mapped[str] = mapped_column(String(10))
    strength: Mapped[str] = mapped_column(String(10), default="medium")
    kind: Mapped[str] = mapped_column(String(10), default="direct")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    rationale: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="needs_evidence", index=True)
    evidence_count: Mapped[int] = mapped_column(default=0)
    approved_influence_id: Mapped[int | None] = mapped_column(
        ForeignKey("influences.id"), nullable=True
    )
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class GraphCandidateEvidence(Base):
    __tablename__ = "graph_candidate_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("graph_candidates.id"), index=True
    )
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    quote: Mapped[str] = mapped_column(Text, default="")
    rationale: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    strength: Mapped[str] = mapped_column(String(10), default="medium")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (UniqueConstraint("candidate_id", "article_id"),)


class ArticleEntity(Base):
    __tablename__ = "article_entities"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), index=True)
    sentiment: Mapped[str] = mapped_column(String(10), default="neutral")
    topic: Mapped[str] = mapped_column(String(50), default="")
    impact: Mapped[float] = mapped_column(Float, default=0.0)
    snippet: Mapped[str] = mapped_column(Text, default="")
    entity_role: Mapped[str] = mapped_column(String(10), default="secondary")


class Security(Base):
    __tablename__ = "securities"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(300))
    market: Mapped[str] = mapped_column(String(20), default="MOEX")
    security_type: Mapped[str] = mapped_column(String(20), default="stock")
    sector: Mapped[str] = mapped_column(String(100), default="")
    currency: Mapped[str] = mapped_column(String(10), default="RUB")
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    assetcode: Mapped[str | None] = mapped_column(String(20), nullable=True)
    lastdeldate: Mapped[date | None] = mapped_column(nullable=True)


class Strategy(Base):
    __tablename__ = "strategies"

    id: Mapped[int] = mapped_column(primary_key=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(nullable=True)
    verdict: Mapped[str] = mapped_column(String(20))
    horizon: Mapped[str] = mapped_column(String(20), default="medium")
    confidence: Mapped[str] = mapped_column(String(20), default="low")
    entry_price: Mapped[float | None] = mapped_column(nullable=True)
    take_profit: Mapped[float | None] = mapped_column(nullable=True)
    stop_loss: Mapped[float | None] = mapped_column(nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    model_version: Mapped[str] = mapped_column(String(50), default="mvp-0.1")
    rationale_summary: Mapped[str] = mapped_column(Text, default="")


class UserFeedback(Base):
    __tablename__ = "user_feedback"
    __table_args__ = (
        UniqueConstraint("strategy_id", "user_id", name="uq_user_feedback_strategy_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    rating: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EvidenceItem(Base):
    __tablename__ = "evidence_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"), nullable=True)
    graph_path: Mapped[list] = mapped_column(JSON, default=list)
    indicator_ref: Mapped[dict] = mapped_column(JSON, default=dict)
    quote: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(1000), default="")
    weight: Mapped[float] = mapped_column(Float, default=0.0)


class MarketCandle(Base):
    __tablename__ = "market_candles"
    __table_args__ = (
        UniqueConstraint(
            "security_id", "trading_date", name="ix_market_candles_security_date"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    trading_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[float | None] = mapped_column(nullable=True)
    high: Mapped[float | None] = mapped_column(nullable=True)
    low: Mapped[float | None] = mapped_column(nullable=True)
    close: Mapped[float | None] = mapped_column(nullable=True)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)


class MarketOpenPosition(Base):
    __tablename__ = "market_open_positions"
    __table_args__ = (
        UniqueConstraint(
            "security_id", "trading_date", name="ix_market_open_positions_security_date"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    trading_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open_position: Mapped[int] = mapped_column(BigInteger, default=0)
    open_position_value: Mapped[float | None] = mapped_column(nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="iss")


class MarketOpenPositionClientGroup(Base):
    """Открытые позиции фьючерса по группам клиентов (физ/юр лица)."""

    __tablename__ = "market_open_positions_client_groups"
    __table_args__ = (
        UniqueConstraint(
            "security_id", "trading_date", "client_group",
            name="ix_mopcg_security_date_group",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"), index=True)
    trading_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    client_group: Mapped[str] = mapped_column(String(20), nullable=False)  # physical | juridical
    long_pos: Mapped[int] = mapped_column(BigInteger, default=0)
    short_pos: Mapped[int] = mapped_column(BigInteger, default=0)
    net_pos: Mapped[int] = mapped_column(BigInteger, default=0)
    participants: Mapped[int] = mapped_column(Integer, default=0)
    participants_long: Mapped[int | None] = mapped_column(Integer, nullable=True)
    participants_short: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary: Mapped[int] = mapped_column(BigInteger, default=0)


class PaperAccount(Base):
    __tablename__ = "paper_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    initial_capital: Mapped[float] = mapped_column(Float, default=1_000_000.0)
    currency: Mapped[str] = mapped_column(String(10), default="RUB")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PaperPosition(Base):
    __tablename__ = "paper_positions"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"))
    quantity: Mapped[float] = mapped_column(Float)
    entry_price: Mapped[float] = mapped_column(Float)
    entry_strategy_id: Mapped[int | None] = mapped_column(ForeignKey("strategies.id"), nullable=True)
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    status: Mapped[str] = mapped_column(String(10), default="open")
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    exit_price: Mapped[float | None] = mapped_column(nullable=True)
    realized_pnl: Mapped[float | None] = mapped_column(nullable=True)


class PaperTrade(Base):
    __tablename__ = "paper_trades"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id"))
    side: Mapped[str] = mapped_column(String(10))
    quantity: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    strategy_id: Mapped[int | None] = mapped_column(ForeignKey("strategies.id"), nullable=True)
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FactorWeight(Base):
    __tablename__ = "factor_weights"

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(50), unique=True)
    factors: Mapped[dict] = mapped_column(JSON)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SystemNotice(Base):
    __tablename__ = "system_notices"

    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[str] = mapped_column(String(10))  # warning / critical
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(50), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FuturesTemplate(Base):
    """Сохранённый шаблон списка инструментов (акций или фьючерсов).

    Поле `kind`: 'futures' (по умолчанию, для обратной совместимости) или
    'stock'. Один шаблон содержит однородные инструменты одного kind.
    Существующие шаблоны без явного kind трактуются как 'futures'.
    """

    __tablename__ = "futures_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    tickers: Mapped[str] = mapped_column(Text, nullable=False)  # CSV SECID/ticker
    kind: Mapped[str] = mapped_column(String(20), default="futures")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, server_default=func.now()
    )


class TechAnalysisBatch(Base):
    """Лёгкий ярлык батча «Теханализ по группе акций шаблона» (Top-5).

    Создаётся при запуске батча, связывает одиночные анализы (`batch_id`)
    из по одной на акцию или фьючерс шаблона. Статусы: queued / running / success /
    partial / failed.
    """

    __tablename__ = "tech_analysis_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    template_id: Mapped[int | None] = mapped_column(
        ForeignKey("futures_templates.id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="running")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserPipelinePref(Base):
    """Настройки Ежедневного конвейера пользователя (последний выбранный шаблон фьючерсов)."""

    __tablename__ = "user_pipeline_prefs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    last_futures_template_id: Mapped[int | None] = mapped_column(
        ForeignKey("futures_templates.id"), nullable=True
    )


class TechAnalysis(Base):
    """Запись «Теханализ в LLM»: отправка набора данных по бумаге в ChatGPT.

    Статусы: queued / running / success / failed; этапы: queued / refreshing_data /
    forming_request / awaiting_llm / done. Карточка-результат формируется
    из Сценария A ответа LLM (verdict/entry/tp/sl).
    """

    __tablename__ = "tech_analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    ticker: Mapped[str] = mapped_column(String(50), index=True)
    is_future: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="running")
    stage: Mapped[str] = mapped_column(String(30), default="refreshing_data")
    request_md: Mapped[str] = mapped_column(Text, default="")
    response_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    verdict: Mapped[str | None] = mapped_column(Text, nullable=True)
    entry: Mapped[str | None] = mapped_column(Text, nullable=True)
    tp: Mapped[str | None] = mapped_column(Text, nullable=True)
    sl: Mapped[str | None] = mapped_column(Text, nullable=True)
    scenario_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome_source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    await_confirmation: Mapped[bool] = mapped_column(Boolean, default=False)
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("tech_analysis_batches.id"), nullable=True, index=True
    )
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(20), nullable=True)
    price_at_analysis: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ScenarioSnapshot(Base):
    __tablename__ = "scenario_snapshots"
    __table_args__ = (UniqueConstraint("analysis_id", "scenario_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(Integer, index=True)
    scenario_key: Mapped[str] = mapped_column(String(1))
    ticker: Mapped[str] = mapped_column(String(50))
    is_future: Mapped[bool] = mapped_column(Boolean)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    model: Mapped[str] = mapped_column(String(100))
    provider: Mapped[str] = mapped_column(String(30))
    rules_version: Mapped[str] = mapped_column(String(30), default="1")
    raw: Mapped[dict] = mapped_column(JSON)
    plan: Mapped[dict] = mapped_column(JSON)
    eligible: Mapped[bool] = mapped_column(Boolean)
    reason: Mapped[str] = mapped_column(Text, default="")


class ScenarioWatch(Base):
    __tablename__ = "scenario_watches"
    __table_args__ = (UniqueConstraint("user_id", "snapshot_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("scenario_snapshots.id"), index=True)


class ScenarioEvaluation(Base):
    __tablename__ = "scenario_evaluations"

    snapshot_id: Mapped[int] = mapped_column(ForeignKey("scenario_snapshots.id"), primary_key=True)
    state: Mapped[str] = mapped_column(String(30), default="pending")
    complete: Mapped[bool] = mapped_column(Boolean, default=False)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    entry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    entry_price: Mapped[float | None] = mapped_column(Float)
    exit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exit_price: Mapped[float | None] = mapped_column(Float)
    result_r: Mapped[float | None] = mapped_column(Float)
    detail: Mapped[str] = mapped_column(Text, default="")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    market_context: Mapped[dict] = mapped_column(JSON, default=dict)


class ScenarioEvent(Base):
    __tablename__ = "scenario_events"
    __table_args__ = (UniqueConstraint("snapshot_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("scenario_snapshots.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class ScenarioCandle(Base):
    __tablename__ = "scenario_candles"
    __table_args__ = (UniqueConstraint("ticker", "is_future", "begin_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(50))
    is_future: Mapped[bool] = mapped_column(Boolean)
    begin_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(30), default="MOEX ISS 60")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class ScenarioSubscription(Base):
    __tablename__ = "scenario_subscriptions"
    __table_args__ = (UniqueConstraint("user_id", "snapshot_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("scenario_snapshots.id"))
    channels: Mapped[list] = mapped_column(JSON, default=list)
    kinds: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    after_event_id: Mapped[int] = mapped_column(Integer, default=0)


class ScenarioDelivery(Base):
    __tablename__ = "scenario_deliveries"
    __table_args__ = (UniqueConstraint("subscription_id", "event_id", "channel"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subscription_id: Mapped[int] = mapped_column(ForeignKey("scenario_subscriptions.id"))
    event_id: Mapped[int] = mapped_column(ForeignKey("scenario_events.id"))
    channel: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str] = mapped_column(Text, default="")


class RealtimeConfig(Base):
    """Настройки реалтайм-актуализации (демон + live-котировки), см. docs/archive/24.

    Singleton: одна строка, создаётся при сидинге (seed_db) или сервисом при
    первом чтении. Настройки перечитываются демоном каждую итерацию.
    """

    __tablename__ = "realtime_config"

    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    interval_quotes_sec: Mapped[int] = mapped_column(Integer, default=60)
    interval_candles_sec: Mapped[int] = mapped_column(Integer, default=300)
    interval_oi_sec: Mapped[int] = mapped_column(Integer, default=900)
    futures_template_id: Mapped[int | None] = mapped_column(
        ForeignKey("futures_templates.id"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=datetime.utcnow,
        server_default=func.now(),
        onupdate=datetime.utcnow,
    )


class RealTimeQuote(Base):
    """Live-котировка бумаги (одна запись на security_id, upsert), см. docs/archive/24.

    Поля — LAST/OHLC/объём дня из MOEX ISS. При отсутствии данных MOEX (LAST=None)
    предыдущее значение last не перезаписывается.
    """

    __tablename__ = "real_time_quotes"

    security_id: Mapped[int] = mapped_column(
        ForeignKey("securities.id"), primary_key=True
    )
    last: Mapped[float | None] = mapped_column(nullable=True)
    open: Mapped[float | None] = mapped_column(nullable=True)
    high: Mapped[float | None] = mapped_column(nullable=True)
    low: Mapped[float | None] = mapped_column(nullable=True)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=datetime.utcnow,
        server_default=func.now(),
        onupdate=datetime.utcnow,
    )
