# Changelog

Tài liệu ghi nhận lịch sử thay đổi theo từng phase của **ViEvals** (`DEV08`).

## [Phase 1 — Foundation & Monorepo Setup] - 2026-12-21 (`feature/phase-1-foundation`)

### Added
- **Monorepo & Tooling (`P1.1`):** Khởi tạo `core/`, `backend/`, `worker/`, `frontend/`, `infrastructure/`, `scripts/` với `uv` workspace (`uv.lock`), `pnpm` workspace (`pnpm-lock.yaml`), `.env.example`, `.gitignore`, `scripts/verify_phase1.ps1`, và `README.md` fresh setup.
- **Docker Compose (`P1.2`):** `infrastructure/docker-compose.yml` (PostgreSQL 16, Redis 7 internal mặc định, Backend `127.0.0.1:8100`, Worker, Frontend `127.0.0.1:5178`) + `docker-compose.native.yml` override (`5438`/`6388`) tránh xung đột FoodGo/Langflow.
- **Independent Python Core (`P1.3`):** Package `vieval-core` độc lập hoàn toàn với FastAPI/Starlette (đã kiểm chứng bằng AST test & CLI `vieval-core check-isolation`), định nghĩa `AdapterCapabilities`, `TargetAdapter`, `ProviderAdapter`, `BaseEvaluator`, `SecretStore`, `ArtifactStore`, `AesGcmSecretStore`, `LocalFilesystemArtifactStore`, structured JSON logging & redaction.
- **Security Foundation — `L06` Closed (`P1.4`):**
  - Local Auth: CLI `vieval-admin bootstrap-user` (không hardcode password), Argon2id, `HttpOnly` session cookie (`SameSite=Lax`), idle/absolute expiry trong PostgreSQL, session rotation khi login, revocation khi logout/đổi mật khẩu, `/api/v1/auth/me`.
  - CSRF: Pre-login bootstrap `/api/v1/auth/csrf`, double-submit + session-bound rotation sau login, kiểm tra `Origin`/`Referer`, ownership authorization positive/negative tests.
  - SecretStore: **AES-256-GCM** (không Fernet) với AAD binding, random 96-bit nonce, `env_ref` + `encrypted_db`, `key_version` rotation, fail-closed khi thiếu/lỗi master key, không trả plaintext.
  - ArtifactStore: Local filesystem + PostgreSQL metadata (`artifact_refs`), authorized UUID lookup, project ownership & raw access guard, canonical path containment.
- **Dramatiq Workers (`P1.5`):** 2 queue riêng (`execution_jobs`, `evaluation_jobs`), tắt `Retries` middleware mặc định để dùng app-owned retry (xác minh không replay timeout khi `has_business_side_effects=true`), kiểm chứng roundtrip thật qua Redis 7 → Dramatiq 2.2.1 → PostgreSQL 16 và `HTTPX async` mock transport.
- **Frontend Foundation (`P1.6`):** React 19 + TypeScript + Vite 6 + TailwindCSS v4, TanStack Query, Zustand, `vi` mặc định / `en`, `system`/`light`/`dark`, `openapi-typescript` + `openapi-fetch` với credentials/CSRF/error normalization, technical scaffold cho smoke test (`DR-05` official UI giữ Pending chờ Mobbin review).
- **Verification (`P1.7`):** Pass toàn bộ Ruff format/lint, mypy (29 files), pytest (24/24), Alembic `upgrade/downgrade/upgrade` trên PostgreSQL 16, ESLint, `tsc --noEmit`, Vitest (2/2), Vite build, OpenAPI codegen, và Playwright E2E smoke test.

## [Phase 0.1 — Architecture Review Remediation] - 2026-12-21 (`dev` @ `5f136d1`)
- Chốt `DR-01` (`dev`), `DR-02` (Dramatiq + Redis), `DR-03A/B/C/D`.
- Xử lý toàn bộ review findings `R01–R10` và bổ sung `docs/planning/PHASE_0_ARCHITECTURE_REVIEW.md`.

## [Phase 0 — Product Planning & Architecture] - 2026-12-21 (`a488f29`)
- Tạo bộ 18 tài liệu đặc tả nền tảng với đầy đủ 161 quyết định, `SUP-R2-UX`, `SUP-R5-JUDGE`, `RES01–RES12`, `AC01–AC11`.
