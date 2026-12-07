"""Write-only X credential vault; one encryption key per replacement generation."""

import os
import re
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[4]


def social_directory() -> Path:
    return Path(os.getenv("LANTERN_SOCIAL_DIR", str(ROOT / ".local/social"))).resolve()


def vault() -> Path:
    return social_directory() / "x-credentials"


def checked_token(value: str) -> str:
    if value.lower().startswith("auth_token=") or not re.fullmatch(
        r"[A-Za-z0-9._~=-]{20,512}", value
    ):
        raise ValueError("invalid_x_token")
    return value


def store(revision: str, value: str) -> None:
    revision = str(uuid.UUID(revision))
    checked_token(value)
    folder = vault()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    ciphertext = nonce + AESGCM(key).encrypt(nonce, value.encode(), revision.encode())
    try:
        for suffix, content in (("key", key), ("enc", ciphertext)):
            target = folder / f"{revision}.{suffix}"
            with target.open("xb") as output:
                target.chmod(0o600)
                output.write(content)
    except OSError:
        for suffix in ("key", "enc"):
            (folder / f"{revision}.{suffix}").unlink(missing_ok=True)
        raise


def load(revision: str) -> str:
    revision = str(uuid.UUID(revision))
    folder = vault()
    target = folder / f"{revision}.enc"
    if target.stat().st_size > 1024:
        raise ValueError("invalid_x_credential")
    raw = target.read_bytes()
    value = (
        AESGCM((folder / f"{revision}.key").read_bytes())
        .decrypt(raw[:12], raw[12:], revision.encode())
        .decode()
    )
    return checked_token(value)


def write_runtime(value: str) -> None:
    # Docker Desktop's existing secret bind must retain its inode. Never replace
    # this path atomically: truncate/write it while holding the global worker lease.
    if value:
        checked_token(value)
    target = social_directory() / "twitter_auth_token"
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with target.open("w", encoding="utf-8") as output:
        target.chmod(0o600 if os.name == "nt" else 0o640)
        output.write(value)
        output.flush()
        os.fsync(output.fileno())


def prune(keep: str | None) -> None:
    # Called under the settings-row lock, so an uncommitted new key cannot be removed.
    for target in vault().glob("*.*"):
        if re.fullmatch(r"[0-9a-f-]{36}\.(key|enc)", target.name) and target.stem != keep:
            target.unlink(missing_ok=True)


def legacy_configured() -> bool:
    try:
        return (social_directory() / "twitter_auth_token").stat().st_size > 0
    except OSError:
        return False


def stored(revision: str) -> bool:
    revision = str(uuid.UUID(revision))
    return all((vault() / f"{revision}.{suffix}").is_file() for suffix in ("key", "enc"))
