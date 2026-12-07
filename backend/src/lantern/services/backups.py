"""Bounded encrypted data snapshots; restore only to an empty migrated database."""

import gzip
import hashlib
import json
import os
import zlib
from datetime import datetime
from pathlib import Path
from uuid import UUID

import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.engine import Connection, Engine

from lantern.db.schema import metadata
from lantern.domain.youtube import source_identity_key

MAGIC = b"SIGNALBK1"
MAX_BYTES = 256 * 1024 * 1024
WEB_MAX_BYTES = 16 * 1024 * 1024
EXCLUDED = {"sessions", "login_attempts"}
PRIVATE = {"private_telegram_items", "private_telegram_connections"}
LEGACY_SCHEMA_REVISIONS = frozenset({"0017"})


def current_schema_revision() -> str:
    backend = Path(__file__).resolve().parents[3]
    script = ScriptDirectory.from_config(Config(str(backend / "alembic.ini")))
    head = script.get_current_head()
    if not head:
        raise RuntimeError("Alembic head is not configured")
    return head


def _expected_tables(scope: str | None) -> set[str]:
    expected = {t.name for t in metadata.tables.values()} - EXCLUDED
    if scope == "web":
        expected -= PRIVATE
    return expected


def _validate_backup_schema(data: dict) -> tuple[str, set[str]]:
    expected = _expected_tables(data.get("scope"))
    tables = set(data.get("tables", {}))
    fmt = data.get("format")
    rev = data.get("schema")
    if fmt == 1:
        if rev != "0007" or tables != expected:
            raise ValueError("Backup schema does not match this release")
        return rev, tables
    if fmt != 2 or not rev:
        raise ValueError("Unsupported backup format")
    head = current_schema_revision()
    if rev == head:
        if tables != expected:
            raise ValueError("Backup schema does not match this release")
        return rev, tables
    if rev in LEGACY_SCHEMA_REVISIONS:
        if not tables.issubset(expected):
            raise ValueError(
                f"Backup schema {rev} is incompatible with release {head}; export a new snapshot"
            )
        return rev, tables
    raise ValueError(
        f"Backup schema {rev} is incompatible with release {head}; export a new snapshot"
    )


def key(password: str, salt: bytes) -> bytes:
    if len(password) < 14:
        raise ValueError("Backup passphrase must have at least 14 characters")
    return hashlib.scrypt(
        password.encode(), salt=salt, n=32768, r=8, p=1, dklen=32, maxmem=128 * 1024 * 1024
    )


def decrypt_backup(raw: bytes, password: str, *, limit: int = MAX_BYTES) -> dict:
    if len(raw) > limit:
        raise ValueError("Backup file exceeds maximum size")
    if not raw.startswith(MAGIC) or len(raw) < len(MAGIC) + 44:
        raise ValueError("Unsupported backup format")
    salt, nonce, ciphertext = raw[9:25], raw[25:37], raw[37:]
    try:
        compressed = AESGCM(key(password, salt)).decrypt(nonce, ciphertext, MAGIC)
    except InvalidTag:
        raise ValueError("Backup authentication failed; wrong passphrase or damaged file") from None
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    plain = decoder.decompress(compressed, limit + 1)
    if len(plain) > limit or decoder.unconsumed_tail or not decoder.eof:
        raise ValueError("Backup decompression limit exceeded")
    data = json.loads(plain)
    revision, _tables = _validate_backup_schema(data)
    data["_schema_revision"] = revision
    return data


def _coerce_row(table: sa.Table, row: dict, *, schema_revision: str) -> dict:
    expected = {c.name for c in table.c if c.computed is None}
    row = dict(row)
    if table.name == "sources" and "identity_key" not in row:
        if (
            schema_revision not in LEGACY_SCHEMA_REVISIONS
            and schema_revision != current_schema_revision()
        ):
            raise ValueError("Backup is missing source identity metadata")
        row["identity_key"] = source_identity_key(row["url"], row["adapter_type"])
    if set(row) != expected:
        raise ValueError("Unexpected backup columns")
    for column in table.c:
        if row.get(column.name) is None:
            continue
        if isinstance(column.type, sa.DateTime):
            row[column.name] = datetime.fromisoformat(row[column.name])
        elif isinstance(column.type, sa.Uuid):
            row[column.name] = UUID(row[column.name])
    return row


