"""AES-256-GCM SecretStore implementation (L06, DR-03B — no Fernet, fail closed)."""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
from collections.abc import Collection
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from vieval_core.interfaces import SecretStore

_ENV_VAR_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,127}$")

_FORBIDDEN_ENV_EXACT: frozenset[str] = frozenset(
    {
        "VIEVALS_MASTER_KEY",
        "VIEVALS_MASTER_KEY_VERSION",
        "VIEVALS_LEGACY_MASTER_KEYS",
        "VIEVALS_DATABASE_URL",
        "VIEVALS_REDIS_URL",
        "VIEVALS_ALLOWED_ENV_SECRET_REFS",
        "POSTGRES_PASSWORD",
        "POSTGRES_USER",
        "POSTGRES_DB",
        "PGPASSWORD",
        "DATABASE_URL",
        "REDIS_URL",
        "PATH",
        "PATHEXT",
        "HOME",
        "USERPROFILE",
        "USERNAME",
        "USER",
        "SHELL",
        "COMSPEC",
        "SYSTEMROOT",
        "WINDIR",
    }
)

_FORBIDDEN_ENV_PREFIXES: tuple[str, ...] = (
    "VIEVALS_MASTER_",
    "VIEVALS_LEGACY_",
    "VIEVALS_DATABASE_",
    "VIEVALS_REDIS_",
    "POSTGRES_",
    "PG",
    "AWS_SESSION_",
)


class SecretStoreError(RuntimeError):
    """Raised when master key, AAD, decryption, or env_ref resolution fails closed."""


def mask_secret(plaintext: str) -> str:
    """Return a non-reversible masked preview of a secret."""
    cleaned = plaintext.strip()
    if len(cleaned) <= 6:
        return "••••••"
    return f"{cleaned[:3]}••••{cleaned[-4:]}"


def _is_forbidden_env_ref(name: str) -> bool:
    upper = name.upper()
    if upper in _FORBIDDEN_ENV_EXACT:
        return True
    return any(upper.startswith(prefix) for prefix in _FORBIDDEN_ENV_PREFIXES)


def _decode_aes256_key(raw_b64: str, *, label: str) -> bytes:
    if not raw_b64 or not raw_b64.strip() or raw_b64.startswith("CHANGE_ME"):
        raise SecretStoreError(f"Missing or placeholder master key for {label}")
    try:
        key_bytes = base64.urlsafe_b64decode(raw_b64.strip().encode("ascii"))
    except Exception as exc:
        raise SecretStoreError(f"Invalid base64 master key for {label}") from exc
    if len(key_bytes) != 32:
        raise SecretStoreError(f"AES-256-GCM master key for {label} must be exactly 32 bytes")
    return key_bytes


@dataclass(frozen=True)
class EncryptedSecretRecord:
    """Persisted encrypted secret blob (never contains plaintext)."""

    ciphertext_b64: str
    nonce_b64: str
    key_version: int
    masked_preview: str

    def __repr__(self) -> str:
        return (
            f"EncryptedSecretRecord(key_version={self.key_version}, "
            f"masked_preview={self.masked_preview!r})"
        )


