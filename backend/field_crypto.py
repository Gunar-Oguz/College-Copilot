"""
Application-level encryption for the most sensitive student profile fields (GPA, SAT, ACT, family
income, budget), so a database dump, a backup or a leaked read-only connection doesn't reveal them.

Key: PROFILE_ENCRYPTION_KEY, any random secret of at least 32 characters (generate one with
    python -c "import secrets; print(secrets.token_urlsafe(48))"
and keep a copy in the team's password manager: without it, encrypted profiles can't be read).
The 256-bit AES key is derived from it with HKDF-SHA256.

Rotation: put the new secret in PROFILE_ENCRYPTION_KEY and the old one(s) in
PROFILE_ENCRYPTION_OLD_KEYS (comma-separated). Old values still decrypt, and the startup migration
(pro_features.migrate_profile_encryption) re-encrypts every profile with the new key. Remove the old key
after the next deploy has logged "re-encrypted".

Format of a stored value: "enc:v1:<key id>:<base64url(nonce || AES-256-GCM ciphertext)>". The user id
and field name are bound in as associated data, so a ciphertext copied to another user's row or another
column fails to decrypt instead of showing someone else's numbers.

No key (local development): values are stored as before, in plain columns. In production (APP_URL is
https, or running on Render) a missing key is logged as an error at startup, so it can't go unnoticed.
"""

import base64
import hashlib
import json
import logging
import os

logger = logging.getLogger(__name__)

PREFIX = "enc:v1:"
MIN_SECRET_CHARS = 32
_HKDF_INFO = b"collegecopilot-profile-fields-v1"


class DecryptError(Exception):
    """A value can't be decrypted with the configured keys (wrong key, edited or moved ciphertext)."""


def _aesgcm():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # only needed when a key is set

    return AESGCM


def _derive(secret: str) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_HKDF_INFO).derive(secret.encode())


def _key_id(key: bytes) -> str:
    return hashlib.sha256(b"key-id:" + key).hexdigest()[:8]


def _secrets() -> list[str]:
    current = os.getenv("PROFILE_ENCRYPTION_KEY", "").strip()
    old = [s.strip() for s in os.getenv("PROFILE_ENCRYPTION_OLD_KEYS", "").split(",") if s.strip()]
    return ([current] if current else []) + old


def keys() -> list[tuple[str, bytes]]:
    """[(key id, AES key)], current key first. Raises ValueError for a secret that is too short."""
    found = []
    for secret in _secrets():
        if len(secret) < MIN_SECRET_CHARS:
            raise ValueError(f"PROFILE_ENCRYPTION_KEY values must be at least {MIN_SECRET_CHARS} characters")
        key = _derive(secret)
        found.append((_key_id(key), key))
    return found


def enabled() -> bool:
    return bool(os.getenv("PROFILE_ENCRYPTION_KEY", "").strip())


def current_key_id() -> str | None:
    found = keys() if enabled() else []
    return found[0][0] if found else None


def is_encrypted(value) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def _aad(user_id: str, field: str) -> bytes:
    return f"{user_id}\x1f{field}".encode()


def encrypt_json(value, user_id: str, field: str) -> str:
    """Encrypt any JSON-serialisable value with the current key."""
    found = keys()
    if not enabled() or not found:
        raise ValueError("PROFILE_ENCRYPTION_KEY is not set")
    key_id, key = found[0]
    nonce = os.urandom(12)
    sealed = _aesgcm()(key).encrypt(nonce, json.dumps(value, separators=(",", ":")).encode(), _aad(user_id, field))
    return f"{PREFIX}{key_id}:{base64.urlsafe_b64encode(nonce + sealed).decode().rstrip('=')}"


def decrypt_json(token: str, user_id: str, field: str):
    """The value encrypt_json() sealed, or DecryptError. The message never includes the value."""
    if not is_encrypted(token):
        raise DecryptError("not an encrypted value")
    try:
        key_id, body = token[len(PREFIX):].split(":", 1)
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
    except ValueError as exc:
        raise DecryptError("malformed encrypted value") from exc
    for kid, key in keys():
        if kid != key_id:
            continue
        try:
            return json.loads(_aesgcm()(key).decrypt(raw[:12], raw[12:], _aad(user_id, field)))
        except Exception as exc:  # InvalidTag: wrong key, edited ciphertext, or another user's row
            raise DecryptError("value doesn't match its key, user or field") from exc
    raise DecryptError(f"no configured key with id {key_id}")


def check_config(production: bool) -> None:
    """At startup: fail fast on a bad key; in production, log loudly when there is none."""
    keys()  # raises ValueError for a short secret
    if enabled():
        logger.info("Profile encryption: on (key %s)", current_key_id())
    elif production:
        logger.error("PROFILE_ENCRYPTION_KEY is not set: student profiles (GPA, scores, income, budget) are "
                     "stored without application-level encryption. See docs/SECURITY.md.")
