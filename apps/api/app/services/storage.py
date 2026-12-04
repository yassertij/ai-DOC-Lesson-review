"""Encrypted blob store. Keys are random UUIDs, never user filenames (no path traversal)."""
import uuid
from pathlib import Path

from app.core.config import settings
from app.security.crypto import decrypt_blob, encrypt_blob

# shortcut: local disk only (profiles A/B); add an S3-compatible backend for profile C


def _path(key: str) -> Path:
    uuid.UUID(key)  # rejects anything that is not a bare UUID
    return Path(settings.storage_dir) / key


def put(data: bytes) -> tuple[str, str]:
    key = str(uuid.uuid4())
    blob, key_ref = encrypt_blob(data)
    p = _path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(blob)
    return key, key_ref


def get(key: str, key_ref: str) -> bytes:
    return decrypt_blob(_path(key).read_bytes(), key_ref)


def delete(key: str) -> None:
    _path(key).unlink(missing_ok=True)
