"""Local filesystem ArtifactStore with canonical path containment (AR20, DR-03C, R06)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from vieval_core.interfaces import ArtifactStore

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class ArtifactPathError(ValueError):
    """Raised when an artifact path attempts traversal or escapes root."""


@dataclass(frozen=True)
class ArtifactMetadata:
    """Metadata produced when writing an artifact to storage."""

    relative_uri: str
    content_type: str
    byte_size: int
    sha256: str


class LocalFilesystemArtifactStore(ArtifactStore):
    """Filesystem-backed ArtifactStore with strict canonical path containment."""

    def __init__(self, root_dir: str | Path) -> None:
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root_dir(self) -> Path:
        return self._root

    def _validate_segment(self, value: str, label: str) -> str:
        if not _SAFE_SEGMENT.match(value):
            raise ArtifactPathError(f"Invalid {label} path segment: {value!r}")
        return value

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

        rel_uri = f"{safe_project}/{safe_run}/{safe_artifact}.blob"
        target_path = self._resolve_contained(rel_uri)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(data)

        digest = hashlib.sha256(data).hexdigest()
        return ArtifactMetadata(
            relative_uri=rel_uri,
            content_type=content_type,
            byte_size=len(data),
            sha256=digest,
        )

    def read_bytes(self, *, relative_uri: str) -> bytes:
        target_path = self._resolve_contained(relative_uri)
        if not target_path.is_file():
            raise FileNotFoundError(f"Artifact not found: {relative_uri!r}")
        return target_path.read_bytes()
