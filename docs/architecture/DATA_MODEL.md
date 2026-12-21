# ViEvals — Data Model & ERD

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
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

### 2.1. Identity, Ownership & Audit (`SEC01`, `SEC02`, `SEC08`, `RES04`)
- **`users`**: `id (UUID)`, `username (unique)`, `email (unique)`, `password_hash`, `is_active`, `preferred_locale ('vi' | 'en')`, `created_at`.
- **`projects`**: `id`, `owner_id (FK users)`, `name`, `slug`, `description`, `default_execution_policy (JSONB)`, `data_policy (JSONB)`, `retention_policy (JSONB)`, `quality_gate_config (JSONB)`, `created_at`, `updated_at`.
- **`project_members`** *(sẵn sàng RBAC `SEC02`)*: `project_id`, `user_id`, `role ('owner_admin' | 'qa' | 'reviewer' | 'viewer')`, `created_at`.
- **`audit_logs`** *(append-only `SEC08`)*: `id`, `project_id`, `actor_user_id`, `entity_type`, `entity_id`, `action`, `diff_summary (JSONB — đã mask secret/PII)`, `correlation_id`, `created_at`.

### 2.2. Providers & Targets (`P05`, `P08`, `FIN01–03`, `SEC03`, `SEC06`)
- **`provider_profiles`**: `id`, `name`, `provider_type ('openai' | 'anthropic' | 'gemini' | 'openai_compatible')`, `base_url`, `secret_ref (encrypted reference — không lưu plaintext)`, `masked_key_preview`, `allowed_models (JSONB)`, `pricing_table (JSONB, nullable -> Unknown)`, `created_by`, `updated_at`.
- **`project_provider_allowlist`**: `project_id`, `provider_profile_id`, `enabled`, `data_classification_allowed`.
- **`provider_health_checks`**: `id`, `provider_profile_id`, `model_name`, `trigger_source ('on_add' | 'on_update' | 'on_demand' | 'preflight')`, `check_mode`, `status ('healthy' | 'auth_failed' | 'model_unavailable' | 'unreachable')`, `latency_ms`, `fee_warning_acknowledged (bool)`, `error_message`, `checked_at`.
- **`targets`**: `id`, `project_id`, `name`, `target_type ('chatbot' | 'agent' | 'rag' | 'workflow')`, `environment ('test' | 'staging' | 'production')`, `allow_production_run (bool, default false)`.
- **`target_versions`** *(bất biến sau khi dùng trong Run)*: `id`, `target_id`, `version_number`, `adapter_type ('rest' | 'langflow')`, `endpoint_config (JSONB — dùng secret_ref cho auth header)`, `capabilities (JSONB)`, `config_hash`, `created_at`.

### 2.3. Datasets, Documents, Rules, Personas, Fixtures & Suites (`DT01–DT14`)
- **`documents`** & **`document_versions`**: `id`, `project_id`, `title`, `version_label`, `artifact_uri`, `checksum`, `created_at`.
- **`rule_versions`**: `id`, `document_version_id`, `rule_code`, `title`, `description`, `severity ('critical' | 'major' | 'minor')`, `is_active`.
- **`personas`**: `id`, `project_id`, `name`, `attributes (JSONB)`.
- **`fixtures`**: `id`, `project_id`, `name`, `setup_spec (JSONB)`, `teardown_spec (JSONB)`, `manual_instructions (TEXT)`.
- **`datasets`**: `id`, `project_id`, `name`, `description`, `current_draft_id`, `created_at`.
- **`dataset_versions`**: `id`, `dataset_id`, `version_number`, `status ('draft' | 'published')`, `is_immutable (bool)`, `published_at`, `content_hash`.
- **`test_cases`**: `id`, `dataset_version_id`, `external_case_key`, `title`, `lifecycle_status ('draft' | 'ready' | 'archived')`, `business_domain`, `persona_id (nullable)`, `fixture_id (nullable)`, `variables (JSONB)`, `case_expected (JSONB)`, `input_fingerprint (cho exact duplicate DT14)`.
- **`test_turns`**: `id`, `test_case_id`, `turn_index (1..n)`, `input_type ('text' | 'json')`, `input_payload (JSONB)`, `expected_behavior (TEXT)`, `expected_output (JSONB)`, `structured_assertions (JSONB)`, `preconditions (JSONB)`.
- **`test_case_rule_links`**: `test_case_id`, `rule_version_id` (nhiều-nhiều — `DT11`).
- **`suites`**: `id`, `project_id`, `name`, `suite_type ('business' | 'smoke' | 'regression' | 'guardrail' | 'custom')`, `filter_query (JSONB)`.

### 2.4. Execution Runs, Snapshots & Artifacts (`EX01–EX15`, `AR13`, `AR20–21`, `RES06–07`)
- **`runs`**:
  - `id`, `project_id`, `parent_run_id (nullable — cho rerun EX14)`, `run_mode ('live' | 'offline')`, `status` (theo Run State Machine).
  - `dataset_version_id`, `target_version_id`, `suite_id (nullable)`.
  - `config_snapshot (JSONB bất biến: target_config, evaluator_profile, judge_config, rule_version_ids, execution_policy, repeat_count)` (`EX11`).
  - `judge_enabled (bool, default false)` (`FIN05`), `production_confirmed (bool)`, `unknown_cost_opt_in (bool)`.
  - `budget_config (JSONB: execution_budget_usd, evaluation_budget_usd, total_budget_cap_usd, max_requests)`.
  - `estimated_cost_usd (NUMERIC, nullable -> Unknown)`, `actual_execution_cost_usd (NUMERIC, nullable)`, `actual_evaluation_cost_usd (NUMERIC, nullable)`.
  - `started_at`, `completed_at`, `created_by`.
