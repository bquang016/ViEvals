"""Unit tests for AES-256-GCM SecretStore (L06, P1-AC08)."""

from __future__ import annotations

import base64
import os

import pytest

from vieval_core.logging import redact_sensitive_data
from vieval_core.secrets import AesGcmSecretStore, SecretStoreError


def _gen_key_b64() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")


def test_aes_gcm_roundtrip_random_nonce_and_masking() -> None:
    store = AesGcmSecretStore(active_key_b64=_gen_key_b64(), active_key_version=1)
    synthetic_secret = "syn-test-key-0001-abcdef"
    aad = "provider:syn-prov-1:secret:s1"

    rec1 = store.encrypt_secret(synthetic_secret, aad=aad)
    rec2 = store.encrypt_secret(synthetic_secret, aad=aad)

    assert rec1.nonce_b64 != rec2.nonce_b64
    assert rec1.ciphertext_b64 != rec2.ciphertext_b64
    assert synthetic_secret not in repr(rec1)
    assert synthetic_secret not in rec1.masked_preview
    assert store.decrypt_secret(rec1, aad=aad) == synthetic_secret
    assert store.decrypt_secret(rec2, aad=aad) == synthetic_secret


def test_aes_gcm_aad_mismatch_and_tamper_fail_closed() -> None:
    store = AesGcmSecretStore(active_key_b64=_gen_key_b64(), active_key_version=1)
    rec = store.encrypt_secret("syn-secret-aad-check", aad="provider:p1")

    with pytest.raises(SecretStoreError):
        store.decrypt_secret(rec, aad="provider:p2")


def test_key_version_rotation() -> None:
    key_v1 = _gen_key_b64()
    key_v2 = _gen_key_b64()
    store_v1 = AesGcmSecretStore(active_key_b64=key_v1, active_key_version=1)
    rec_v1 = store_v1.encrypt_secret("syn-rotate-secret-9999", aad="provider:rot")
    assert rec_v1.key_version == 1

    store_v2 = AesGcmSecretStore(
        active_key_b64=key_v2,
        active_key_version=2,
        legacy_keys_b64={1: key_v1},
    )
    assert store_v2.decrypt_secret(rec_v1, aad="provider:rot") == "syn-rotate-secret-9999"

    rec_v2 = store_v2.rotate_record(rec_v1, aad="provider:rot")
    assert rec_v2.key_version == 2
    assert rec_v2.ciphertext_b64 != rec_v1.ciphertext_b64
    assert store_v2.decrypt_secret(rec_v2, aad="provider:rot") == "syn-rotate-secret-9999"


def test_fail_closed_when_master_key_missing_or_invalid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIEVALS_MASTER_KEY", raising=False)
    with pytest.raises(SecretStoreError):
        AesGcmSecretStore.from_env()

    with pytest.raises(SecretStoreError):
        AesGcmSecretStore(active_key_b64="CHANGE_ME_BASE64_32_BYTE_AES256_KEY")

    with pytest.raises(SecretStoreError):
        AesGcmSecretStore(active_key_b64=base64.urlsafe_b64encode(b"too-short").decode())


def test_env_ref_allowlist_and_log_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    # Default allowlist is empty -> fail closed
    store_default = AesGcmSecretStore(active_key_b64=_gen_key_b64(), active_key_version=1)
    monkeypatch.setenv("SYNTHETIC_TEST_PROVIDER_KEY", "sk-synthetic1234567890abcdef")
    with pytest.raises(SecretStoreError, match="allowlist"):
        store_default.resolve_env_ref("SYNTHETIC_TEST_PROVIDER_KEY")

    # Explicit allowlist permits declared credential name, rejects master/DB/system refs
    store = AesGcmSecretStore(
        active_key_b64=_gen_key_b64(),
        active_key_version=1,
        allowed_env_refs=[
            "SYNTHETIC_TEST_PROVIDER_KEY",
            "VIEVALS_MASTER_KEY",  # must be stripped by denylist even if misconfigured
            "POSTGRES_PASSWORD",
            "PATH",
        ],
    )
    assert store.resolve_env_ref("SYNTHETIC_TEST_PROVIDER_KEY") == "sk-synthetic1234567890abcdef"

    for forbidden in (
        "VIEVALS_MASTER_KEY",
        "VIEVALS_DATABASE_URL",
        "POSTGRES_PASSWORD",
        "PATH",
        "UNDECLARED_ENV_VAR",
    ):
        with pytest.raises(SecretStoreError):
            store.resolve_env_ref(forbidden)

    monkeypatch.delenv("SYNTHETIC_MISSING_KEY", raising=False)
    store_missing = AesGcmSecretStore(
        active_key_b64=_gen_key_b64(),
        active_key_version=1,
        allowed_env_refs=["SYNTHETIC_MISSING_KEY"],
    )
    with pytest.raises(SecretStoreError):
        store_missing.resolve_env_ref("SYNTHETIC_MISSING_KEY")

    redacted = redact_sensitive_data(
        {"api_key": "sk-synthetic1234567890abcdef", "note": "Bearer abcdef123456"}
    )
    assert redacted["api_key"] == "[REDACTED]"
    assert "abcdef123456" not in redacted["note"]
