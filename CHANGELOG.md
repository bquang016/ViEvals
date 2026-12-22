# Changelog

Tài liệu ghi nhận lịch sử thay đổi theo từng phase của **ViEvals** (`DEV08`).

## [Phase 1 Remediation — Foundation Hardening & Regression Verification] - 2026-12-22 (`feature/phase-1-foundation`)

### Security & Reliability Hardening (`F01–F09`, `FA01–FA10`)
- **`F01` (Fail-Closed Mock Endpoint Guard):** Chặn URL tùy ý từ payload tại cả API (`backend/src/vieval_backend/routers/mock_jobs.py`), worker (`worker/src/vieval_worker/actors.py`) và `core` (`validate_mock_endpoint_url`); chỉ cho phép `MockTransport` synthetic (`mock.local`) hoặc URL khai báo tường minh trong `VIEVALS_ALLOWED_MOCK_ENDPOINTS`.
- **`F02` (Sanitized Validation Errors):** Chuẩn hóa handler 422 trong `backend/src/vieval_backend/errors.py`, loại bỏ hoàn toàn `input`/`ctx`/raw exception khỏi response và logs, bảo toàn `X-Correlation-ID` trên cả error responses.
- **`F03` (`env_ref` Allowlist):** `AesGcmSecretStore` chỉ cho phép `env_ref` nằm trong allowlist tường minh (`VIEVALS_ALLOWED_ENV_SECRET_REFS`), mặc định fail-closed và luôn chặn master key / DB credentials / biến hệ thống.
- **`F04` (ArtifactStore Hardening):** Bổ sung giới hạn kích thước (`VIEVALS_ARTIFACT_MAX_BYTES`, mặc định 10 MiB), allowlist content-type + xác thực cấu trúc nội dung, xác minh SHA-256 checksum khi đọc (`ARTIFACT_INTEGRITY_FAILED` nếu bị sửa đổi), và header tải an toàn (`Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`).
- **`F05` (CSRF Lifecycle Consistency):** `GET /api/v1/auth/csrf` bảo toàn token của session đang hoạt động (multi-tab safe), `POST /api/v1/auth/login` thu hồi session cũ nếu có, và `frontend/src/api/client.ts` ưu tiên đọc live cookie `vieval_csrf` trước in-memory store.
- **`F06` (Safe App-Owned Retry Policy):** Tách rõ lỗi trước khi thực thi (`CONNECT_TIMEOUT`/`CONNECT_ERROR`), lỗi mơ hồ (`TIMEOUT_UNKNOWN`/`TRANSPORT_UNKNOWN`/`HTTP_502`/`HTTP_504`) và lỗi HTTP tạm thời (`HTTP_429`/`HTTP_503`); chỉ retry khi chắc chắn chưa thực thi hoặc có `supports_idempotency_key=true`, tuyệt đối không replay mù side-effect.
- **`F07` Revised v2 (Light / System Theme Only — `ADD-UX02-V2`):** Bỏ tùy chọn `Dark` thủ công, chỉ giữ `Light` và `System` (theo dõi OS `prefers-color-scheme` live + migrate preference `"dark"` cũ sang `"system"`), bổ sung Tailwind v4 `@custom-variant dark` bám `data-theme="dark"` và kiểm chứng actual computed styles trong Playwright.
- **`F08` (Native vs Docker Config Separation):** Tách rõ mặc định Native (`127.0.0.1:5438`/`6388`, `./.vieval_data/artifacts`) trong `.env.example` với cấu hình nội bộ container trong `infrastructure/docker-compose.yml` + bổ sung healthcheck cho `backend`, `worker`, `frontend`, cập nhật `vite.config.ts` (`127.0.0.1:5178`) và `README.md`.
- **`F09` (Fail-Fast Quality Gate Script):** Nâng cấp `scripts/verify_phase1.ps1` kiểm tra exit code từng external command và dừng ngay khi lỗi (không bao giờ in `PASS`), kèm regression test `backend/tests/test_verify_script_failfast.py`.
- **Docs Sync:** Đồng bộ cấu trúc `core/` tại root trong `SYSTEM_ARCHITECTURE.md`, cập nhật `DECISION_REGISTER.md` (`ADD-UX02-V2`), `ACCEPTANCE_CRITERIA.md` (`FA01–FA10`), `SECURITY_ARCHITECTURE.md`, và `API_CONTRACT.md`.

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
