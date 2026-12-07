import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID

metadata = sa.MetaData()

app_settings = sa.Table(
    "app_settings",
    metadata,
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("value", JSONB, nullable=False),
)


def now() -> datetime:
    return datetime.now(UTC)


def pk():
    return sa.Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def timecol(name, nullable=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


users = sa.Table(
    "users",
    metadata,
    pk(),
    sa.Column("username", sa.Text, unique=True, nullable=False),
    sa.Column("password_hash", sa.Text, nullable=False),
    sa.Column("role", sa.Text, nullable=False, server_default="admin"),
    sa.Column("disabled", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.CheckConstraint("role IN ('admin','reader')"),
)
user_profiles = sa.Table(
    "user_profiles",
    metadata,
    sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("display_name", sa.Text, nullable=False),
    sa.Column("timezone", sa.Text, nullable=False, server_default="UTC"),
    sa.Column("window_timezone", sa.Text, nullable=False, server_default="UTC"),
    sa.Column("theme", sa.Text, nullable=False, server_default="dark"),
    sa.Column("density", sa.Text, nullable=False, server_default="comfortable"),
    sa.Column("feed_columns", sa.Integer, nullable=False, server_default="1"),
    sa.Column("group_stories", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.CheckConstraint(
        "theme IN ("
        "'dark','light','obsidian','parchment',"
        "'carbon','snow','pine','sage','slate','fog','dusk','mist')",
        name="user_profiles_theme_check",
    ),
    sa.CheckConstraint("density IN ('comfortable','compact')", name="user_profiles_density_check"),
    sa.CheckConstraint("feed_columns BETWEEN 1 AND 3", name="user_profiles_columns_check"),
    sa.CheckConstraint(
        "char_length(display_name) BETWEEN 1 AND 80", name="user_profiles_name_check"
    ),
    sa.CheckConstraint(
        "char_length(timezone) BETWEEN 1 AND 100", name="user_profiles_timezone_check"
    ),
)
user_ai_prompts = sa.Table(
    "user_ai_prompts",
    metadata,
    sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("prompt_key", sa.Text, nullable=False),
    sa.Column("body", sa.Text, nullable=False),
    sa.PrimaryKeyConstraint("user_id", "prompt_key"),
    sa.CheckConstraint(
        "prompt_key IN ('summary','daily','relationship')", name="user_ai_prompts_key_check"
    ),
    sa.CheckConstraint("char_length(body) BETWEEN 1 AND 4000", name="user_ai_prompts_body_check"),
)
sessions = sa.Table(
    "sessions",
    metadata,
    pk(),
    sa.Column("user_id", UUID, sa.ForeignKey("users.id")),
    sa.Column("token_hash", sa.Text, nullable=False, unique=True),
    sa.Column("csrf_hash", sa.Text, nullable=False),
    sa.Column("auth_method", sa.Text, nullable=False),
    timecol("expires_at"),
    timecol("last_seen_at"),
    sa.CheckConstraint(
        "auth_method IN ('password', 'local_only')",
        name="sessions_auth_method_check",
    ),
)
login_attempts = sa.Table(
    "login_attempts",
    metadata,
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("count", sa.Integer, nullable=False),
    timecol("window_start"),
)
sources = sa.Table(
    "sources",
    metadata,
    pk(),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("adapter_type", sa.Text, nullable=False),
    sa.Column("url", sa.Text, nullable=False, unique=True),
    sa.Column("identity_key", sa.Text, nullable=False),
    sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.Column("archived", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("config_version", sa.Integer, nullable=False, server_default="1"),
    sa.Column("interval_seconds", sa.Integer, nullable=False, server_default="900"),
    sa.Column("health", sa.Text, nullable=False, server_default="unverified"),
    sa.Column("etag", sa.Text),
    sa.Column("last_modified", sa.Text),
    timecol("next_due_at"),
    timecol("last_attempt_at", True),
    timecol("last_success_at", True),
    timecol("last_new_item_at", True),
    sa.Column("failure_count", sa.Integer, server_default="0", nullable=False),
    sa.Column("safe_error_code", sa.Text),
    sa.Column("cve_mentions", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.CheckConstraint("interval_seconds BETWEEN 300 AND 604800"),
    sa.CheckConstraint(
        "adapter_type IN ('rss','telegram','x','nvd','youtube')",
        name="sources_adapter_type_check",
    ),
)
sa.Index(
    "uq_sources_identity_key_active",
    sources.c.identity_key,
    unique=True,
    postgresql_where=sources.c.archived.is_(False),
)
items = sa.Table(
    "items",
    metadata,
    pk(),
    sa.Column("canonical_url", sa.Text, nullable=False, unique=True),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("content_hash", sa.Text, nullable=False),
    timecol("published_at", True),
    timecol("first_seen_at"),
    timecol("last_seen_at"),
    sa.Column(
        "search_vector",
        TSVECTOR,
        sa.Computed(
            "to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(text,''))", persisted=True
        ),
    ),
)
sa.Index("ix_items_search", items.c.search_vector, postgresql_using="gin")
sa.Index("ix_items_cursor", items.c.first_seen_at.desc(), items.c.id.desc())
sa.Index("ix_items_published_id", items.c.published_at.desc().nulls_last(), items.c.id.desc())
entries = sa.Table(
    "source_entries",
    metadata,
    pk(),
    sa.Column("source_id", UUID, sa.ForeignKey("sources.id"), nullable=False),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id"), nullable=False),
    sa.Column("external_key", sa.Text, nullable=False),
    sa.Column("original_url", sa.Text, nullable=False),
    sa.UniqueConstraint("source_id", "external_key"),
)
sa.Index("ix_source_entries_item_id", entries.c.item_id)
sa.Index("ix_source_entries_item_source", entries.c.item_id, entries.c.source_id)
revisions = sa.Table(
    "item_revisions",
    metadata,
    pk(),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id"), nullable=False),
    sa.Column("content_hash", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("text", sa.Text, nullable=False),
    timecol("observed_at"),
    sa.UniqueConstraint("item_id", "content_hash"),
)
states = sa.Table(
    "user_item_state",
    metadata,
    sa.Column("user_id", UUID, sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id"), primary_key=True),
    sa.Column("read", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("saved", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.CheckConstraint("char_length(note) <= 4000", name="user_item_state_note_len"),
)
jobs = sa.Table(
    "jobs",
    metadata,
    pk(),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("source_id", UUID, sa.ForeignKey("sources.id")),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id")),
    sa.Column("owner_id", UUID, sa.ForeignKey("users.id")),
    sa.Column("status", sa.Text, nullable=False, server_default="queued"),
    sa.Column("idempotency_key", sa.Text, unique=True, nullable=False),
    sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
    sa.Column("fence", sa.Integer, nullable=False, server_default="0"),
    timecol("run_after"),
    timecol("lease_expires_at", True),
    timecol("finished_at", True),
    sa.Column("safe_error_code", sa.Text),
    sa.Column("result", JSONB),
    sa.CheckConstraint("status IN ('queued','running','succeeded','failed','cancelled')"),
)
sa.Index("ix_jobs_due", jobs.c.status, jobs.c.run_after)
sa.Index(
    "ix_jobs_active_source",
    jobs.c.source_id,
    unique=True,
    postgresql_where=sa.and_(jobs.c.kind == "ingest", jobs.c.status.in_(["queued", "running"])),
)
runs = sa.Table(
    "source_runs",
    metadata,
    pk(),
    sa.Column("source_id", UUID, sa.ForeignKey("sources.id")),
    sa.Column("job_id", UUID, sa.ForeignKey("jobs.id")),
    timecol("finished_at"),
    sa.Column("outcome", sa.Text),
    sa.Column("inserted", sa.Integer),
    sa.Column("safe_error_code", sa.Text),
)
summaries = sa.Table(
    "summaries",
    metadata,
    pk(),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id"), nullable=False),
    sa.Column("revision_id", UUID, sa.ForeignKey("item_revisions.id"), nullable=False),
    sa.Column("input_hash", sa.Text, nullable=False),
    sa.Column("provider", sa.Text, nullable=False),
    sa.Column("model_id", sa.Text, nullable=False),
    sa.Column("prompt_version", sa.Text, nullable=False),
    sa.Column("body", JSONB, nullable=False),
    timecol("generated_at"),
)
sa.Index(
    "ix_summary_generation",
    summaries.c.item_id,
    summaries.c.input_hash,
    summaries.c.provider,
    summaries.c.model_id,
    summaries.c.prompt_version,
    unique=True,
)
sa.Index(
    "ix_jobs_active_summary",
    jobs.c.owner_id,
    jobs.c.item_id,
    unique=True,
    postgresql_where=sa.and_(jobs.c.kind == "summary", jobs.c.status.in_(["queued", "running"])),
)
previews = sa.Table(
    "source_previews",
    metadata,
    pk(),
    sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("url", sa.Text, nullable=False),
    sa.Column("adapter_type", sa.Text, nullable=False, server_default="rss"),
    timecol("created_at"),
)
jobs.append_column(sa.Column("preview_id", UUID, sa.ForeignKey("source_previews.id")))
briefing_schedules = sa.Table(
    "briefing_schedules",
    metadata,
    pk(),
    sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("frequency", sa.Text, nullable=False),
    sa.Column("timezone", sa.Text, nullable=False),
    sa.Column("hour", sa.Integer, nullable=False),
    sa.Column("minute", sa.Integer, nullable=False),
    sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
    timecol("next_due_at"),
    sa.CheckConstraint("frequency IN ('daily','weekly')"),
    sa.CheckConstraint("hour BETWEEN 0 AND 23"),
    sa.CheckConstraint("minute BETWEEN 0 AND 59"),
)
jobs.append_column(sa.Column("schedule_id", UUID, sa.ForeignKey("briefing_schedules.id")))
briefings = sa.Table(
    "briefings",
    metadata,
    pk(),
    sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    timecol("window_start"),
    timecol("window_end"),
    timecol("created_at"),
    sa.Column("body", JSONB, nullable=False),
    sa.CheckConstraint("window_end > window_start"),
)
audit = sa.Table(
    "audit_events",
    metadata,
    pk(),
    sa.Column("actor_id", UUID),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("target_id", sa.Text),
    timecol("created_at"),
)

relationships = sa.Table(
    "item_relationships",
    metadata,
    pk(),
    sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("left_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False),
    sa.Column("right_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False),
    sa.Column("left_hash", sa.Text, nullable=False),
    sa.Column("right_hash", sa.Text, nullable=False),
    sa.Column("relationship", sa.Text, nullable=False),
    sa.Column("confidence", sa.Float, nullable=False),
    sa.Column("method", sa.Text, nullable=False),
    sa.Column("model_id", sa.Text, nullable=False),
    sa.Column("prompt_version", sa.Text, nullable=False),
    sa.Column("manual", sa.Boolean, nullable=False, server_default=sa.false()),
    timecol("generated_at"),
    sa.UniqueConstraint("owner_id", "left_id", "right_id"),
    sa.CheckConstraint("left_id < right_id"),
    sa.CheckConstraint("relationship IN ('same_event','related','different','uncertain')"),
    sa.CheckConstraint("confidence BETWEEN 0 AND 1"),
)

# Private Telegram never shares canonical identity, provenance, state or caches
# with public items. Every access to these tables is owner-scoped.
private_connections = sa.Table(
    "private_telegram_connections",
    metadata,
    sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("status", sa.Text, nullable=False, server_default="setup_required"),
    sa.Column("allowed_channels", JSONB, nullable=False, server_default="[]"),
    sa.Column("checkpoints", JSONB, nullable=False, server_default="{}"),
    sa.Column("safe_error_code", sa.Text),
    timecol("last_check_at", True),
)
private_items = sa.Table(
    "private_telegram_items",
    metadata,
    pk(),
    sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("channel_id", sa.BigInteger, nullable=False),
    sa.Column("message_id", sa.BigInteger, nullable=False),
    sa.Column("channel_name", sa.Text, nullable=False),
    sa.Column("original_url", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("content_hash", sa.Text, nullable=False),
    timecol("published_at", True),
    timecol("first_seen_at"),
    sa.Column("read", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("saved", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("saved_note", sa.Text, nullable=False, server_default=""),
    sa.Column("summary", JSONB),
    sa.CheckConstraint(
        "char_length(saved_note) <= 4000", name="private_telegram_items_saved_note_len"
    ),
    sa.UniqueConstraint("owner_id", "channel_id", "message_id"),
)
sa.Index(
    "ix_private_items_owner_cursor",
    private_items.c.owner_id,
    private_items.c.first_seen_at.desc(),
    private_items.c.id.desc(),
)
cves = sa.Table(
    "cves",
    metadata,
    sa.Column("cve_id", sa.Text, primary_key=True),
    timecol("published_at"),
    timecol("modified_at"),
    sa.Column("summary", sa.Text, nullable=False),
    sa.Column("severity", sa.Text, nullable=False),
    sa.Column("cvss_score", sa.Numeric(4, 1)),
    sa.Column("cvss_version", sa.Text),
    sa.Column("nvd_url", sa.Text, nullable=False),
    timecol("synced_at"),
    sa.Column(
        "search_vector",
        TSVECTOR,
        sa.Computed(
            "to_tsvector('simple', coalesce(cve_id,'') || ' ' || coalesce(summary,''))",
            persisted=True,
        ),
    ),
    sa.CheckConstraint(
        "severity IN ('critical','high','medium','low','unknown')", name="cves_severity_check"
    ),
    sa.CheckConstraint("char_length(summary) <= 8000", name="cves_summary_len_check"),
)
sa.Index("ix_cves_search", cves.c.search_vector, postgresql_using="gin")
sa.Index("ix_cves_published", cves.c.published_at.desc(), cves.c.cve_id.desc())
cisa_kev = sa.Table(
    "cisa_kev",
    metadata,
    sa.Column("cve_id", sa.Text, primary_key=True),
    sa.Column("date_added", sa.Date, nullable=False),
    sa.Column("due_date", sa.Date, nullable=True),
    sa.Column("required_action", sa.Text, nullable=False),
    sa.Column("ransomware_use", sa.Text, nullable=True),
    sa.Column("vendor_project", sa.Text, nullable=True),
    sa.Column("product", sa.Text, nullable=True),
    sa.Column("vulnerability_name", sa.Text, nullable=True),
    sa.Column("short_description", sa.Text, nullable=False),
    sa.Column("source_url", sa.Text, nullable=False),
    timecol("synced_at"),
    sa.CheckConstraint(
        "ransomware_use IS NULL OR ransomware_use IN ('known', 'unknown')",
        name="cisa_kev_ransomware_check",
    ),
    sa.CheckConstraint(
        "char_length(required_action) <= 4000",
        name="cisa_kev_action_len_check",
    ),
    sa.CheckConstraint(
        "char_length(short_description) <= 4000",
        name="cisa_kev_desc_len_check",
    ),
)
sa.Index("ix_cisa_kev_date_added", cisa_kev.c.date_added.desc(), cisa_kev.c.cve_id.desc())
item_cve_mentions = sa.Table(
    "item_cve_mentions",
    metadata,
    sa.Column("item_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False),
    sa.Column("cve_id", sa.Text, nullable=False),
    sa.PrimaryKeyConstraint("item_id", "cve_id"),
)
sa.Index("ix_item_cve_mentions_cve", item_cve_mentions.c.cve_id)
watchlists = sa.Table(
    "watchlists",
    metadata,
    pk(),
    sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
    timecol("match_from"),
    timecol("paused_at", nullable=True),
    timecol("created_at"),
    sa.CheckConstraint("char_length(name) BETWEEN 1 AND 120", name="watchlists_name_len_check"),
)
sa.Index("ix_watchlists_user", watchlists.c.user_id)
watchlist_rules = sa.Table(
    "watchlist_rules",
    metadata,
    pk(),
    sa.Column(
        "watchlist_id",
        UUID,
        sa.ForeignKey("watchlists.id", ondelete="CASCADE"),
        nullable=False,
    ),
    sa.Column("rule_type", sa.Text, nullable=False),
    sa.Column("value", sa.Text, nullable=False),
    sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.CheckConstraint(
        "rule_type IN ('cve_id','vendor','product','keyword')",
        name="watchlist_rules_type_check",
    ),
    sa.CheckConstraint(
        "char_length(value) BETWEEN 1 AND 500",
        name="watchlist_rules_value_len_check",
    ),
    sa.UniqueConstraint("watchlist_id", "rule_type", "value", name="uq_watchlist_rules_dedupe"),
)
sa.Index("ix_watchlist_rules_list", watchlist_rules.c.watchlist_id)
watchlist_inbox = sa.Table(
    "watchlist_inbox",
    metadata,
    pk(),
    sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("dedupe_key", sa.Text, nullable=False),
    sa.Column("cve_id", sa.Text, nullable=True),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id", ondelete="SET NULL"), nullable=True),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("match_reasons", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("article_refs", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    timecol("read_at", nullable=True),
    timecol("created_at"),
    timecol("updated_at"),
    sa.CheckConstraint(
        "(cve_id IS NOT NULL) OR (item_id IS NOT NULL)",
        name="watchlist_inbox_identity_check",
    ),
    sa.UniqueConstraint("user_id", "dedupe_key", name="uq_watchlist_inbox_user_dedupe"),
)
sa.Index(
    "ix_watchlist_inbox_user_unread",
    watchlist_inbox.c.user_id,
    watchlist_inbox.c.read_at,
    watchlist_inbox.c.created_at.desc(),
)
saved_collections = sa.Table(
    "saved_collections",
    metadata,
    pk(),
    sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("name", sa.Text, nullable=False),
    timecol("created_at"),
    sa.CheckConstraint("char_length(name) BETWEEN 1 AND 120", name="saved_collections_name_len"),
)
sa.Index("ix_saved_collections_user", saved_collections.c.user_id)
saved_collection_items = sa.Table(
    "saved_collection_items",
    metadata,
    pk(),
    sa.Column(
        "collection_id",
        UUID,
        sa.ForeignKey("saved_collections.id", ondelete="CASCADE"),
        nullable=False,
    ),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE")),
    sa.Column("cve_id", sa.Text),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    timecol("created_at"),
    sa.CheckConstraint(
        "(item_id IS NOT NULL AND cve_id IS NULL) OR (item_id IS NULL AND cve_id IS NOT NULL)",
        name="saved_collection_items_target_check",
    ),
    sa.CheckConstraint("char_length(note) <= 4000", name="saved_collection_items_note_len"),
    sa.UniqueConstraint("collection_id", "item_id", name="uq_collection_item"),
    sa.UniqueConstraint("collection_id", "cve_id", name="uq_collection_cve"),
)
sa.Index("ix_saved_collection_items_collection", saved_collection_items.c.collection_id)
user_story_solo = sa.Table(
    "user_story_solo",
    metadata,
    sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE"), primary_key=True),
    timecol("created_at"),
)
sa.Index("ix_user_story_solo_item", user_story_solo.c.item_id)
user_story_merges = sa.Table(
    "user_story_merges",
    metadata,
    pk(),
    sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("item_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False),
    sa.Column(
        "anchor_item_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False
    ),
    timecol("created_at"),
    sa.UniqueConstraint("user_id", "item_id", name="uq_user_story_merge_item"),
)
job_dismissals = sa.Table(
    "job_dismissals",
    metadata,
    sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("job_id", UUID, sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
    timecol("dismissed_at"),
)