- **`case_executions`**:
  - `id`, `run_id`, `test_case_id`, `repeat_index (1..k)`, `session_id (UUID duy nhất mỗi case/repeat/rerun — EX02)`.
  - `status ('pending' | 'running' | 'completed' | 'error' | 'blocked' | 'uncertain' | 'cancelled')`.
  - `started_at`, `completed_at`.
- **`turn_executions`**:
  - `id`, `case_execution_id`, `test_turn_id`, `turn_index`.
  - `status ('pending' | 'leased' | 'running' | 'retry_wait' | 'completed' | 'error' | 'blocked' | 'uncertain' | 'cancelled')`.
  - `idempotency_key`, `attempt_count`, `lease_owner`, `lease_expires_at`, `stale_job_flag (bool)` (`AR13`).
  - `resolved_input (JSONB)`, `response_preview (TEXT — đã mask PII)`, `http_status`, `latency_ms`, `usage_metadata (JSONB)`, `missing_evidence_flags (JSONB)` (`EX13`).
  - `raw_response_artifact_id (FK artifact_refs)`, `raw_trace_artifact_id (FK artifact_refs)`, `normalized_trace (JSONB)` (`AR21`).
  - `error_code`, `error_message`, `blocked_reason`.
- **`artifact_refs`**: `id`, `project_id`, `storage_backend ('filesystem' | 's3')`, `artifact_uri`, `content_type`, `byte_size`, `sha256`, `is_pinned_for_bug (bool — giữ lại khi retention chạy SEC09)`, `expires_at`, `created_at`.

### 2.5. Evaluation & Human Review (`EV01–EV15`, `HV01–HV06`, `RES11`)
- **`evaluator_profiles`**: `id`, `project_id (nullable = thư viện chung UX11)`, `name`, `version`, `criteria_definitions (JSONB)`, `judge_enabled_default (bool)`, `judge_provider_profile_id (nullable)`, `judge_model (nullable)`, `judge_repeats (int, default 1)`.
- **`evaluation_runs`** *(tách biệt để hỗ trợ Re-evaluation không ghi đè lịch sử — `RES11`)*:
  - `id`, `run_id`, `evaluator_profile_snapshot (JSONB)`, `judge_enabled (bool)`, `judge_same_model_disclosed (bool — EV13)`, `status`, `created_at`.
- **`criterion_results`**:
  - `id`, `evaluation_run_id`, `case_execution_id`, `turn_execution_id (nullable nếu là tiêu chí toàn case)`.
  - `criterion_code`, `evaluator_kind ('deterministic' | 'llm_judge')`, `requirement_level ('critical' | 'required' | 'optional')`.
  - `verdict ('PASS' | 'FAIL' | 'N/A' | 'NOT_EVALUATED' | 'EVALUATION_ERROR')`.
  - `numeric_score (NUMERIC, nullable)`, `categorical_label (TEXT, nullable)`.
  - `reason (TEXT)`, `rule_refs (JSONB)`, `evidence_snippets (JSONB)`, `judge_votes (JSONB — khi repeats > 1)`.
- **`human_reviews`** *(append-only, không bao giờ ghi đè AI verdict — `HV02`, `RES11`)*:
  - `id`, `case_execution_id`, `turn_execution_id (nullable)`, `reviewer_user_id`.
  - `review_channel ('calibration_random_stratified' | 'triage_critical_fail' | 'ad_hoc')` (`HV03`).
  - `dataset_split ('calibration' | 'held_out' | 'operational')` (`HV05`).
  - `was_blind (bool, default true)` (`HV01`), `human_verdict ('PASS' | 'FAIL' | 'N/A')`, `reason (TEXT)`, `supersedes_review_id (nullable — lưu lịch sử sửa verdict)`.
  - `submitted_at`.

---

## 3. Ràng Buộc & Index Trọng Yếu

1. **Immutability Enforcement:** Ứng dụng & DB trigger/constraint cấm `UPDATE`/`DELETE` trên `dataset_versions` đã `published`, `test_cases`/`test_turns` thuộc version đã publish, `runs.config_snapshot`, `criterion_results`, và `human_reviews`.
2. **Performance Indexes (cho quy mô 1.000+ case/run):**
   - `idx_turn_exec_lease` trên `turn_executions (status, lease_expires_at)` phục vụ Stale Job Sweeper.
   - `idx_case_exec_run_status` trên `case_executions (run_id, status)` phục vụ Dashboard & SSE snapshot.
   - `idx_criterion_eval_case` trên `criterion_results (evaluation_run_id, case_execution_id, verdict)` phục vụ tính toán Pass Rate & Filter.
   - `idx_human_review_split` trên `human_reviews (review_channel, dataset_split, case_execution_id)` phục vụ tính Calibration Agreement tách bạch kênh mẫu.
