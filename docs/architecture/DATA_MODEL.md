# ViEvals — Data Model & ERD

> **Phiên bản:** 1.3 (Phase 3 — đồng bộ schema thực tế Phase 1 + Phase 2 + Phase 3 migration `0004_phase3_datasets`; bảo toàn baseline Phase 0 cho các bảng Phase 4+)  
> **Cơ sở dữ liệu:** PostgreSQL (`AR08`) + SQLAlchemy & Alembic (`AR09`) + Artifact Storage cho payload lớn (`AR20`).  
> **Nguyên tắc bất biến (`RES11`):** DatasetVersion, TargetVersion, RuleVersion, RunSnapshot, Raw Response, AI Verdict và HumanReview đều là các bản ghi bất biến (append-only/versioned); không bao giờ ghi đè lịch sử.

---

## 1. Sơ Đồ Thực Thể — Liên Kết (ERD)

```mermaid
erDiagram
    USERS ||--o{ PROJECTS : owns
    USERS ||--o{ PROJECT_MEMBERS : participates
    PROJECTS ||--o{ PROJECT_MEMBERS : has
    PROJECTS ||--o{ TARGETS : contains
    PROJECTS ||--o{ DATASETS : contains
    PROJECTS ||--o{ DOCUMENTS : contains
    PROJECTS ||--o{ SUITES : contains
    PROJECTS ||--o{ FIXTURES : contains
    PROJECTS ||--o{ PERSONAS : contains
    PROJECTS ||--o{ EVALUATOR_PROFILES : configures
    PROJECTS ||--o{ RUNS : executes
    PROJECTS ||--o{ PROJECT_PROVIDER_ALLOWLIST : permits

    PROVIDER_PROFILES ||--o{ PROJECT_PROVIDER_ALLOWLIST : referenced_by
    PROVIDER_PROFILES ||--o{ PROVIDER_HEALTH_CHECKS : records

    TARGETS ||--o{ TARGET_VERSIONS : versions
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : versions
    DOCUMENT_VERSIONS ||--o{ RULE_VERSIONS : defines

    DATASETS ||--o{ DATASET_VERSIONS : snapshots
    DATASET_VERSIONS ||--o{ TEST_CASES : contains
    TEST_CASES ||--o{ TEST_TURNS : has
    TEST_CASES }o--o{ RULE_VERSIONS : linked_via_case_rules
    SUITES }o--o{ TEST_CASES : selects

    RUNS }o--|| DATASET_VERSIONS : uses_immutable
    RUNS }o--|| TARGET_VERSIONS : targets_immutable
    RUNS ||--o| RUNS : parent_run_for_rerun
    RUNS ||--o{ CASE_EXECUTIONS : spawns
    CASE_EXECUTIONS ||--o{ TURN_EXECUTIONS : runs_sequentially
    TURN_EXECUTIONS ||--o{ ARTIFACT_REFS : stores_payloads

    RUNS ||--o{ EVALUATION_RUNS : evaluated_by
    EVALUATION_RUNS ||--o{ CRITERION_RESULTS : produces
    CASE_EXECUTIONS ||--o{ CRITERION_RESULTS : evaluated_at_case
    TURN_EXECUTIONS ||--o{ CRITERION_RESULTS : evaluated_at_turn

    CASE_EXECUTIONS ||--o{ HUMAN_REVIEWS : reviewed_blindly
    USERS ||--o{ HUMAN_REVIEWS : submits
    USERS ||--o{ AUDIT_LOGS : triggers
```

---

## 2. Đặc Tả Nhóm Bảng Cốt Lõi

### 2.1. Identity, Sessions, Ownership & Audit (`SEC01`, `SEC02`, `SEC08`, `DR-03A`, `RES04`, `R06`)
- **`users`**: `id (UUID)`, `username (unique)`, `email (unique)`, `password_hash (Argon2id)`, `is_active`, `preferred_locale ('vi' | 'en')`, `created_at`.
- **`user_sessions`** *(session lifecycle `R06`)*: `id (UUID — rotate khi login)`, `user_id (FK users)`, `csrf_token_hash`, `created_at`, `last_seen_at`, `expires_at`, `revoked_at (nullable)`, `client_meta (JSONB)`.
- **`projects`**: `id`, `owner_id (FK users)`, `name`, `slug`, `description`, `default_execution_policy (JSONB)`, `data_policy (JSONB)`, `retention_policy (JSONB)`, `quality_gate_config (JSONB)`, `created_at`, `updated_at`.
- **`project_members`** *(sẵn sàng RBAC `SEC02`)*: `project_id`, `user_id`, `role ('owner_admin' | 'qa' | 'reviewer' | 'viewer')`, `created_at`.
- **`audit_logs`** *(append-only `SEC08`)*: `id`, `project_id`, `actor_user_id`, `entity_type`, `entity_id`, `action`, `diff_summary (JSONB — đã mask secret/PII)`, `correlation_id`, `created_at`.

