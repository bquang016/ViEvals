"""Unit tests for LocalFilesystemArtifactStore canonical path safety (P1-AC09)."""

from __future__ import annotations

from pathlib import Path

import pytest

from vieval_core.artifacts import (
    ArtifactIntegrityError,
    ArtifactPathError,
    ArtifactSizeLimitError,
    ArtifactValidationError,
    LocalFilesystemArtifactStore,
)


def test_artifact_write_and_read_roundtrip_and_checksum(tmp_path: Path) -> None:
    store = LocalFilesystemArtifactStore(tmp_path / "artifacts")
    payload = b'{"synthetic": true, "turn": 1}'

    meta = store.write_bytes(
        project_id="proj-1",
        run_id="run-1",
        artifact_id="art-001",
        data=payload,
        content_type="application/json",
    )
    assert meta.byte_size == len(payload)
    assert len(meta.sha256) == 64
    assert store.read_bytes(relative_uri=meta.relative_uri, expected_sha256=meta.sha256) == payload

    # Tampered blob fails checksum verification on read (F04)
    blob_path = store.root_dir / meta.relative_uri
    blob_path.write_bytes(b'{"tampered": true}')
    with pytest.raises(ArtifactIntegrityError):
        store.read_bytes(relative_uri=meta.relative_uri, expected_sha256=meta.sha256)


def test_artifact_size_limit_content_type_and_format_validation(tmp_path: Path) -> None:
    store = LocalFilesystemArtifactStore(tmp_path / "artifacts", max_bytes=64)

    with pytest.raises(ArtifactSizeLimitError):
        store.write_bytes(
            project_id="proj-1",
            run_id="run-1",
            artifact_id="art-big",
            data=b"a" * 65,
            content_type="text/plain",
        )

    for bad_ct in ("text/html", "image/svg+xml", "application/javascript"):
        with pytest.raises(ArtifactValidationError):
            store.write_bytes(
                project_id="proj-1",
                run_id="run-1",
                artifact_id="art-bad-ct",
                data=b"<script>alert(1)</script>",
                content_type=bad_ct,
            )

    # Spoofed MIME: declares application/json but body is not valid JSON
    with pytest.raises(ArtifactValidationError):
        store.write_bytes(
            project_id="proj-1",
            run_id="run-1",
            artifact_id="art-bad-json",
            data=b"<html>not json</html>",
            content_type="application/json",
        )


@pytest.mark.parametrize(
    "bad_uri",
    [
        "../outside.txt",
        "proj-1/../../etc/passwd",
        "/absolute/path.blob",
        "\\windows\\abs.blob",
    ],
)
def test_artifact_path_traversal_rejected(tmp_path: Path, bad_uri: str) -> None:
    store = LocalFilesystemArtifactStore(tmp_path / "artifacts")
    with pytest.raises(ArtifactPathError):
        store.read_bytes(relative_uri=bad_uri)


def test_artifact_invalid_segment_rejected(tmp_path: Path) -> None:
    store = LocalFilesystemArtifactStore(tmp_path / "artifacts")
    with pytest.raises(ArtifactPathError):
        store.write_bytes(
            project_id="../escape",
            run_id="run-1",
            artifact_id="art-1",
            data=b"x",
        )
