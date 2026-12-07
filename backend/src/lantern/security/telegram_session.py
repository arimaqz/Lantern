"""Operator-only session files, encrypted with a separately protected local key."""

import json
import os
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def directory(owner) -> Path:
    default = Path(__file__).resolve().parents[4] / ".local/private-telegram"
    return Path(os.getenv("LANTERN_TELEGRAM_DIR", str(default))) / str(uuid.UUID(str(owner)))


def save(owner, value: dict):
    folder = directory(owner)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    key_path = folder / "session.key"
    if not key_path.exists():
        with key_path.open("xb") as output:
            key_path.chmod(0o600)
            output.write(AESGCM.generate_key(bit_length=256))
    nonce = os.urandom(12)
    encrypted = nonce + AESGCM(key_path.read_bytes()).encrypt(
        nonce, json.dumps(value).encode(), str(owner).encode()
    )
    temp = folder / "credentials.tmp"
    with temp.open("wb") as output:
        temp.chmod(0o600)
        output.write(encrypted)
    temp.replace(folder / "credentials.enc")


def load(owner):
    folder = directory(owner)
    raw = (folder / "credentials.enc").read_bytes()
    if len(raw) > 1024 * 1024:
        raise ValueError("private_session_invalid")
    return json.loads(
        AESGCM((folder / "session.key").read_bytes()).decrypt(
            raw[:12], raw[12:], str(owner).encode()
        )
    )


def remove(owner):
    # Only the fixed files for a validated owner UUID are removed; no recursive purge.
    for name in ("credentials.enc", "session.key", "credentials.tmp"):
        (directory(owner) / name).unlink(missing_ok=True)