### 2.2. Providers, Secrets & Targets (`P05`, `P08`, `FIN01–03`, `SEC03`, `SEC06`, `DR-03B`, `DR04-A`, `R06`, `M01–M05`)
- **`encrypted_secrets`** *(Phase 1/2 — `DR-03B`, **AES-256-GCM duy nhất**, không Fernet)*: `id`, `project_id (FK projects)`, `name`, `secret_source ('env_ref' | 'encrypted_db')`, `secret_ref`, `aad`, `ciphertext_b64`, `nonce_b64`, `key_version (INT)`, `masked_key_preview`, `created_by`, `updated_at`.
- **`provider_profiles`** *(Phase 2 — 5 provider first-class + Dynamic Model Discovery)*: `id`, `owner_id (FK users)`, `name`, `provider_type ('openai' | 'anthropic' | 'gemini' | 'deepseek' | 'openai_compatible')`, `base_url`, `is_enabled (bool)`, `secret_source ('none' | 'env_ref' | 'encrypted_db')`, `secret_ref`, `aad`, `ciphertext_b64`, `nonce_b64` *(AES-256-GCM duy nhất, bỏ Fernet)*, `key_version (INT)`, `masked_key_preview`, `credential_revision (INT — tăng khi đổi key/endpoint để vô hiệu hóa cache)`, `selected_model_id`, `selected_model_display_name`, `selected_model_verification ('not_checked' | 'discovered' | 'inference_verified' | 'stale')`, `pricing_input_per_1m_usd (nullable -> Unknown)`, `pricing_output_per_1m_usd (nullable -> Unknown)`, `data_classification ('local_only' | 'internal_approved' | 'external_restricted')`, `discovered_catalog_json`, `catalog_credential_revision (INT, nullable)`, `catalog_provenance`, `catalog_refreshed_at`, `last_health_status`, `last_health_checked_at`, `created_at`, `updated_at`.
- **`project_provider_allowlist`**: `id`, `project_id (FK projects)`, `provider_profile_id (FK provider_profiles)`, `allowed_model_ids_json (nullable — giới hạn danh sách model được phép)`, `created_by`, `created_at` (`UNIQUE(project_id, provider_profile_id)`).
- **`provider_health_checks`** *(append-only)*: `id`, `provider_profile_id (FK provider_profiles)`, `mode ('connect_only' | 'model_list' | 'minimal_probe')`, `status ('healthy' | 'auth_failed' | 'model_unavailable' | 'unreachable' | 'rate_limited' | 'timeout' | 'unsupported' | 'policy_blocked')`, `verification_level ('not_checked' | 'discovered' | 'inference_verified')`, `latency_ms`, `discovered_count`, `error_code`, `error_message`, `provenance ('mock_transport' | 'local_authorized')`, `checked_by`, `checked_at`.
- **`targets`**: `id`, `project_id (FK projects)`, `name`, `description`, `target_type ('chatbot' | 'agent' | 'rag' | 'workflow')`, `adapter_type ('rest' | 'langflow')`, `environment ('test' | 'staging' | 'production')`, `allow_production_run (bool, default false)`, `status ('active' | 'archived')`, `created_by`, `created_at`, `updated_at`.
- **`target_versions`** *(bất biến ngay khi tạo — `P2-AC09`, `M04`)*: `id`, `target_id (FK targets)`, `version_number (UNIQUE per target_id)`, `config_json (chỉ chứa secret_ref_id, cấm plaintext credentials)`, `config_hash (SHA-256)`, `capabilities_json`, `secret_ref_id (FK encrypted_secrets, nullable, scoped theo project_id)`, `created_by`, `created_at`.

