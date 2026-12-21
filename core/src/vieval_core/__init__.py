"""ViEvals independent Python core package (AR03 — no FastAPI/Starlette imports)."""

from vieval_core.artifacts import ArtifactMetadata, LocalFilesystemArtifactStore
from vieval_core.capabilities import AdapterCapabilities
from vieval_core.interfaces import (
    ArtifactStore,
    BaseEvaluator,
    CriterionResult,
    EvaluationContext,
    HealthCheckResult,
    ProviderAdapter,
    SecretStore,
    TargetAdapter,
    TargetInvocationResult,
)
from vieval_core.logging import (
    configure_structured_logging,
    correlation_id_ctx,
    redact_sensitive_data,
)
from vieval_core.secrets import (
    AesGcmSecretStore,
    EncryptedSecretRecord,
    SecretStoreError,
    mask_secret,
)

__all__ = [
    "AdapterCapabilities",
    "AesGcmSecretStore",
    "ArtifactMetadata",
    "ArtifactStore",
    "BaseEvaluator",
    "CriterionResult",
    "EncryptedSecretRecord",
    "EvaluationContext",
    "HealthCheckResult",
    "LocalFilesystemArtifactStore",
    "ProviderAdapter",
    "SecretStore",
    "SecretStoreError",
    "TargetAdapter",
    "TargetInvocationResult",
    "configure_structured_logging",
    "correlation_id_ctx",
    "mask_secret",
    "redact_sensitive_data",
]
