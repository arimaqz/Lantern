"""Personal saved collections with optional notes."""

from __future__ import annotations

import re
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import (
    cisa_kev,
    cves,
    entries,
    items,
    now,
    saved_collection_items,
    saved_collections,
)
from lantern.domain.content import PolicyError, public_url
from lantern.domain.cve import normalize_cve_id

NOTE_MAX = 4000


def _owned_collection(db, user_id: UUID, collection_id: UUID) -> dict:
    row = (
        db.execute(
            sa.select(saved_collections).where(
                saved_collections.c.id == collection_id,
                saved_collections.c.user_id == user_id,
            )
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "not_found")
    return dict(row)


def list_collections(user_id: UUID) -> list[dict]:
    with engine().connect() as db:
        rows = [
            dict(r)
            for r in db.execute(
                sa.select(
                    saved_collections,
                    sa.func.count(saved_collection_items.c.id).label("item_count"),
                )
                .outerjoin(
                    saved_collection_items,
                    saved_collection_items.c.collection_id == saved_collections.c.id,
                )
                .where(saved_collections.c.user_id == user_id)
                .group_by(saved_collections.c.id)
                .order_by(saved_collections.c.created_at)
            ).mappings()
        ]
        return rows


def create_collection(user_id: UUID, name: str) -> dict:
    cleaned = " ".join(name.split()).strip()
    if not cleaned or len(cleaned) > 120:
        raise HTTPException(422, "invalid_collection_name")
    with engine().begin() as db:
        row = (
            db.execute(
                insert(saved_collections)
                .values(user_id=user_id, name=cleaned, created_at=now())
                .returning(saved_collections)
            )
            .mappings()
            .one()
        )
        return dict(row)


def rename_collection(user_id: UUID, collection_id: UUID, name: str) -> dict:
    cleaned = " ".join(name.split()).strip()
    if not cleaned or len(cleaned) > 120:
        raise HTTPException(422, "invalid_collection_name")
    with engine().begin() as db:
        _owned_collection(db, user_id, collection_id)
        row = (
            db.execute(
                saved_collections.update()
                .where(saved_collections.c.id == collection_id)
                .values(name=cleaned)
                .returning(saved_collections)
            )
            .mappings()
            .one()
        )
        return dict(row)


def delete_collection(user_id: UUID, collection_id: UUID) -> None:
    with engine().begin() as db:
        _owned_collection(db, user_id, collection_id)
        db.execute(saved_collections.delete().where(saved_collections.c.id == collection_id))


def add_member(
    user_id: UUID,
    collection_id: UUID,
    *,
    item_id: UUID | None,
    cve_id: str | None,
    note: str = "",
) -> dict:
    note_clean = note.strip()[:NOTE_MAX]
    with engine().begin() as db:
        _owned_collection(db, user_id, collection_id)
        if item_id:
            if not db.scalar(
                sa.select(sa.literal(1)).select_from(items).where(items.c.id == item_id)
            ):
                raise HTTPException(404, "item_not_found")
            values = dict(
                collection_id=collection_id,
                item_id=item_id,
                cve_id=None,
                note=note_clean,
                created_at=now(),
            )
        elif cve_id:
            try:
                normalized = normalize_cve_id(cve_id)
            except PolicyError as exc:
                raise HTTPException(422, "invalid_cve_id") from exc
            exists = db.scalar(
                sa.select(sa.literal(1)).select_from(cves).where(cves.c.cve_id == normalized)
            ) or db.scalar(
                sa.select(sa.literal(1))
                .select_from(cisa_kev)
                .where(cisa_kev.c.cve_id == normalized)
            )
            if not exists:
                raise HTTPException(404, "cve_not_found")
            values = dict(
                collection_id=collection_id,
                item_id=None,
                cve_id=normalized,
                note=note_clean,
                created_at=now(),
            )
        else:
            raise HTTPException(422, "member_required")
        row = (
            db.execute(
                insert(saved_collection_items)
                .values(**values)
                .on_conflict_do_nothing()
                .returning(saved_collection_items)
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(409, "duplicate_member")
        return dict(row)


def collection_items(user_id: UUID, collection_id: UUID) -> list[dict]:
    with engine().connect() as db:
        _owned_collection(db, user_id, collection_id)
        rows = db.execute(
            sa.select(saved_collection_items)
            .where(saved_collection_items.c.collection_id == collection_id)
            .order_by(saved_collection_items.c.created_at)
        ).mappings()
        out: list[dict] = []
        for row in rows:
            entry = dict(row)
            if row["item_id"]:
                item = (
                    db.execute(
                        sa.select(items.c.id, items.c.title).where(items.c.id == row["item_id"])
                    )
                    .mappings()
                    .first()
                )
                if not item:
                    entry["unavailable"] = True
                else:
                    entry["title"] = item["title"]
            if row["cve_id"]:
                entry["cve_id"] = row["cve_id"]
            out.append(entry)
        return out


def remove_member(user_id: UUID, collection_id: UUID, member_id: UUID) -> None:
    with engine().begin() as db:
        _owned_collection(db, user_id, collection_id)
        deleted = db.execute(
            saved_collection_items.delete().where(
                saved_collection_items.c.id == member_id,
                saved_collection_items.c.collection_id == collection_id,
            )
        ).rowcount
        if not deleted:
            raise HTTPException(404, "not_found")


def update_member_note(user_id: UUID, collection_id: UUID, member_id: UUID, note: str) -> dict:
    note_clean = note.strip()[:NOTE_MAX]
    with engine().begin() as db:
        _owned_collection(db, user_id, collection_id)
        row = (
            db.execute(
                saved_collection_items.update()
                .where(
                    saved_collection_items.c.id == member_id,
                    saved_collection_items.c.collection_id == collection_id,
                )
                .values(note=note_clean)
                .returning(saved_collection_items)
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "not_found")
        return dict(row)


def export_markdown(user_id: UUID, collection_id: UUID) -> str:
    with engine().connect() as db:
        col = _owned_collection(db, user_id, collection_id)
        rows = db.execute(
            sa.select(saved_collection_items).where(
                saved_collection_items.c.collection_id == collection_id
            )
        ).mappings()

        def esc(text: str) -> str:
            return re.sub(r"([\\`*_{}\[\]<>()#!|])", r"\\\1", text or "")

        lines = [f"# {esc(col['name'])}", ""]
        for row in rows:
            if row["item_id"]:
                item = (
                    db.execute(
                        sa.select(items.c.title, items.c.id).where(items.c.id == row["item_id"])
                    )
                    .mappings()
                    .first()
                )
                urls = (
                    db.execute(
                        sa.select(entries.c.original_url).where(entries.c.item_id == row["item_id"])
                    )
                    .scalars()
                    .all()
                )
                if not item:
                    lines.append("- (Unavailable item)")
                    continue
                lines.append(f"## {esc(item['title'])}")
                for url in urls:
                    try:
                        lines.append(f"- {esc(public_url(url))}")
                    except PolicyError:
                        continue
            elif row["cve_id"]:
                lines.append(f"## {esc(row['cve_id'])}")
            if row["note"]:
                lines.append(esc(row["note"]))
            lines.append("")
        return "\n".join(lines).strip() + "\n"