### 2.3. Datasets, Documents, Rules, Personas, Fixtures, Import Previews & Suites (`DT01–DT14`, `R05`, Migration `0004_phase3_datasets`)
- **`documents`** & **`document_versions`**: `id`, `project_id (FK projects)`, `title`, `description`, `status ('active' | 'archived')`; `document_versions` gồm `document_id`, `version_number (UNIQUE per document_id)`, `version_label`, `artifact_ref_id (FK artifact_refs, nullable, scoped theo project_id)`, `content_text`, `checksum (SHA-256)`, `status ('active' | 'revoked')`, `created_by`, `created_at`.
- **`rule_versions`**: `id`, `project_id`, `document_version_id (FK document_versions)`, `rule_code`, `version_number (UNIQUE per project_id, rule_code)`, `title`, `description`, `severity ('critical' | 'major' | 'minor')`, `is_active`, `created_by`, `created_at`.
- **`personas`**: `id`, `project_id`, `persona_key`, `name`, `version_number (UNIQUE per project_id, persona_key)`, `attributes_json`, `status ('active' | 'archived')`, `created_by`, `created_at` *(versioned và đóng băng vào `frozen_refs_json` khi publish — `R05`)*.
- **`fixtures`**: `id`, `project_id`, `fixture_key`, `name`, `version_number (UNIQUE per project_id, fixture_key)`, `setup_spec_json`, `teardown_spec_json`, `manual_instructions`, `capabilities_json` *(cờ `supports_automated_setup`, `manual_required`, `hook_execution_phase: "phase4_deferred"` — không thực thi hook ở Phase 3)*, `status ('active' | 'archived')`, `created_by`, `created_at`.
- **`datasets`**: `id`, `project_id`, `name`, `description`, `status ('active' | 'archived')`, `current_draft_version_id`, `latest_published_version_id`, `created_by`, `created_at`, `updated_at`.
- **`dataset_versions`**: `id`, `dataset_id`, `version_number (UNIQUE per dataset_id)`, `status ('draft' | 'published')`, `is_immutable (bool)`, `draft_revision (INT — OCC cho mọi mutation trên Draft)`, `default_persona_id (FK personas, nullable — migration 0005_phase31_dataset_persona, đóng băng khi publish và kế thừa khi COW)`, `variables_json`, `frozen_refs_json (nullable — đóng băng default persona, case persona, fixture và rule versions khi publish)`, `content_hash (SHA-256 canonical)`, `parent_version_id`, `published_at`, `created_by`, `created_at`, `updated_at`.
- **`test_cases`**: `id`, `dataset_version_id`, `external_case_key (UNIQUE per dataset_version_id)`, `title`, `lifecycle_status ('draft' | 'ready' | 'archived')`, `business_domain`, `persona_id (FK personas, nullable)`, `fixture_id (FK fixtures, nullable)`, `variables_json`, `case_expected_json`, `input_fingerprint (SHA-256 canonical normalized turns cho exact duplicate DT14)`.
- **`test_turns`**: `id`, `test_case_id`, `turn_index (1..n, UNIQUE per test_case_id)`, `input_type ('text' | 'json')`, `input_payload_json`, `expected_behavior`, `expected_output_json`, `structured_assertions_json`, `preconditions_json`, `rule_version_ids_json`.
- **`test_case_rule_links`**: `test_case_id`, `rule_version_id` (nhiều-nhiều — `DT11`).
- **`dataset_import_previews`**: `id`, `token_hash (SHA-256 unique)`, `user_id`, `project_id`, `dataset_id`, `dataset_version_id`, `expected_draft_revision`, `format`, `mapping_hash`, `payload_sha256`, `valid_cases_json`, `summary_json`, `expires_at (TTL 15 phút)`, `consumed_at (nullable — single-use atomic claim)`, `created_at`.
- **`suites`**: `id`, `project_id`, `name`, `description`, `suite_type ('business' | 'smoke' | 'regression' | 'guardrail' | 'custom')`, `filter_query_json (typed safe DSL)`, `explicit_case_ids_json`, `status ('active' | 'archived')`, `created_by`, `created_at`, `updated_at`.

### 2.4. Preflight, Runs, Snapshots, Budget Ledger, Outbox & Events (`EX01–EX15`, `AR13`, `AR20–21`, `R02`, `R03`, `R05`, `R08`, `R09`)
- **`preflight_tokens`** *(R08)*: `id`, `project_id`, `config_fingerprint (SHA-256 của exact config + approvals)`, `preflight_result (JSONB)`, `judge_health_check_id (nullable)`, `expires_at (TTL ngắn, mặc định 10 phút)`, `consumed_by_run_id (nullable)`, `created_by`, `created_at`.
- **`runs`**:
  - `id`, `project_id`, `parent_run_id (nullable — cho rerun EX14)`, `run_mode ('live' | 'offline')`, `status`.
  - `dataset_version_id`, `target_version_id (NULLABLE với run_mode='offline' — R05)`, `suite_id (nullable)`.
  - `config_snapshot (JSONB bất biến — R05)` gồm: `dataset_version_id`, `target_version_id` (nếu live), `rule_version_ids`, `evaluator_profile_snapshot`, `suite_selection_snapshot (filter + selected_test_case_ids)`, `resolved_inputs_hash`, `persona_versions`, `fixture_versions`, `provider_model_config` *(chỉ chứa `secret_ref` & `masked_key_preview`, **tuyệt đối không có plaintext secret**)*.
  - `offline_provenance (JSONB, nullable — R05)`: `import_source_type`, `imported_file_artifact_id`, `imported_file_sha256`, `field_mapping`, `provenance_label`.
  - `snapshot_hash (SHA-256)`, `judge_enabled (bool, default false)`, `production_confirmed (bool)`, `unknown_cost_opt_in (bool)`.
  - `started_at`, `completed_at`, `created_by`.
