"""User-scoped watchlist CRUD and inbox reads."""

from __future__ import annotations

from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import cisa_kev, cves, now, watchlist_inbox, watchlist_rules, watchlists
from lantern.domain.content import PolicyError
from lantern.domain.watchlists import normalize_rule
from lantern.services.watchlist_matching import preview_matches


def _owned_list(db, user_id: UUID, watchlist_id: UUID) -> dict:
    row = (
        db.execute(
            sa.select(watchlists).where(
                watchlists.c.id == watchlist_id,
                watchlists.c.user_id == user_id,
            )
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "not_found")
    return dict(row)


def list_watchlists(user_id: UUID) -> list[dict]:
    with engine().connect() as db:
        rows = db.execute(
            sa.select(watchlists)
            .where(watchlists.c.user_id == user_id)
            .order_by(watchlists.c.created_at)
        ).mappings()
        out: list[dict] = []
        for row in rows:
            rule_count = db.scalar(
                sa.select(sa.func.count())
                .select_from(watchlist_rules)
                .where(watchlist_rules.c.watchlist_id == row["id"])
            )
            out.append({**dict(row), "rule_count": rule_count or 0})
        return out


def create_watchlist(user_id: UUID, name: str) -> dict:
    cleaned = " ".join(name.split()).strip()
    if not cleaned or len(cleaned) > 120:
        raise HTTPException(422, "invalid_watchlist_name")
    current = now()
    with engine().begin() as db:
        inserted = (
            db.execute(
                insert(watchlists)
                .values(
                    user_id=user_id,
                    name=cleaned,
                    enabled=True,
                    match_from=current,
                    created_at=current,
                )
                .returning(watchlists)
            )
            .mappings()
            .one()
        )
        return dict(inserted)


def update_watchlist(
    user_id: UUID, watchlist_id: UUID, *, name: str | None, enabled: bool | None
) -> dict:
    with engine().begin() as db:
        row = _owned_list(db, user_id, watchlist_id)
        values: dict = {}
        if name is not None:
            cleaned = " ".join(name.split()).strip()
            if not cleaned or len(cleaned) > 120:
                raise HTTPException(422, "invalid_watchlist_name")
            values["name"] = cleaned
        if enabled is not None:
            values["enabled"] = enabled
            if enabled and row.get("paused_at"):
                values["paused_at"] = None
                values["match_from"] = now()
            if not enabled:
                values["paused_at"] = now()
        if not values:
            return row
        updated = (
            db.execute(
                watchlists.update()
                .where(watchlists.c.id == watchlist_id)
                .values(**values)
                .returning(watchlists)
            )
            .mappings()
            .one()
        )
        return dict(updated)


def delete_watchlist(user_id: UUID, watchlist_id: UUID) -> None:
    with engine().begin() as db:
        _owned_list(db, user_id, watchlist_id)
        db.execute(watchlists.delete().where(watchlists.c.id == watchlist_id))


def add_rule(user_id: UUID, watchlist_id: UUID, rule_type: str, value: str) -> dict:
    try:
        rule = normalize_rule(rule_type, value)
    except PolicyError as exc:
        raise HTTPException(422, str(exc)) from exc
    with engine().begin() as db:
        _owned_list(db, user_id, watchlist_id)
        inserted = (
            db.execute(
                insert(watchlist_rules)
                .values(
                    watchlist_id=watchlist_id,
                    rule_type=rule.rule_type,
                    value=rule.value,
                )
                .on_conflict_do_nothing(
                    index_elements=[
                        watchlist_rules.c.watchlist_id,
                        watchlist_rules.c.rule_type,
                        watchlist_rules.c.value,
                    ]
                )
                .returning(watchlist_rules)
            )
            .mappings()
            .first()
        )
        if not inserted:
            raise HTTPException(409, "duplicate_rule")
        return dict(inserted)


def delete_rule(user_id: UUID, watchlist_id: UUID, rule_id: UUID) -> None:
    with engine().begin() as db:
        _owned_list(db, user_id, watchlist_id)
        db.execute(
            watchlist_rules.delete().where(
                watchlist_rules.c.id == rule_id,
                watchlist_rules.c.watchlist_id == watchlist_id,
            )
        )


def list_rules(user_id: UUID, watchlist_id: UUID) -> list[dict]:
    with engine().connect() as db:
        _owned_list(db, user_id, watchlist_id)
        return [
            dict(r)
            for r in db.execute(
                sa.select(watchlist_rules)
                .where(watchlist_rules.c.watchlist_id == watchlist_id)
                .order_by(watchlist_rules.c.rule_type, watchlist_rules.c.value)
            ).mappings()
        ]


def preview(user_id: UUID, watchlist_id: UUID) -> dict:
    with engine().connect() as db:
        _owned_list(db, user_id, watchlist_id)
        return preview_matches(db, user_id, watchlist_id)


def inbox_list(user_id: UUID, *, unread_only: bool, limit: int = 50) -> dict:
    if limit < 1 or limit > 100:
        raise HTTPException(422, "invalid_limit")
    with engine().connect() as db:
        stmt = (
            sa.select(watchlist_inbox)
            .where(watchlist_inbox.c.user_id == user_id)
            .order_by(watchlist_inbox.c.created_at.desc())
            .limit(limit)
        )
        if unread_only:
            stmt = stmt.where(watchlist_inbox.c.read_at.is_(None))
        rows = [dict(r) for r in db.execute(stmt).mappings()]
        cve_ids = [row["cve_id"] for row in rows if row.get("cve_id")]
        present: set[str] = set()
        if cve_ids:
            present.update(
                db.scalars(sa.select(cves.c.cve_id).where(cves.c.cve_id.in_(cve_ids))).all()
            )
            present.update(
                db.scalars(sa.select(cisa_kev.c.cve_id).where(cisa_kev.c.cve_id.in_(cve_ids))).all()
            )
        for row in rows:
            row["catalog_available"] = bool(row.get("cve_id") and row["cve_id"] in present)
        unread = db.scalar(
            sa.select(sa.func.count())
            .select_from(watchlist_inbox)
            .where(
                watchlist_inbox.c.user_id == user_id,
                watchlist_inbox.c.read_at.is_(None),
            )
        )
        return {"items": rows, "unread": unread or 0}


def inbox_mark_read(user_id: UUID, entry_id: UUID, read: bool) -> dict:
    with engine().begin() as db:
        row = (
            db.execute(
                sa.select(watchlist_inbox).where(
                    watchlist_inbox.c.id == entry_id,
                    watchlist_inbox.c.user_id == user_id,
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "not_found")
        stamped = now() if read else None
        updated = (
            db.execute(
                watchlist_inbox.update()
                .where(watchlist_inbox.c.id == entry_id)
                .values(read_at=stamped)
                .returning(watchlist_inbox)
            )
            .mappings()
            .one()
        )
        return dict(updated)
