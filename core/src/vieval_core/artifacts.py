"""Local filesystem ArtifactStore with canonical path containment (AR20, DR-03C, R06, F04)."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from vieval_core.interfaces import ArtifactStore

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

DEFAULT_MAX_ARTIFACT_BYTES = 10 * 1024 * 1024  # 10 MiB

ALLOWED_ARTIFACT_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "application/json",
        "application/x-ndjson",
        "text/plain",
        "text/csv",
        "application/octet-stream",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
)

CONTENT_TYPE_EXTENSIONS: dict[str, str] = {
    "application/json": ".json",
    "application/x-ndjson": ".jsonl",
    "text/plain": ".txt",
    "text/csv": ".csv",
    "application/octet-stream": ".bin",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
}


class ArtifactPathError(ValueError):
    """Raised when an artifact path attempts traversal or escapes root."""


class ArtifactValidationError(ValueError):
    """Raised when artifact payload violates size, content-type, or format policy."""


class ArtifactSizeLimitError(ArtifactValidationError):
    """Raised when artifact payload exceeds the configured maximum byte size."""


class ArtifactIntegrityError(RuntimeError):
    """Raised when stored artifact bytes fail SHA-256 checksum verification on read."""


@dataclass(frozen=True)
class ArtifactMetadata:
    """Metadata produced when writing an artifact to storage."""

    relative_uri: str
    content_type: str
    byte_size: int
    sha256: str


class LocalFilesystemArtifactStore(ArtifactStore):
    """Filesystem-backed ArtifactStore with strict canonical path containment and validation."""

    def __init__(
        self,
        root_dir: str | Path,
        *,
        max_bytes: int = DEFAULT_MAX_ARTIFACT_BYTES,
        allowed_content_types: Collection[str] = ALLOWED_ARTIFACT_CONTENT_TYPES,
    ) -> None:
        if max_bytes < 1:
            raise ValueError("max_bytes must be >= 1")
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        self._max_bytes = max_bytes
        self._allowed_content_types = frozenset(
            ct.split(";", 1)[0].strip().lower() for ct in allowed_content_types if ct.strip()
        )

    @property
    def root_dir(self) -> Path:
        return self._root

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    @property
    def allowed_content_types(self) -> frozenset[str]:
        return self._allowed_content_types

    def _validate_segment(self, value: str, label: str) -> str:
        if not _SAFE_SEGMENT.match(value):
            raise ArtifactPathError(f"Invalid {label} path segment: {value!r}")
        return value

    def _validate_content(self, data: bytes, content_type: str) -> str:
        if not data:
            raise ArtifactValidationError("Artifact payload must not be empty.")
        if len(data) > self._max_bytes:
            raise ArtifactSizeLimitError(
                f"Artifact exceeds maximum allowed size of {self._max_bytes} bytes."
            )

        normalized_ct = content_type.split(";", 1)[0].strip().lower()
        if normalized_ct not in self._allowed_content_types:
            raise ArtifactValidationError(
                f"Content type {normalized_ct!r} is not permitted for artifacts."
            )

        # Validate content structure rather than blindly trusting client-supplied MIME type.
        if normalized_ct == "application/json":
            try:
                json.loads(data.decode("utf-8"))
            except Exception as exc:
                raise ArtifactValidationError(
                    "Artifact declared as application/json is not valid UTF-8 JSON."
                ) from exc
        elif normalized_ct in {"text/plain", "text/csv", "application/x-ndjson"}:
            try:
                decoded = data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ArtifactValidationError(
                    f"Artifact declared as {normalized_ct} is not valid UTF-8 text."
                ) from exc
            if normalized_ct == "application/x-ndjson":
                for line in decoded.splitlines():
                    if line.strip():
                        try:
                            json.loads(line)
                        except json.JSONDecodeError as exc:
                            raise ArtifactValidationError(
                                "Artifact declared as application/x-ndjson has invalid JSON line."
                            ) from exc

        elif (
            normalized_ct
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ):
            if not data.startswith(b"PK\x03\x04"):
                raise ArtifactValidationError(
                    "Artifact declared as .xlsx is not a valid OpenXML ZIP archive."
                )

        return normalized_ct

    def _resolve_contained(self, relative_uri: str) -> Path:
        if (
            not relative_uri
            or relative_uri.startswith(("/", "\\"))
            or ".." in Path(relative_uri).parts
        ):
            raise ArtifactPathError(f"Path traversal or absolute path rejected: {relative_uri!r}")
        candidate = (self._root / relative_uri).resolve()
        try:
            candidate.relative_to(self._root)
        except ValueError as exc:
            raise ArtifactPathError(
                f"Artifact path escapes storage root: {relative_uri!r}"
            ) from exc
        return candidate

    def write_bytes(
        self,
        *,
        project_id: str,
        run_id: str,
        artifact_id: str,
        data: bytes,
        content_type: str = "application/json",
    ) -> ArtifactMetadata:
        safe_project = self._validate_segment(project_id, "project_id")
        safe_run = self._validate_segment(run_id, "run_id")
        safe_artifact = self._validate_segment(artifact_id, "artifact_id")
        normalized_ct = self._validate_content(data, content_type)

        rel_uri = f"{safe_project}/{safe_run}/{safe_artifact}.blob"
        target_path = self._resolve_contained(rel_uri)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(data)

        digest = hashlib.sha256(data).hexdigest()
        return ArtifactMetadata(
            relative_uri=rel_uri,
            content_type=normalized_ct,
            byte_size=len(data),
            sha256=digest,
        )

    def read_bytes(self, *, relative_uri: str, expected_sha256: str | None = None) -> bytes:
        target_path = self._resolve_contained(relative_uri)
        if not target_path.is_file():
            raise FileNotFoundError(f"Artifact not found: {relative_uri!r}")
        data = target_path.read_bytes()
        if expected_sha256 is not None:
            actual_sha256 = hashlib.sha256(data).hexdigest()
            if not hmac.compare_digest(actual_sha256, expected_sha256):
                raise ArtifactIntegrityError(f"Artifact checksum mismatch for {relative_uri!r}.")
        return data