- **`run_budget_ledgers`** *(atomic reserve/settle — `R08`)*:
  - `run_id (PK, FK runs)`, `execution_budget_cap_usd (NUMERIC, nullable)`, `evaluation_budget_cap_usd (NUMERIC, nullable)`, `total_budget_cap_usd (NUMERIC, nullable)`, `max_requests (INT)`.
  - `reserved_execution_usd`, `actual_execution_usd`, `reserved_evaluation_usd`, `actual_evaluation_usd`, `reserved_requests`, `completed_requests`, `unknown_cost_requests_count`.
  - `updated_at`.
- **`case_executions`**:
  - `id`, `run_id`, `test_case_id`, `repeat_index (1..k)`, `session_id (UUID duy nhất mỗi case/repeat/rerun — EX02)`.
  - `fixture_status ('not_required' | 'setup_ok' | 'setup_failed' | 'manual_required' | 'teardown_ok' | 'teardown_failed')` (`R03`).
  - `status ('pending' | 'running' | 'completed' | 'error' | 'blocked' | 'uncertain' | 'cancelled')`.
  - `started_at`, `completed_at`.
- **`turn_executions`**:
  - `id`, `case_execution_id`, `test_turn_id`, `turn_index`.
  - `status ('pending' | 'leased' | 'running' | 'retry_wait' | 'completed' | 'error' | 'blocked' | 'uncertain' | 'cancelled')`.
  - `idempotency_key (stable per turn — R03)`, `request_fingerprint (SHA-256 của resolved input + session_id + target_version — R03)`.
  - `attempt_count`, `lease_owner`, `lease_expires_at`, **`lease_epoch (BIGINT, default 0 — fencing token R02)`**, `stale_job_flag (bool)`.
  - `session_continuity_status ('verified' | 'not_supported' | 'broken' | 'unknown')` (`R03`).
  - `resolved_input (JSONB)`, `response_preview (TEXT — đã mask PII)`, `http_status`, `latency_ms`, `usage_metadata (JSONB)`, `missing_evidence_flags (JSONB)`.
  - `raw_response_artifact_id (FK artifact_refs)`, `raw_trace_artifact_id (FK artifact_refs)`, `normalized_trace (JSONB)`.
  - `error_code`, `error_message`, `blocked_reason`.
- **`turn_attempts`** *(lưu từng lần thử riêng biệt — `R02`)*: `id`, `turn_execution_id`, `attempt_no (1..n)`, `lease_epoch`, `started_at`, `finished_at`, `outcome ('completed' | 'transient_error' | 'fatal_error' | 'timeout_unknown' | 'lease_lost')`, `http_status`, `error_detail`.
- **`outbox_events`** *(transactional outbox PG→Redis — `R02`)*: `id (BIGSERIAL)`, `queue_name ('execution_jobs' | 'evaluation_jobs')`, `payload (JSONB)`, `dedupe_key (UNIQUE)`, `created_at`, `published_at (nullable)`, `publish_attempts`.
- **`run_events`** *(SSE durable sequence/replay — `R09`)*: `event_seq (BIGSERIAL PK)`, `run_id (FK runs)`, `event_type`, `payload (JSONB)`, `created_at`.
- **`artifact_refs`** *(immutability vs controlled retention — `R05`, `R06`)*: `id (UUID PK)`, `project_id`, `storage_backend ('filesystem' | 's3')`, `artifact_uri`, `content_type`, `byte_size`, `sha256`, `is_pinned_for_bug (bool)`, `expires_at`, `purged_at (nullable)`, `purge_reason (nullable)`, `created_at`.