class AesGcmSecretStore(SecretStore):
    """AES-256-GCM authenticated encryption store with AAD, random nonce, and key rotation."""

    NONCE_SIZE_BYTES = 12  # 96-bit NIST-recommended GCM nonce

    def __init__(
        self,
        *,
        active_key_b64: str,
        active_key_version: int = 1,
        legacy_keys_b64: dict[int, str] | None = None,
        allowed_env_refs: Collection[str] | None = None,
    ) -> None:
        if active_key_version < 1:
            raise SecretStoreError("active_key_version must be >= 1")
        self._active_version = active_key_version
        self._keys: dict[int, bytes] = {
            active_key_version: _decode_aes256_key(active_key_b64, label=f"v{active_key_version}")
        }
        if legacy_keys_b64:
            for ver, key_b64 in legacy_keys_b64.items():
                if ver == active_key_version:
                    continue
                self._keys[ver] = _decode_aes256_key(key_b64, label=f"legacy_v{ver}")
        # Explicit allowlist for env_ref (F03): defaults to empty (fail-closed)
        # and strips any forbidden system/master/DB env vars even if misconfigured.
        sanitized_allowlist: set[str] = set()
        if allowed_env_refs:
            for item in allowed_env_refs:
                cleaned = item.strip()
                if (
                    cleaned
                    and _ENV_VAR_NAME_RE.match(cleaned)
                    and not _is_forbidden_env_ref(cleaned)
                ):
                    sanitized_allowlist.add(cleaned)
        self._allowed_env_refs: frozenset[str] = frozenset(sanitized_allowlist)

    @classmethod
    def from_env(
        cls,
        *,
        key_env: str = "VIEVALS_MASTER_KEY",
        version_env: str = "VIEVALS_MASTER_KEY_VERSION",
        legacy_env: str = "VIEVALS_LEGACY_MASTER_KEYS",
        allowlist_env: str = "VIEVALS_ALLOWED_ENV_SECRET_REFS",
    ) -> AesGcmSecretStore:
        raw_key = os.environ.get(key_env, "")
        raw_ver = os.environ.get(version_env, "1")
        try:
            ver = int(raw_ver)
        except ValueError as exc:
            raise SecretStoreError(f"Invalid {version_env}: {raw_ver!r}") from exc

        legacy_raw = os.environ.get(legacy_env, "{}").strip() or "{}"
        try:
            parsed = json.loads(legacy_raw)
        except json.JSONDecodeError as exc:
            raise SecretStoreError(f"Invalid JSON in {legacy_env}") from exc
        if not isinstance(parsed, dict):
            raise SecretStoreError(f"{legacy_env} must be a JSON object")

        legacy_map: dict[int, str] = {}
        for k, v in parsed.items():
            legacy_map[int(k)] = str(v)

        raw_allowlist = os.environ.get(allowlist_env, "")
        allowlist = [item.strip() for item in raw_allowlist.split(",") if item.strip()]

        return cls(
            active_key_b64=raw_key,
            active_key_version=ver,
            legacy_keys_b64=legacy_map,
            allowed_env_refs=allowlist,
        )

    @property
    def active_key_version(self) -> int:
        return self._active_version

    @property
    def allowed_env_refs(self) -> frozenset[str]:
        return self._allowed_env_refs

    def encrypt_secret(self, plaintext: str, *, aad: str) -> EncryptedSecretRecord:
        if not plaintext:
            raise SecretStoreError("Plaintext secret must not be empty")
        if not aad or not aad.strip():
            raise SecretStoreError("AAD binding identifier is required")

        nonce = secrets.token_bytes(self.NONCE_SIZE_BYTES)
        aesgcm = AESGCM(self._keys[self._active_version])
        ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8"))
        return EncryptedSecretRecord(
            ciphertext_b64=base64.urlsafe_b64encode(ciphertext).decode("ascii"),
            nonce_b64=base64.urlsafe_b64encode(nonce).decode("ascii"),
            key_version=self._active_version,
            masked_preview=mask_secret(plaintext),
        )

    def decrypt_secret(self, record: EncryptedSecretRecord, *, aad: str) -> str:
        if not aad or not aad.strip():
            raise SecretStoreError("AAD binding identifier is required")
        key = self._keys.get(record.key_version)
        if key is None:
            raise SecretStoreError(f"Master key version {record.key_version} is not available")
        try:
            nonce = base64.urlsafe_b64decode(record.nonce_b64.encode("ascii"))
            ciphertext = base64.urlsafe_b64decode(record.ciphertext_b64.encode("ascii"))
            if len(nonce) != self.NONCE_SIZE_BYTES:
                raise SecretStoreError("Invalid AES-GCM nonce length")
            aesgcm = AESGCM(key)
            plaintext_bytes = aesgcm.decrypt(nonce, ciphertext, aad.encode("utf-8"))
            return plaintext_bytes.decode("utf-8")
        except InvalidTag as exc:
            raise SecretStoreError("AES-GCM authentication failed (invalid tag or AAD)") from exc
        except SecretStoreError:
            raise
        except Exception as exc:
            raise SecretStoreError("Failed to decrypt secret record") from exc

    def resolve_env_ref(self, env_var_name: str) -> str:
        cleaned = env_var_name.strip() if env_var_name else ""
        if not cleaned or not _ENV_VAR_NAME_RE.match(cleaned):
            raise SecretStoreError("Invalid environment secret reference name")
        if _is_forbidden_env_ref(cleaned) or cleaned not in self._allowed_env_refs:
            raise SecretStoreError(
                f"Environment secret reference {cleaned!r} is not in the configured allowlist"
            )
        val = os.environ.get(cleaned)
        if not val:
            raise SecretStoreError(f"Environment secret reference {cleaned!r} is not set")
        return val

    def rotate_record(self, record: EncryptedSecretRecord, *, aad: str) -> EncryptedSecretRecord:
        plaintext = self.decrypt_secret(record, aad=aad)
        return self.encrypt_secret(plaintext, aad=aad)
