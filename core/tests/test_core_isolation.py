"""Verify Python Core has zero FastAPI/Starlette dependency and CLI works (P1-AC03)."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path


def test_core_source_never_imports_fastapi_or_starlette() -> None:
    core_src = Path(__file__).resolve().parents[1] / "src" / "vieval_core"
    for py_file in core_src.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(("fastapi", "starlette")), (
                        f"{py_file} imports forbidden module {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(("fastapi", "starlette")), (
                    f"{py_file} imports from forbidden module {node.module}"
                )


def test_core_cli_check_isolation_and_smoke_eval() -> None:
    # Run in a fresh Python subprocess to guarantee zero FastAPI/Starlette imports
    iso = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "vieval_core.cli", "check-isolation"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert iso.returncode == 0, iso.stderr
    iso_payload = json.loads(iso.stdout.strip())
    assert iso_payload["isolated"] is True
    assert iso_payload["forbidden_loaded"] == []

    ev = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "vieval_core.cli",
            "smoke-eval",
            "--input",
            "hello",
            "--response",
            "ViEvals ready",
            "--expected",
            "ready",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert ev.returncode == 0, ev.stderr
    eval_payload = json.loads(ev.stdout.strip())
    assert eval_payload["verdict"] == "PASS"
