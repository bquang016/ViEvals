import { expect, test } from "@playwright/test";

/**
 * Phase 4.2 Real Browser Playwright E2E (R04, R05, R10, R11, AC03, AC06):
 * Verifies:
 * 1. No-code Trace Connector & Versioned Extraction Profile creation + custom JSONPath + JSON parity
 * 2. Run Detail Trace Summary badge + Turn Observed Trace Evidence section in Vietnamese
 * 3. Re-fetch Trace without replaying chatbot + Offline JSON Trace Import preview & commit
 */
test("Phase 4.2: No-code trace config, turn trace evidence, re-fetch without replay & offline trace import", async ({
  page,
}) => {
  const projectId = "proj-p42-e2e";
  const runId = "run-p42-e2e-001";
  const caseExecId = "ce-p42-001";
  const turnExecId = "te-p42-001";
  let refetched = false;
  let importedOffline = false;

  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "user-1",
        username: "qa_p42",
        email: "qa@local.test",
        preferred_locale: "vi",
      }),
    });
  });

  await page.route("**/api/v1/auth/csrf", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ csrf_token: "e2e-csrf-token" }),
    });
  });

  await page.route("**/api/v1/projects", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: projectId,
          name: "Dự án E2E Trace P4.2",
          slug: "p42-e2e",
          description: "",
          status: "active",
          data_classification: "local_only",
          retention_days: 30,
          created_at: "2026-12-24T00:00:00Z",
          updated_at: "2026-12-24T00:00:00Z",
        },
      ]),
    });
  });

  await page.route(`**/api/v1/projects/${projectId}/trace-connectors`, async (route) => {
    if (route.request().method() === "POST") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "conn-e2e-1",
          project_id: projectId,
          name: "Mock Langfuse Connector",
          connector_type: "langfuse_mock",
          base_url: null,
          secret_ref_id: null,
          has_secret_ref: false,
          config: { correlation_strategy: "trace_id_then_session_turn", max_poll_attempts: 3 },
          is_active: true,
          created_at: "2026-12-24T00:00:00Z",
          updated_at: "2026-12-24T00:00:00Z",
        }),
      });
      return;
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
  });

  await page.route(`**/api/v1/projects/${projectId}/trace-profiles`, async (route) => {
    if (route.request().method() === "POST") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "prof-e2e-v1",
          project_id: projectId,
          profile_key: "default_chatbot_trace",
          version_number: 1,
          name: "Cấu hình trích xuất Trace chuẩn",
          description: "",
          config: { fields: [] },
          config_hash: "hash-v1",
          is_active: true,
          created_at: "2026-12-24T00:00:00Z",
        }),
      });
      return;
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
  });

  await page.route(`**/api/v1/projects/${projectId}/runs*`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: runId,
            project_id: projectId,
            parent_run_id: null,
            name: "Chạy kiểm thử Trace P4.2",
            run_mode: "mock",
            status: "completed",
            dataset_version_id: "dv-1",
            target_version_id: "tv-1",
            suite_id: null,
            snapshot_hash: "snap-p42",
            judge_enabled: false,
            unknown_cost_opt_in: false,
            concurrency_limit: 5,
            request_timeout_sec: 30,
            max_safe_retries: 2,
            repeats: 1,
            total_cases: 1,
            total_turns: 1,
            completed_cases: 1,
            completed_turns: 1,
            error_turns: 0,
            blocked_turns: 0,
            uncertain_turns: 0,
            cancelled_turns: 0,
            last_event_seq: 2,
            started_at: "2026-12-24T00:00:00Z",
            completed_at: "2026-12-24T00:00:02Z",
            created_at: "2026-12-24T00:00:00Z",
            updated_at: "2026-12-24T00:00:02Z",
          },
        ],
        total: 1,
        page: 1,
        page_size: 25,
      }),
    });
  });

  await page.route(`**/api/v1/runs/${runId}`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: runId,
        project_id: projectId,
        parent_run_id: null,
        name: "Chạy kiểm thử Trace P4.2",
        run_mode: "mock",
        status: "completed",
        dataset_version_id: "dv-1",
        target_version_id: "tv-1",
        suite_id: null,
        snapshot_hash: "snap-p42",
        judge_enabled: false,
        unknown_cost_opt_in: false,
        concurrency_limit: 5,
        request_timeout_sec: 30,
        max_safe_retries: 2,
        repeats: 1,
        total_cases: 1,
        total_turns: 1,
        completed_cases: 1,
        completed_turns: 1,
        error_turns: 0,
        blocked_turns: 0,
        uncertain_turns: 0,
        cancelled_turns: 0,
        last_event_seq: 2,
        started_at: "2026-12-24T00:00:00Z",
        completed_at: "2026-12-24T00:00:02Z",
        created_at: "2026-12-24T00:00:00Z",
        updated_at: "2026-12-24T00:00:02Z",
        config_snapshot: { trace_config: { enabled: true } },
        offline_provenance: null,
        budget_ledger: null,
      }),
    });
  });

  await page.route(`**/api/v1/runs/${runId}/case-executions*`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: caseExecId,
            run_id: runId,
            test_case_id: "tc-1",
            external_case_key: "CASE-001",
            conversation_key: "conv-1",
            repeat_index: 1,
            session_id: "sess-reset-001",
            reset_policy_applied: "isolated_new",
            fixture_status: "not_required",
            status: "completed",
            started_at: "2026-12-24T00:00:00Z",
            completed_at: "2026-12-24T00:00:02Z",
          },
        ],
        total: 1,
        page: 1,
        page_size: 50,
      }),
    });
  });

  await page.route(`**/api/v1/case-executions/${caseExecId}/turns`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: turnExecId,
          run_id: runId,
          case_execution_id: caseExecId,
          test_turn_id: "tt-1",
          turn_index: 1,
          status: "completed",
          idempotency_key: "idem-1",
          request_fingerprint: "fp-1",
          attempt_count: 1,
          lease_epoch: 1,
          stale_job_flag: false,
          session_continuity_status: "verified",
          resolved_input: { text: "Gợi ý combo trưa" },
          request_metadata: { user_id: "syn-user-1" },
          response_preview: "Xin gợi ý Combo A giá 45.000đ.",
          parse_status: "ok",
          http_status: 200,
          latency_ms: 42.5,
          response_size_bytes: 120,
          usage_metadata: null,
          cost_usd: "0",
          cost_classification: "synthetic_zero",
          raw_request_artifact_id: null,
          raw_response_artifact_id: null,
          trace_ref_id: "lf-trace-e2e-001",
          trace_status: importedOffline ? "imported_offline" : "collected",
          external_verdict_raw: null,
          external_verdict_provenance: null,
          error_code: null,
          error_message: null,
          blocked_reason: null,
          started_at: "2026-12-24T00:00:00Z",
          completed_at: "2026-12-24T00:00:02Z",
          attempts: [],
        },
      ]),
    });
  });

  await page.route(`**/api/v1/runs/${runId}/events/history*`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [], last_event_seq: 2, has_more: false }),
    });
  });

  await page.route(`**/api/v1/runs/${runId}/traces/summary`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        run_id: runId,
        total_turns: 1,
        status_counts: {
          not_configured: 0,
          pending: 0,
          polling: 0,
          collected: importedOffline ? 0 : 1,
          partial: 0,
          missing: 0,
          error: 0,
          imported_offline: importedOffline ? 1 : 0,
        },
        unique_matched_trace_ids: 1,
        turns_with_missing_flags: 0,
      }),
    });
  });

  await page.route(`**/api/v1/runs/${runId}/turns/${turnExecId}/trace`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        turn_execution_id: turnExecId,
        trace_status: importedOffline ? "imported_offline" : "collected",
        trace_ref_id: "lf-trace-e2e-001",
        current_evidence: {
          id: "ev-e2e-1",
          run_id: runId,
          case_execution_id: caseExecId,
          turn_execution_id: turnExecId,
          collection_attempt_no: refetched ? 2 : 1,
          is_current: true,
          status: importedOffline ? "imported_offline" : "collected",
          provenance: importedOffline ? "offline_json_import" : "mock_langfuse_connector",
          connector_id: "conn-e2e-1",
          extraction_profile_id: "prof-e2e-v1",
          extraction_profile_hash: "hash-v1",
          matched_trace_id: "lf-trace-e2e-001",
          correlation_proof: {
            matched_by: "session_id_and_turn_index",
            matched_session_id: "sess-reset-001",
            user_id_inference_used: false,
          },
          raw_trace_artifact_id: "art-trace-1",
          raw_trace_sha256: "abcdef1234567890",
          parse_status: "ok",
          normalized_evidence: {
            selected_fields: {
              observed_trace_flow: {
                label: "Luồng quan sát từ trace (Observed Flow)",
                category: "flow",
                source_path: "$.metadata.flow",
                status: "extracted",
                value: "lunch_combo_flow",
                required: false,
              },
              prompt_chars: {
                label: "Số ký tự prompt (Prompt Chars)",
                category: "metrics",
                source_path: "$.observations[?(@.type=='GENERATION')].metadata.prompt_chars",
                status: "extracted",
                value: 320,
                required: false,
              },
            },
          },
          normalized_sha256: "norm-sha-1",
          missing_evidence_flags: [],
          redaction_summary: { redacted_count: 1 },
          poll_attempts: 1,
          idempotent_noop: false,
          error_code: null,
          error_message: null,
          created_at: "2026-12-24T00:00:02Z",
        },
        history: [
          {
            id: "ev-e2e-1",
            collection_attempt_no: 1,
            is_current: true,
            status: importedOffline ? "imported_offline" : "collected",
            provenance: importedOffline ? "offline_json_import" : "mock_langfuse_connector",
            matched_trace_id: "lf-trace-e2e-001",
            raw_trace_sha256: "abcdef1234567890",
          },
        ],
      }),
    });
  });

  await page.route(`**/api/v1/runs/${runId}/turns/${turnExecId}/trace/refetch`, async (route) => {
    refetched = true;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ status: "collected", chatbot_replayed: false, idempotent_noop: true }),
    });
  });

  await page.route(`**/api/v1/runs/${runId}/traces/import/preview`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        total_records: 1,
        matched_count: 1,
        unmatched_count: 0,
        ambiguous_count: 0,
        malformed_count: 0,
        can_commit: true,
      }),
    });
  });

  await page.route(`**/api/v1/runs/${runId}/traces/import/commit`, async (route) => {
    importedOffline = true;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ imported_count: 1, chatbot_replayed: false }),
    });
  });

  await page.goto("/");
  await page.getByTestId("nav-runs").click();

  // 1. Open Trace Settings Modal -> Create Connector + No-code Profile + JSON toggle
  await page.getByTestId("open-trace-config-btn").click();
  await page.getByTestId("save-trace-connector-btn").click();
  await page.getByTestId("trace-config-profile-tab").click();
  await page.getByTestId("trace-custom-field-key").fill("combo_price");
  await page.getByTestId("trace-custom-field-path").fill("$.output.card_items[0].price");
  await page.getByTestId("add-trace-custom-field-btn").click();
  await page.getByTestId("toggle-trace-json-mode-btn").click();
  await expect(page.getByTestId("trace-profile-json-textarea")).toContainText("combo_price");
  await page.getByTestId("save-trace-profile-btn").click();
  await page.keyboard.press("Escape");

  // 2. Open Run Detail Tab -> inspect Observed Trace Evidence & Re-fetch
  await page.getByText("Chạy kiểm thử Trace P4.2").click();
  await expect(page.getByText("Trace: 1/1 đã có · 0 thiếu")).toBeVisible();
  await page.getByText("CASE-001").click();
  await expect(page.getByTestId("turn-1-trace-section")).toBeVisible();
  await expect(page.getByTestId("turn-1-trace-fields")).toContainText("lunch_combo_flow");
  await expect(page.getByTestId("turn-1-trace-fields")).toContainText("320");
  await page.screenshot({ path: "test-results/phase42_trace_evidence_vi.png", fullPage: true });

  await page.getByTestId("turn-1-refetch-trace-btn").click();
  await expect.poll(() => refetched).toBe(true);

  // 3. Offline JSON Trace Import preview -> commit
  await page.getByTestId("open-offline-trace-import-btn").click();
  await page
    .getByTestId("offline-trace-json-input")
    .fill('[{"id":"lf-trace-e2e-001","sessionId":"sess-reset-001","turn_index":1}]');
  await page.getByTestId("offline-trace-preview-btn").click();
  await expect(page.getByTestId("offline-trace-preview-summary")).toContainText("Khớp: 1");
  await page.getByTestId("offline-trace-commit-btn").click();
  await expect.poll(() => importedOffline).toBe(true);
});
