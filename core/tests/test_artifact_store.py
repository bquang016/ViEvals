"""Unit tests for LocalFilesystemArtifactStore canonical path safety (P1-AC09)."""

from __future__ import annotations

from pathlib import Path

import pytest

from vieval_core.artifacts import ArtifactPathError, LocalFilesystemArtifactStore


def test_artifact_write_and_read_roundtrip(tmp_path: Path) -> None:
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
    assert store.read_bytes(relative_uri=meta.relative_uri) == payload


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
