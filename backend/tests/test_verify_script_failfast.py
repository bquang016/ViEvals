"""Regression test for scripts/verify_phase1.ps1 fail-fast behavior (F09, FA08)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_verify_phase1_script_fails_fast_on_failing_external_command() -> None:
    pwsh = shutil.which("powershell") or shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("PowerShell not available in this environment")

    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "scripts" / "verify_phase1.ps1"
    assert script_path.is_file()

    proc = subprocess.run(  # noqa: S603
        [
            pwsh,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-SimulateFailCommand",
            "exit 42",
        ],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    combined = f"{proc.stdout}\n{proc.stderr}"
    assert proc.returncode == 42
    assert "PASSED" not in combined
    assert "GATE FAILED" in combined
