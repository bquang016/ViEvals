"""Export FastAPI OpenAPI 3.1 schema for frontend `openapi-typescript` codegen (AR17, P1-AC11)."""

from __future__ import annotations

import json
from pathlib import Path

from vieval_backend.app import create_app
from vieval_backend.config import Settings


def main() -> None:
    app = create_app(Settings(database_url="sqlite+pysqlite:///:memory:"))
    schema = app.openapi()
    out_path = Path(__file__).resolve().parents[1] / "frontend" / "src" / "api" / "openapi.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    print(f"Exported OpenAPI schema to {out_path}")


if __name__ == "__main__":
    main()
