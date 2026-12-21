# Manual Quality Gates Script for Phase 1 Foundation (DEV04, DEV05, DEV07, P1-AC14)
$ErrorActionPreference = "Stop"

Write-Host "=== 1. Ruff Format & Lint ==="
uv run ruff format --check core backend worker scripts
uv run ruff check core backend worker scripts

Write-Host "=== 2. Python Static Typecheck (mypy) ==="
uv run mypy core/src backend/src worker/src

Write-Host "=== 3. Pytest (Core + Backend + Worker) ==="
uv run pytest -v

Write-Host "=== 4. Core CLI Isolation Smoke ==="
uv run vieval-core check-isolation

Write-Host "=== 5. Export OpenAPI & Generate TypeScript Types ==="
uv run python scripts/export_openapi.py
corepack pnpm --filter vieval-frontend gen:api

Write-Host "=== 6. Frontend Typecheck, ESLint, Vitest & Production Build ==="
corepack pnpm --filter vieval-frontend typecheck
corepack pnpm --filter vieval-frontend lint
corepack pnpm --filter vieval-frontend test
corepack pnpm --filter vieval-frontend build

Write-Host "=== Phase 1 Local Quality Gates PASSED ==="
