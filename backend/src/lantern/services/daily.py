"""Asynchronous synthesis of today's published reports, with validated citations."""

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import sqlalchemy as sa
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from lantern.ai.guard import guarded, plain_model_text, sanitize_feed_title, untrusted
from lantern.ai.prompts import version_for
from lantern.ai.providers import Summary, request_json
from lantern.db import engine
from lantern.db.schema import (
    briefings,
    cves,
    entries,
    items,
    jobs,
    now,
    revisions,
    sources,
    users,
)
from lantern.domain.content import PolicyError
from lantern.domain.cve import cve_headline
from lantern.domain.digest_cluster import cluster_title_digest_points, extract_cves
from lantern.jobs.cancellation import should_abort_job
from lantern.services.ai_config import selection
from lantern.services.user_prompts import effective

REPORT_AI_LIMIT = 20
CVE_AI_LIMIT = 15
_PRODUCT_BEFORE = re.compile(r"^([A-Za-z][A-Za-z0-9.+_-]{1,48}) before \d", re.I)
_PRODUCT_BEFORE_SEARCH = re.compile(r"(?<!\w)([A-Za-z][A-Za-z0-9.+_-]{1,48}) before \d", re.I)
_POINT_CITATION_LIMIT = 20

_SEVERITY_RANK = sa.case(
    (cves.c.severity == "critical", 0),
    (cves.c.severity == "high", 1),
    (cves.c.severity == "medium", 2),
    (cves.c.severity == "low", 3),
    else_=4,
)


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=2000)
    citation_ids: list[str] = Field(default_factory=list, max_length=20)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("text")
    @classmethod
    def plain(cls, value: str) -> str:
        return plain_model_text(value)

    @field_validator("citation_ids", "evidence_ids")
    @classmethod
    def citations(cls, value: list[str]) -> list[str]:
        for item in value:
            if not item or len(item) > 32 or any(char.isspace() for char in item):
                raise ValueError("invalid citation")
        return value

    @model_validator(mode="after")
    def merge_refs(self) -> "Point":
        if not self.evidence_ids and self.citation_ids:
            object.__setattr__(self, "evidence_ids", list(self.citation_ids))
        return self


