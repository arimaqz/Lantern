"""Canonical evidence ids (evN) for anchors; numeric citation_ids for consumers."""

from __future__ import annotations


def member_evidence_id(member: dict) -> str:
    existing = member.get("evidence_id")
    if existing:
        return str(existing)
    citation = member.get("citation")
    if citation is None:
        return ""
    return f"ev{citation}"


def resolve_ref(ref: str, members: list[dict]) -> str | None:
    ref = (ref or "").strip()
    if not ref:
        return None
    by_evidence = {member_evidence_id(m): m for m in members if member_evidence_id(m)}
    by_number = {str(m["citation"]): m for m in members if m.get("citation") is not None}
    if ref in by_evidence:
        return ref
    if ref in by_number:
        return member_evidence_id(by_number[ref])
    if ref.isdigit() and ref in by_number:
        return member_evidence_id(by_number[ref])
    if ref.startswith("ev") and ref[2:].isdigit() and ref in by_evidence:
        return ref
    return None


def ref_display_label(ref: str, members: list[dict]) -> str:
    for member in members:
        if member_evidence_id(member) == ref:
            return str(member["citation"])
        if str(member.get("citation")) == ref:
            return str(member["citation"])
    if ref.startswith("ev") and ref[2:].isdigit():
        return ref[2:]
    return ref


def attach_point_refs(point: dict, evidence_ids: list[str], members: list[dict]) -> None:
    nums: list[str] = []
    evs: list[str] = []
    for eid in evidence_ids:
        if not eid or eid in evs:
            continue
        evs.append(eid)
        nums.append(ref_display_label(eid, members))
    point["evidence_ids"] = evs
    point["citation_ids"] = nums


def normalize_briefing_body(body: dict) -> dict:
    items = list(body.get("items") or [])
    for member in items:
        if not member.get("evidence_id"):
            member["evidence_id"] = member_evidence_id(member)
    for point in body.get("points") or []:
        raw = point.get("evidence_ids") or point.get("citation_ids") or []
        evidence: list[str] = []
        for ref in raw:
            resolved = resolve_ref(str(ref), items)
            if resolved and resolved not in evidence:
                evidence.append(resolved)
        if evidence:
            attach_point_refs(point, evidence, items)
    body["items"] = items
    return body
