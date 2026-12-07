"""Response contracts shared through generated OpenAPI types."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class Provenance(BaseModel):
    name: str
    original_url: str
    source_type: str


class FeedItem(BaseModel):
    visibility: Literal["public", "private"] = "public"
    id: UUID
    title: str
    excerpt: str
    first_seen_at: datetime
    published_at: datetime | None
    read: bool
    saved: bool
    saved_note: str = ""
    sources: list[Provenance]
    story_id: UUID | None = None
    story_size: int = 1
    story_source_count: int = 1
    story_updated_at: datetime | None = None


class FeedPage(BaseModel):
    items: list[FeedItem]
    next_cursor: str | None
    total: int = 0


class SummaryBody(BaseModel):
    overview: str
    key_points: list[str]
    uncertainties: list[str]
    partial: bool


class SummaryResult(BaseModel):
    id: UUID
    revision_id: UUID
    input_hash: str
    provider: str
    model_id: str
    prompt_version: str
    generated_at: datetime
    body: SummaryBody
    stale: bool
    original_urls: list[str]


class ItemDetail(BaseModel):
    visibility: Literal["public", "private"] = "public"
    id: UUID
    title: str
    text: str
    first_seen_at: datetime
    published_at: datetime | None
    read: bool
    saved: bool
    saved_note: str = ""
    sources: list[Provenance]
    summary: SummaryResult | None


class SourceSuggestion(BaseModel):
    name: str
    adapter_type: str
    url: str


class SourceResult(BaseModel):
    id: UUID
    name: str
    url: str
    enabled: bool
    archived: bool
    adapter_type: str
    health: str
    config_version: int
    interval_seconds: int
    etag: str | None
    last_modified: str | None
    next_due_at: datetime
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_new_item_at: datetime | None
    failure_count: int
    safe_error_code: str | None
    cve_mentions: bool = True


class Dashboard(BaseModel):
    total: int
    new_today: int
    saved: int
    failed_sources: int
    queued: int


class CveNewsMention(BaseModel):
    item_id: UUID
    title: str
    original_url: str
    published_at: datetime | None


class CveResult(BaseModel):
    cve_id: str
    title: str | None = None
    published_at: datetime | None = None
    modified_at: datetime | None = None
    summary: str
    severity: Literal["critical", "high", "medium", "low", "unknown"]
    cvss_score: float | None
    cvss_version: str | None
    nvd_url: str | None = None
    nvd_present: bool = True
    known_exploited: bool = False
    kev_date_added: date | None = None
    kev_due_date: date | None = None
    kev_required_action: str | None = None
    kev_ransomware_use: Literal["known", "unknown"] | None = None
    kev_source_url: str | None = None
    in_news: bool
    cited_in_summary: bool
    news_titles: list[str]
    news_mentions: list[CveNewsMention]


class CveDetail(CveResult):
    kev_vendor_project: str | None = None
    kev_product: str | None = None


class CveCatalogSourceStatus(BaseModel):
    id: str
    label: str
    total_label: str
    total: int
    health: str
    safe_error_code: str | None = None
    last_success_at: str | None = None
    checkpoint: dict | None = None


class KevSyncStatus(BaseModel):
    total: int
    checkpoint: dict
    health: str
    safe_error_code: str | None = None
    last_success_at: str | None = None


class CveSyncStatus(BaseModel):
    sources: list[CveCatalogSourceStatus]
    total: int
    checkpoint: dict
    kev: KevSyncStatus


class CvePage(BaseModel):
    items: list[CveResult]
    next_cursor: str | None
    total: int
    sync: CveSyncStatus
    exact_cve_available: str | None = None


class WatchlistRule(BaseModel):
    id: UUID
    watchlist_id: UUID
    rule_type: Literal["cve_id", "vendor", "product", "keyword"]
    value: str
    enabled: bool


class Watchlist(BaseModel):
    id: UUID
    name: str
    enabled: bool
    paused_at: datetime | None = None
    match_from: datetime
    created_at: datetime
    rule_count: int = 0


class WatchlistInboxItem(BaseModel):
    id: UUID
    dedupe_key: str
    cve_id: str | None = None
    item_id: UUID | None = None
    title: str
    match_reasons: list[dict]
    article_refs: list[dict]
    read_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    catalog_available: bool = False


class WatchlistInboxPage(BaseModel):
    items: list[WatchlistInboxItem]
    unread: int