class Daily(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    points: list[Point] = Field(min_length=1, max_length=24)


BRIEFING_TITLE = "Intelligence Briefing - {local_date}"


def _cve_members(
    db, start: datetime, end: datetime, citation_start: int
) -> tuple[list[dict], bool]:
    rows = (
        db.execute(
            sa.select(cves)
            .where(cves.c.published_at >= start, cves.c.published_at < end)
            .order_by(_SEVERITY_RANK, cves.c.published_at.desc(), cves.c.cve_id.desc())
            .limit(CVE_AI_LIMIT + 1)
        )
        .mappings()
        .all()
    )
    members: list[dict] = []
    for row in rows[:CVE_AI_LIMIT]:
        members.append(
            {
                "citation": str(citation_start + len(members) + 1),
                "evidence_id": f"ev{citation_start + len(members) + 1}",
                "kind": "cve",
                "cve_id": row["cve_id"],
                "title": cve_headline(row["summary"]) or row["cve_id"],
                "excerpt": row["summary"][:500],
                "urls": [row["nvd_url"]],
                "publisher_names": ["NVD"],
                "severity": row["severity"],
            }
        )
    return members, len(rows) > CVE_AI_LIMIT


def window(timezone: str, day: date | None = None) -> tuple[datetime, datetime]:
    try:
        tz = ZoneInfo(timezone)
        clock = now()
        local_now = clock.astimezone(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "invalid_timezone") from None
    if day is None:
        start_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start_local.astimezone(UTC), clock
    if day > local_now.date():
        raise HTTPException(422, "invalid_briefing_day")
    start_local = datetime(day.year, day.month, day.day, tzinfo=tz)
    if day == local_now.date():
        return start_local.astimezone(UTC), clock
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def enqueue(owner, timezone: str, mode: str = "auto", day: date | None = None) -> dict:
    window(timezone, day)
    with engine().begin() as db:
        db.execute(sa.select(users.c.id).where(users.c.id == owner).with_for_update())
        active = (
            db.execute(
                sa.select(jobs).where(
                    jobs.c.kind == "daily_summary",
                    jobs.c.owner_id == owner,
                    jobs.c.status.in_(["queued", "running"]),
                )
            )
            .mappings()
            .first()
        )
        if active:
            return dict(active)
        recent = db.scalar(
            sa.select(sa.func.count())
            .select_from(jobs)
            .where(
                jobs.c.kind == "daily_summary",
                jobs.c.owner_id == owner,
                jobs.c.run_after > now() - timedelta(minutes=15),
            )
        )
        if (recent or 0) >= 5:
            raise HTTPException(429, "daily_summary_quota")
        row = (
            db.execute(
                jobs.insert()
                .values(
                    kind="daily_summary",
                    owner_id=owner,
                    run_after=now(),
                    idempotency_key=str(uuid.uuid4()),
                    result={
                        "timezone": timezone,
                        "mode": mode,
                        **({"day": day.isoformat()} if day else {}),
                    },
                )
                .returning(jobs)
            )
            .mappings()
            .one()
        )
        return dict(row)


def process(job: dict, lock_job) -> None:
    timezone = job["result"]["timezone"]
    raw_day = job["result"].get("day")
    briefing_day = date.fromisoformat(raw_day) if raw_day else None
    start, end = window(timezone, briefing_day)
    local_date = start.astimezone(ZoneInfo(timezone)).date()
    local_now_date = now().astimezone(ZoneInfo(timezone)).date()
    partial_today = briefing_day is None or briefing_day == local_now_date
    selected_ai = selection()
    with engine().connect() as db:
        selected = (
            db.execute(
                sa.select(items)
                .where(items.c.published_at >= start, items.c.published_at < end)
                .order_by(items.c.published_at.desc(), items.c.id.desc())
                .limit(501)
            )
            .mappings()
            .all()
        )
        members: list[dict] = []
        for item in selected[:500]:
            links = (
                db.execute(sa.select(entries.c.original_url).where(entries.c.item_id == item["id"]))
                .scalars()
                .all()
            )
            revision = db.scalar(
                sa.select(revisions.c.id).where(
                    revisions.c.item_id == item["id"],
                    revisions.c.content_hash == item["content_hash"],
                )
            )
            if not links or not revision:
                raise PolicyError("missing_original_url")
            members.append(
                {
                    "citation": str(len(members) + 1),
                    "evidence_id": f"ev{len(members) + 1}",
                    "kind": "report",
                    "item_id": str(item["id"]),
                    "revision_id": str(revision),
                    "content_hash": item["content_hash"],
                    "title": item["title"],
                    "excerpt": item["text"][:500],
                    "published_at": item["published_at"],
                    "urls": sorted(set(links)),
                    "publisher_names": list(
                        db.execute(
                            sa.select(sources.c.name)
                            .join(entries)
                            .where(entries.c.item_id == item["id"])
                        ).scalars()
                    ),
                }
            )
        cve_members, cve_partial = _cve_members(db, start, end, len(members))
    if not members and not cve_members:
        raise PolicyError("no_items_today")
    if job["result"].get("mode") == "titles" or selected_ai["provider"] == "disabled":
        digest_items = members + cve_members
        publish(
            job,
            lock_job,
            start,
            end,
            timezone,
            digest_items,
            title_digest_body(
                members,
                len(selected) > 500,
                ai_unavailable=False,
                local_date=local_date,
                timezone=timezone,
                partial_today=partial_today,
                cve_members=cve_members,
                cve_partial=cve_partial,
            ),
        )
        return
    report_overlimit = len(selected) > 500
    all_members = members
    report_for_ai = members[:REPORT_AI_LIMIT]
    digest_members = report_for_ai + cve_members
    report_data = [
        {k: m[k] for k in ("citation", "evidence_id", "title", "excerpt")} for m in report_for_ai
    ]
    report_count = len(report_data)
    cve_data = [
        {
            "citation": m["citation"],
            "cve_id": m["cve_id"],
            "title": m["title"],
            "excerpt": m["excerpt"],
            "severity": m["severity"],
        }
        for m in cve_members
    ]
    system_prompt = effective(job["owner_id"], "daily")

    def publish_title_fallback(failure_code: str) -> None:
        publish(
            job,
            lock_job,
            start,
            end,
            timezone,
            digest_members,
            title_digest_body(
                all_members,
                report_overlimit,
                ai_unavailable=True,
                ai_failure_code=failure_code,
                local_date=local_date,
                timezone=timezone,
                partial_today=partial_today,
                cve_members=cve_members,
                cve_partial=cve_partial,
            ),
        )

    try:
        body = request_json(
            [
                {"role": "system", "content": guarded(system_prompt)},
                {
                    "role": "user",
                    "content": untrusted(
                        {
                            "report_count": report_count,
                            "cve_count": len(cve_data),
                            "reports": report_data,
                            "cves": cve_data,
                        }
                    ),
                },
            ],
            Daily,
            selected_ai["provider"],
            selected_ai["model"],
            cancel_check=lambda: should_abort_job(job),
        )
    except PolicyError as exc:
        if str(exc) == "cancelled":
            raise
        publish_title_fallback(_inference_failure_code(exc))
        return
    except (httpx.HTTPError, OSError, ValueError) as exc:
        publish_title_fallback(_inference_failure_code(exc))
        return
    allowed = {m["evidence_id"] for m in digest_members}
    cite_map = {m["citation"]: m["evidence_id"] for m in digest_members}
    for point in body["points"]:
        raw_refs = point.get("evidence_ids") or point.get("citation_ids") or []
        refs = [cite_map.get(ref, ref) for ref in raw_refs]
        if not refs or not set(refs) <= allowed:
            raise PolicyError("invalid_briefing_citation")
        from lantern.services.briefing_refs import attach_point_refs

        attach_point_refs(point, list(refs), digest_members)
    try:
        for point in body["points"]:
            Summary.plain_text(point["text"])
        reports_by_evidence = {m["evidence_id"]: m for m in report_for_ai}
        split = _split_unrelated_merged_points(body["points"], reports_by_evidence, digest_members)
        omitted = _cover_omitted_reports(body["points"], report_for_ai)
        cve_fills = _cover_omitted_cves(body["points"], cve_members, digest_members)
        product_merges, citation_spills, merge_truncated = _merge_same_product_points(
            body["points"], digest_members
        )
        partial = report_overlimit or len(members) > REPORT_AI_LIMIT or cve_partial
        body.update(
            kind="daily_summary",
            items=digest_members,
            partial=partial,
            coverage=_ai_coverage(
                timezone,
                local_date,
                partial_today,
                len(report_for_ai),
                len(cve_members),
                len(members) > REPORT_AI_LIMIT,
                cve_partial,
                omitted,
                split,
                cve_fills,
                product_merges,
                citation_spills,
                merge_truncated,
            ),
            provider=selected_ai["provider"],
            model_id=selected_ai["model"],
            prompt_version=version_for("daily", system_prompt),
            timezone=timezone,
        )
    except (ValueError, PolicyError) as exc:
        if isinstance(exc, PolicyError) and str(exc) == "cancelled":
            raise
        code = (
            _inference_failure_code(exc)
            if isinstance(exc, PolicyError)
            else "invalid_provider_response"
        )
        publish_title_fallback(code)
        return
    publish(job, lock_job, start, end, timezone, digest_members, body)


def _day_phrase(local_date: date, *, partial_today: bool, timezone: str) -> str:
    if partial_today:
        return f"reports published since local midnight in {timezone}"
    return f"reports published on {local_date} in {timezone}"


def _cover_omitted_cves(points: list[dict], cves: list[dict], digest_members: list[dict]) -> int:
    """Do not publish a briefing that cites reports but silently skips catalog CVEs."""
    if not cves:
        return 0
    from lantern.services.briefing_refs import attach_point_refs

    cited: set[str] = set()
    for point in points:
        cited.update(point.get("evidence_ids") or [])
        for num in point.get("citation_ids") or []:
            for row in cves:
                if str(row["citation"]) == str(num):
                    cited.add(row["evidence_id"])
    omitted = [row for row in cves if row["evidence_id"] not in cited]
    if not omitted:
        return 0
    parts = []
    evidence_ids: list[str] = []
    for row in omitted:
        parts.append(_cve_list_fragment(row))
        evidence_ids.append(row["evidence_id"])
    text = plain_model_text("NVD published: " + ", ".join(parts) + ".")
    row = {"text": text, "source": "catalog"}
    attach_point_refs(row, evidence_ids, digest_members)
    points.append(row)
    return len(omitted)


def _cover_omitted_reports(points: list[dict], reports: list[dict]) -> int:
    """Keep a model briefing, but do not publish one that silently skips reports."""
    from lantern.services.briefing_refs import attach_point_refs

    cited: set[str] = set()
    for point in points:
        cited.update(point.get("evidence_ids") or [])
        for num in point.get("citation_ids") or []:
            for report in reports:
                if str(report["citation"]) == str(num):
                    cited.add(report["evidence_id"])
    added = 0
    for report in reports:
        evidence_id = report["evidence_id"]
        if evidence_id in cited:
            continue
        text = _title_sentence(report["title"])
        row = {"text": text, "source": "title"}
        attach_point_refs(row, [evidence_id], reports)
        points.append(row)
        cited.add(evidence_id)
        added += 1
    return added


def _product_key(*texts: str) -> str | None:
    """NVD-style opener: 'GPAC before 26.07.0' names one product."""
    for text in texts:
        cleaned = " ".join((text or "").split())
        match = _PRODUCT_BEFORE.match(cleaned)
        if match:
            return match.group(1).casefold()
        match = _PRODUCT_BEFORE_SEARCH.search(cleaned)
        if match:
            return match.group(1).casefold()
    return None


def _product_label(member: dict) -> str:
    for text in (member.get("title"), member.get("excerpt")):
        cleaned = " ".join((text or "").split())
        match = _PRODUCT_BEFORE.match(cleaned) or _PRODUCT_BEFORE_SEARCH.search(cleaned)
        if match:
            return match.group(1)
    return "This product"


def _cve_list_fragment(row: dict) -> str:
    severity = (row.get("severity") or "unknown").replace("_", " ")
    product = _product_label(row)
    if product != "This product":
        return f"{row['cve_id']} ({severity}, {product})"
    title = " ".join((row.get("title") or "").split())
    if title and title != row.get("cve_id"):
        snippet = title if len(title) <= 72 else title[:69].rstrip() + "..."
        return f"{row['cve_id']} ({severity}; {snippet})"
    return f"{row['cve_id']} ({severity})"


def _dedupe_ids(ids: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for eid in ids:
        if eid in seen:
            continue
        seen.add(eid)
        out.append(eid)
    return out


def _member_product(member: dict) -> str | None:
    return _product_key(member.get("title", ""), member.get("excerpt", ""))


def _cited_members(point: dict, digest_members: list[dict]) -> list[dict]:
    by_evidence = {member["evidence_id"]: member for member in digest_members}
    by_citation = {str(member["citation"]): member for member in digest_members}
    found: list[dict] = []
    seen: set[str] = set()
    for ref in point.get("evidence_ids") or point.get("citation_ids") or []:
        member = by_evidence.get(ref) or by_citation.get(str(ref))
        if not member or member["evidence_id"] in seen:
            continue
        seen.add(member["evidence_id"])
        found.append(member)
    return found


def _shared_product(members: list[dict]) -> str | None:
    if len(members) < 1:
        return None
    keys = [_member_product(member) for member in members]
    if any(key is None for key in keys):
        return None
    if len(set(keys)) != 1:
        return None
    return keys[0]


def _merge_same_product_points(
    points: list[dict], digest_members: list[dict]
) -> tuple[int, int, bool]:
    """One briefing bullet per product, even when the model split that product."""
    from lantern.services.briefing_refs import attach_point_refs

    groups: dict[str, list[int]] = {}
    for index, point in enumerate(points):
        key = _shared_product(_cited_members(point, digest_members))
        if key:
            groups.setdefault(key, []).append(index)
    merge_at = {index for indexes in groups.values() if len(indexes) > 1 for index in indexes}
    if not merge_at:
        return 0, 0, False
    consumed: set[int] = set()
    merged: list[dict] = []
    combined = 0
    citation_spills = 0
    merge_truncated = False
    for index, point in enumerate(points):
        if index in consumed:
            continue
        key = _shared_product(_cited_members(point, digest_members))
        indexes = groups.get(key or "", [])
        if key and len(indexes) > 1 and index == indexes[0]:
            texts = []
            evidence: list[str] = []
            for group_index in indexes:
                consumed.add(group_index)
                texts.append(points[group_index]["text"].strip())
                for member in _cited_members(points[group_index], digest_members):
                    evidence.append(member["evidence_id"])
            evidence = _dedupe_ids(evidence)
            text = " ".join(texts)
            if len(text) > 2000:
                merge_truncated = True
                text = text[:1997].rstrip() + "..."
            main_text = plain_model_text(text)
            label = _product_label(_cited_members(points[indexes[0]], digest_members)[0])
            for chunk_index in range(0, len(evidence), _POINT_CITATION_LIMIT):
                chunk = evidence[chunk_index : chunk_index + _POINT_CITATION_LIMIT]
                if chunk_index == 0:
                    bullet_text = main_text
                else:
                    part = chunk_index // _POINT_CITATION_LIMIT + 1
                    bullet_text = plain_model_text(
                        f"Additional {label} citations from the same product (part {part})."
                    )
                row = {"text": bullet_text, "source": "model"}
                attach_point_refs(row, chunk, digest_members)
                merged.append(row)
            if len(evidence) > _POINT_CITATION_LIMIT:
                citation_spills += (len(evidence) - 1) // _POINT_CITATION_LIMIT
            combined += len(indexes) - 1
            continue
        merged.append(point)
    points[:] = merged
    return combined, citation_spills, merge_truncated


def _reports_share_cve(evidence_ids: list[str], reports_by_evidence: dict[str, dict]) -> bool:
    sets = [
        extract_cves(
            reports_by_evidence[eid]["title"],
            reports_by_evidence[eid].get("excerpt", ""),
        )
        for eid in evidence_ids
        if eid in reports_by_evidence
    ]
    if any(not cves for cves in sets):
        return False
    shared = sets[0]
    for cve_set in sets[1:]:
        shared &= cve_set
    return bool(shared)


def _split_unrelated_merged_points(
    points: list[dict],
    reports_by_evidence: dict[str, dict],
    digest_members: list[dict],
) -> int:
    """Do not let one AI sentence stand in for unrelated reports."""
    expanded: list[dict] = []
    demoted = 0
    for point in points:
        ids = point.get("evidence_ids") or point.get("citation_ids") or []
        report_ids = [cid for cid in ids if cid in reports_by_evidence]
        same_product = _shared_product(
            [reports_by_evidence[eid] for eid in report_ids if eid in reports_by_evidence]
        )
        keep = (
            len(report_ids) <= 1
            or _reports_share_cve(report_ids, reports_by_evidence)
            or same_product
        )
        if keep:
            expanded.append(point)
            continue
        from lantern.services.briefing_refs import attach_point_refs

        for evidence_id in report_ids:
            merged_evidence = [evidence_id]
            row = {
                "text": _title_sentence(reports_by_evidence[evidence_id]["title"]),
                "source": "title",
            }
            attach_point_refs(row, merged_evidence, digest_members)
            expanded.append(row)
        demoted += len(report_ids)
    points[:] = expanded
    return demoted


def _title_sentence(title: str) -> str:
    cleaned = sanitize_feed_title(title)
    if len(cleaned) > 240:
        cleaned = cleaned[:237].rstrip() + "..."
    sentence = (
        f"Also published: {cleaned}" if cleaned else "Also published: a report with no title."
    )
    return plain_model_text(sentence)


def _ai_coverage(
    timezone: str,
    local_date: date,
    partial_today: bool,
    report_count: int,
    cve_count: int,
    over_report_limit: bool,
    cve_partial: bool,
    title_fills: int = 0,
    split_fills: int = 0,
    cve_fills: int = 0,
    product_merges: int = 0,
    citation_spills: int = 0,
    merge_truncated: bool = False,
) -> str:
    window_text = (
        f"Published since local midnight in {timezone}"
        if partial_today
        else f"Published on {local_date} in {timezone}"
    )
    parts = [f"{window_text}; undated reports excluded."]
    if report_count:
        parts.append(f"AI read excerpts from {report_count} intelligence reports")
    if cve_count:
        parts.append(f"and {cve_count} NVD CVE records published in the same window")
    text = " ".join(parts) + "."
    if over_report_limit:
        text += " More reports were omitted by the 20-report limit."
    if cve_partial:
        text += f" More CVEs were omitted by the {CVE_AI_LIMIT}-record limit."
    if not over_report_limit and not cve_partial:
        text += " Source outages and late arrivals may reduce coverage."
    if title_fills:
        text += f" {title_fills} report(s) were listed from their titles only (not AI prose)."
    if split_fills:
        text += f" {split_fills} report(s) were split out of over-merged AI points."
    if cve_fills:
        text += f" {cve_fills} CVE record(s) were listed from NVD metadata only (not AI prose)."
    if product_merges:
        text += " Points that repeated the same product were combined."
    if citation_spills:
        text += (
            f" {citation_spills} extra point(s) carry additional citations for a merged product."
        )
    if merge_truncated:
        text += " One merged product point was shortened; citations still list every source."
    return text


_DIGEST_FAILURE_PHRASES: dict[str, str] = {
    "ai_timeout": "The local model did not respond in time.",
    "dependency_unavailable": "The local AI service could not be reached.",
    "ai_disabled": "AI is not configured.",
    "ai_request_rejected_check_model": "The local server rejected the request.",
    "invalid_provider_response": "The local model returned an invalid result.",
    "ai_output_truncated": "The model reached its output limit.",
    "ai_empty_response": "The local model returned an empty answer.",
    "invalid_briefing_citation": "Model output could not be matched to sources.",
}


def _inference_failure_code(exc: BaseException) -> str:
    if isinstance(exc, PolicyError):
        code = str(exc)
        return code if code else "invalid_provider_response"
    if isinstance(exc, httpx.TimeoutException):
        return "ai_timeout"
    if isinstance(exc, (httpx.HTTPError, OSError)):
        return "dependency_unavailable"
    return "invalid_provider_response"


def _append_cve_catalog_point(
    points: list[dict], cve_members: list[dict], digest_members: list[dict]
) -> None:
    if not cve_members:
        return
    from lantern.services.briefing_refs import attach_point_refs

    parts = [_cve_list_fragment(row) for row in cve_members]
    evidence_ids = [row["evidence_id"] for row in cve_members]
    text = plain_model_text("NVD published: " + ", ".join(parts) + ".")
    row = {"text": text, "source": "catalog"}
    attach_point_refs(row, evidence_ids, digest_members)
    points.append(row)


def title_digest_body(
    members: list[dict],
    partial: bool,
    *,
    ai_unavailable: bool,
    local_date: date,
    timezone: str,
    partial_today: bool,
    cve_members: list[dict] | None = None,
    cve_partial: bool = False,
    ai_failure_code: str | None = None,
) -> dict:
    cves = cve_members or []
    digest_members = members + cves
    points = cluster_title_digest_points(members)
    _append_cve_catalog_point(points, cves, digest_members)
    grouping = (
        "Titles grouped only when a CVE matches or titles are near-duplicates "
        "(heuristic, not a confirmed same-event judgment)."
    )
    day_text = _day_phrase(local_date, partial_today=partial_today, timezone=timezone)
    if ai_unavailable:
        reason = _DIGEST_FAILURE_PHRASES.get(ai_failure_code or "", "AI synthesis was unavailable.")
        coverage = f"{reason} Title-only digest of {day_text}; undated reports excluded. {grouping}"
    else:
        coverage = (
            f"Title-only digest of {day_text}; undated reports excluded. No AI was used. {grouping}"
        )
    if cves:
        coverage += (
            f" {len(cves)} NVD CVE record(s) from today's window appear in the catalog line below."
        )
    if cve_partial:
        coverage += f" More CVEs were omitted by the {CVE_AI_LIMIT}-record limit."
    return {
        "kind": "title_digest",
        "points": points,
        "partial": partial,
        "coverage": coverage,
        "provider": "none",
        "model_id": "",
        "prompt_version": "titles-v2",
    }


def publish(job, lock_job, start, end, timezone, members, body):
    from lantern.services.briefing_refs import normalize_briefing_body

    normalize_briefing_body(body)
    body.update(items=members, timezone=timezone, time_basis="publication")
    for member in members:
        member.pop("published_at", None)
    if body["kind"] == "title_digest":
        # Do not label or export source excerpts as generated summaries.
        for member in members:
            member["excerpt"] = ""
    with engine().begin() as db:
        if not lock_job(db, job):
            return
        identity = db.scalar(
            briefings.insert()
            .values(
                owner_id=job["owner_id"],
                title=BRIEFING_TITLE.format(local_date=start.astimezone(ZoneInfo(timezone)).date()),
                window_start=start,
                window_end=end,
                created_at=now(),
                body=body,
            )
            .returning(briefings.c.id)
        )
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(status="succeeded", finished_at=now(), result={"briefing_id": str(identity)})
        )