def _insert_backup_tables(db: Connection, data: dict) -> int:
    schema_revision = (
        data.get("_schema_revision") or data.get("schema") or current_schema_revision()
    )
    restored = 0
    for table in metadata.sorted_tables:
        if table.name not in data["tables"]:
            continue
        values = [
            _coerce_row(table, dict(row), schema_revision=schema_revision)
            for row in data["tables"][table.name]
        ]
        if values:
            db.execute(table.insert(), values)
            restored += len(values)
    return restored


def backup(database: Engine, target: Path, password: str, *, web: bool = False) -> dict:
    revision = current_schema_revision()
    data: dict = {"format": 2, "schema": revision, "tables": {}}
    limit = WEB_MAX_BYTES if web else MAX_BYTES
    if web:
        data["scope"] = "web"
    excluded = EXCLUDED | PRIVATE if web else EXCLUDED
    size = 0
    with database.connect().execution_options(isolation_level="REPEATABLE READ") as db:
        with db.begin():
            db.execute(sa.text("SET TRANSACTION READ ONLY"))
            for table in metadata.sorted_tables:
                if table.name in excluded:
                    continue
                columns = [c for c in table.c if c.computed is None]
                rows = []
                for row in db.execute(
                    sa.select(*columns).execution_options(stream_results=True)
                ).mappings():
                    encoded = json.dumps(dict(row), default=str)
                    size += len(encoded.encode())
                    if size > limit:
                        raise ValueError("Snapshot exceeds the size limit; use an operator backup")
                    rows.append(json.loads(encoded))
                data["tables"][table.name] = rows
    salt, nonce = os.urandom(16), os.urandom(12)
    raw = json.dumps(data, separators=(",", ":")).encode()
    if len(raw) > limit:
        raise ValueError("Snapshot exceeds maximum size")
    encrypted = (
        MAGIC + salt + nonce + AESGCM(key(password, salt)).encrypt(nonce, gzip.compress(raw), MAGIC)
    )
    with target.open("wb") as output:
        if os.name != "nt":
            target.chmod(0o600)
        output.write(encrypted)
    return {
        "tables": len(data["tables"]),
        "rows": sum(len(r) for r in data["tables"].values()),
        "bytes": len(encrypted),
        "sha256": hashlib.sha256(encrypted).hexdigest(),
        "schema": revision,
    }


def restore(database: Engine, source: Path, password: str) -> dict:
    data = decrypt_backup(source.read_bytes(), password)
    restored = 0
    with database.begin() as db:
        names = ", ".join('"' + table.name + '"' for table in metadata.sorted_tables)
        db.execute(sa.text(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE"))
        for table in metadata.sorted_tables:
            if db.scalar(sa.select(sa.func.count()).select_from(table)):
                raise ValueError("Restore requires an empty migrated database; nothing was changed")
        restored = _insert_backup_tables(db, data)
    return {"rows": restored, "sessions_restored": 0, "schema": data.get("schema")}


def replace_restore_conn(
    db: Connection, raw: bytes, password: str, *, limit: int = MAX_BYTES
) -> dict:
    data = decrypt_backup(raw, password, limit=limit)
    table_names = ", ".join(f'"{table.name}"' for table in metadata.sorted_tables)
    if data.get("scope") == "web":
        db.execute(sa.text(f"LOCK TABLE {table_names} IN ACCESS EXCLUSIVE MODE"))
        for name in PRIVATE:
            table = metadata.tables[name]
            if db.scalar(sa.select(sa.exists(sa.select(table.c.owner_id)))):
                raise ValueError("Partial snapshot cannot replace existing private Telegram data")
    db.execute(sa.text(f"TRUNCATE {table_names} RESTART IDENTITY CASCADE"))
    restored = _insert_backup_tables(db, data)
    return {"rows": restored, "sessions_restored": 0, "schema": data.get("schema")}


def replace_restore(database: Engine, raw: bytes, password: str) -> dict:
    with database.begin() as db:
        return replace_restore_conn(db, raw, password)
