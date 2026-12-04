"""Envelope encryption (spec §4.2, §11.2): a fresh data key per file version, wrapped by the
master key. AES-256-GCM, unique 96-bit nonce per encryption."""
import base64
import hashlib
import hmac
import os
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings


def _master() -> bytes:
    key = base64.b64decode(settings.master_key or "")
    if len(key) != 32:
        raise RuntimeError("MASTER_KEY must be 32 bytes, base64-encoded")
    return key


def encrypt_blob(data: bytes) -> tuple[bytes, str]:
    """Returns (nonce+ciphertext, key_ref). key_ref = 'v<version>:<b64 nonce+wrapped key>'."""
    dek = AESGCM.generate_key(256)
    n1, n2 = os.urandom(12), os.urandom(12)
    blob = n1 + AESGCM(dek).encrypt(n1, data, None)
    wrapped = n2 + AESGCM(_master()).encrypt(n2, dek, None)
    return blob, f"v{settings.master_key_version}:{base64.b64encode(wrapped).decode()}"


def decrypt_blob(blob: bytes, key_ref: str) -> bytes:
    # shortcut: only the current master key version is loaded; add a keyring for rotation (spec §11.2)
    _, wrapped_b64 = key_ref.split(":", 1)
    wrapped = base64.b64decode(wrapped_b64)
    dek = AESGCM(_master()).decrypt(wrapped[:12], wrapped[12:], None)
    return AESGCM(dek).decrypt(blob[:12], blob[12:], None)


def _sig_key() -> bytes:
    return hashlib.sha256(b"docuai-download-url" + _master()).digest()


def sign(payload: str, ttl: int) -> str:
    exp = int(time.time()) + ttl
    msg = f"{payload}.{exp}"
    mac = hmac.new(_sig_key(), msg.encode(), hashlib.sha256).hexdigest()
    return f"{msg}.{mac}"


def unsign(token: str) -> str | None:
    try:
        payload, exp, mac = token.rsplit(".", 2)
        good = hmac.new(_sig_key(), f"{payload}.{exp}".encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(mac, good) and int(exp) >= time.time():
            return payload
    except ValueError:
        pass
    return None


def encrypt_secret(secret: str, aad: str) -> tuple[str, str, int]:
    """API keys (spec §11.2). aad binds the ciphertext to its row so it cannot be swapped."""
    nonce = os.urandom(12)
    ct = AESGCM(_master()).encrypt(nonce, secret.encode(), aad.encode())
    return base64.b64encode(ct).decode(), base64.b64encode(nonce).decode(), settings.master_key_version


def decrypt_secret(ct_b64: str, nonce_b64: str, aad: str) -> str:
    return AESGCM(_master()).decrypt(base64.b64decode(nonce_b64), base64.b64decode(ct_b64),
                                     aad.encode()).decode()