### 2.5. Evaluation & Human Review (`EV01–EV15`, `HV01–HV06`, `RES11`, `R04`)
- **`evaluator_profiles`**: `id`, `project_id (nullable = thư viện chung UX11)`, `name`, `version`, `criteria_definitions (JSONB)`, `judge_enabled_default (bool)`, `judge_provider_profile_id (nullable)`, `judge_model (nullable)`, `judge_repeats (int, default 1)`.
- **`evaluation_runs`** *(tách biệt để hỗ trợ Re-evaluation không ghi đè lịch sử — `RES11`)*:
  - `id`, `run_id`, `evaluator_profile_snapshot (JSONB)`, `judge_enabled (bool)`, `judge_same_model_disclosed (bool — EV13)`, `status`, `created_at`.
- **`criterion_results`**:
  - `id`, `evaluation_run_id`, `case_execution_id`, `turn_execution_id (nullable nếu là tiêu chí toàn case)`.
  - `criterion_code`, `evaluator_kind ('deterministic' | 'llm_judge')`, `requirement_level ('critical' | 'required' | 'optional')`.
  - `verdict ('PASS' | 'FAIL' | 'N/A' | 'NOT_EVALUATED' | 'EVALUATION_ERROR')`.
  - `numeric_score (NUMERIC, nullable)`, `categorical_label (TEXT, nullable)`.
  - `reason (TEXT)`, `rule_refs (JSONB)`, `evidence_snippets (JSONB)`, `judge_votes (JSONB)`.
- **`human_reviews`** *(append-only, truy vết phiên bản & chống ô nhiễm calibration — `HV02`, `RES11`, `R04`)*:
  - `id`, `evaluation_run_id (FK evaluation_runs — R04)`, `run_snapshot_hash`, `case_execution_id`, `turn_execution_id (nullable)`, `review_scope ('case' | 'turn' | 'criterion')`, `criterion_code (nullable)`, `reviewer_user_id`.
  - `review_channel ('calibration_random_stratified' | 'triage_critical_fail' | 'ad_hoc')`.
  - `dataset_split ('calibration' | 'held_out' | 'operational')`.
  - `was_blind (bool)`, **`is_original_blind (bool — dùng duy nhất cho calibration)`**, **`is_post_reveal_edit (bool — chỉnh sửa sau khi xem AI)`**, `required_evidence_verified (bool — bắt buộc true nếu verdict='PASS')`.
  - `human_verdict ('PASS' | 'FAIL' | 'N/A' | 'NOT_EVALUATED')`, `reason (TEXT)`, `supersedes_review_id (nullable)`.
  - `submitted_at`.

---

## 3. Ràng Buộc Duy Nhất (Unique Constraints), Immutability & Index Trọng Yếu (`R02`, `R05`)

1. **Unique Constraints bắt buộc (`R02`):**
   - `uq_case_exec_run_case_repeat` trên `case_executions (run_id, test_case_id, repeat_index)`.
   - `uq_turn_exec_case_turn` trên `turn_executions (case_execution_id, turn_index)`.
   - `uq_turn_attempt_no` trên `turn_attempts (turn_execution_id, attempt_no)`.
   - `uq_human_review_original_blind` (partial unique index): chỉ cho phép tối đa 1 bản ghi `is_original_blind = true` trên mỗi `(evaluation_run_id, case_execution_id, turn_execution_id, criterion_code, reviewer_user_id)`.
2. **Immutability vs Controlled Retention (`R05`):**
   - Cấm `UPDATE`/`DELETE` trên `dataset_versions` đã publish, `runs.config_snapshot`, `criterion_results`, `human_reviews`, và `audit_logs`.
   - Đối với `artifact_refs`, tác vụ retention có kiểm soát chỉ được phép xóa file vật lý khi `is_pinned_for_bug = false` và `expires_at < NOW()`, sau đó cập nhật `purged_at` + `purge_reason` và ghi `audit_logs` (không xóa bản ghi `artifact_refs` để giữ nguyên dấu vết lịch sử).
3. **Performance Indexes (cho quy mô 1.000+ case/run):**
   - `idx_turn_exec_lease` trên `turn_executions (status, lease_expires_at)` cho Stale Job Sweeper.
   - `idx_outbox_unpublished` trên `outbox_events (published_at, id) WHERE published_at IS NULL` cho Outbox Relay.
   - `idx_run_events_run_seq` trên `run_events (run_id, event_seq)` cho SSE replay.
   - `idx_case_exec_run_status` trên `case_executions (run_id, status)`.
   - `idx_criterion_eval_case` trên `criterion_results (evaluation_run_id, case_execution_id, verdict)`.
   - `idx_human_review_calib` trên `human_reviews (evaluation_run_id, review_channel, dataset_split, is_original_blind)`.
