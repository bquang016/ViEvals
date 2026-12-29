import { expect, test } from "@playwright/test";

test.use({ channel: "msedge" });

test("Phase 6 Blind Human Review E2E: blind lock -> submit -> AI comparison unlock", async ({
  page,
}) => {
  const projectId = "proj-e2e-p6";
  const queueId = "queue-e2e-1";
  const itemId = "item-e2e-1";
  let submitted = false;

  const lockedItem = {
    id: itemId,
    queue_id: queueId,
    project_id: projectId,
    run_id: "run-e2e-1",
    case_execution_id: "ce-e2e-1",
    case_key: "FG-01",
    conversation_key: "FG-01",
    stratum_key: "ordering",
    sample_kind: "blind_hidden",
    selection_order: 1,
    review_status: "pending",
    version: 1,
    execution_status: "completed",
    case_title: "Order Cơm Tấm",
    blind_locked: true,
    blind_submitted: false,
    current_human_verdict: null,
    current_review_kind: null,
    ai_comparison: null,
    review_history: [],
    turns: [
      {
        turn_execution_id: "te-1",
        turn_index: 1,
        execution_status: "completed",
        input_text: "Cho tôi đặt 1 phần cơm tấm sườn bì chả",
        expected_behavior: "Xác nhận món và hỏi địa chỉ giao hàng",
        expected_output: null,
        actual_response: "Dạ mình đã ghi nhận 1 cơm tấm sườn bì chả. Bạn cho mình xin địa chỉ giao hàng nhé!",
        latency_ms: 145,
        error_code: null,
        error_message: null,
        trace_status: "not_configured",
        trace_missing: true,
        trace_source: null,
        trace_provenance: {},
        normalized_trace: null,
      },
    ],
  };

  const unlockedItem = {
    ...lockedItem,
    sample_kind: "random_stratified",
    review_status: "submitted",
    version: 2,
    blind_locked: false,
    blind_submitted: true,
    current_human_verdict: "PASS",
    current_review_kind: "blind_initial",
    ai_comparison: {
      evaluation_job_id: "job-e2e-1",
      ai_verdict: "PASS",
      ai_reason: "Chatbot xác nhận đúng món và hỏi địa chỉ.",
      ai_score: 1.0,
      agreed_with_human: true,
      frozen: true,
    },
    review_history: [
      {
        id: "hr-e2e-1",
        queue_item_id: itemId,
        reviewer_user_id: "user-1",
        reviewer_name: "qa_e2e",
        review_kind: "blind_initial",
        is_original_blind: true,
        human_verdict: "PASS",
        reason: "Đúng nghiệp vụ đặt món",
        notes: "",
        submitted_at: "2026-12-28T05:20:00Z",
      },
    ],
  };

  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "user-1",
        username: "qa_e2e",
        email: "qa@local.test",
        preferred_locale: "vi",
      }),
    });
  });

  await page.route("**/api/v1/auth/csrf", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ csrf_token: "e2e-csrf" }),
    });
  });

  await page.route("**/api/v1/projects", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        { id: projectId, name: "FoodGo E2E", slug: "foodgo-e2e", created_at: "2026-12-28T00:00:00Z" },
      ]),
    });
  });

  await page.route(`**/api/v1/projects/${projectId}/runs`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [{ id: "run-e2e-1", name: "Run 1", status: "completed" }] }),
    });
  });

  await page.route(`**/api/v1/projects/${projectId}/calibration-sets`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });

  await page.route(`**/api/v1/projects/${projectId}/review-queues`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: queueId,
            project_id: projectId,
            run_id: "run-e2e-1",
            evaluation_job_id: "job-e2e-1",
            calibration_set_id: null,
            name: "OJT Blind Queue",
            sampling_strategy: "random_stratified",
            sampling_seed: "ojt-seed-v1",
            sampling_version: "p6-sampler-v1",
            status: "active",
            total_items: 1,
            reviewed_items: submitted ? 1 : 0,
            qc_finalized_items: 0,
            created_at: "2026-12-28T05:00:00Z",
          },
        ],
      }),
    });
  });

  await page.route(`**/api/v1/projects/${projectId}/review-queues/${queueId}`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: queueId,
        project_id: projectId,
        run_id: "run-e2e-1",
        evaluation_job_id: "job-e2e-1",
        calibration_set_id: null,
        name: "OJT Blind Queue",
        sampling_strategy: "random_stratified",
        sampling_seed: "ojt-seed-v1",
        sampling_version: "p6-sampler-v1",
        status: "active",
        total_items: 1,
        reviewed_items: submitted ? 1 : 0,
        qc_finalized_items: 0,
        created_at: "2026-12-28T05:00:00Z",
        items: [submitted ? unlockedItem : lockedItem],
      }),
    });
  });

  await page.route(
    `**/api/v1/projects/${projectId}/review-queues/${queueId}/items/${itemId}`,
    async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(submitted ? unlockedItem : lockedItem),
      });
    }
  );

  await page.route(
    `**/api/v1/projects/${projectId}/review-queues/${queueId}/items/${itemId}/submit`,
    async (route) => {
      submitted = true;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(unlockedItem),
      });
    }
  );

  await page.route(
    `**/api/v1/projects/${projectId}/review-queues/${queueId}/metrics`,
    async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          queue_id: queueId,
          run_id: "run-e2e-1",
          sampling_strategy: "random_stratified",
          sampling_seed: "ojt-seed-v1",
          sampling_version: "p6-sampler-v1",
          random_stratified: {
            total_pool_cases: 1,
            sampled_cases: 1,
            reviewed_cases: submitted ? 1 : 0,
            unreviewed_cases: submitted ? 0 : 1,
            excluded_cases: 0,
            unknown_cases: 0,
            comparable_cases: submitted ? 1 : 0,
            agreement_count: submitted ? 1 : 0,
            agreement_rate: submitted ? 1.0 : null,
            false_pass_count: 0,
            false_pass_rate: submitted ? 0.0 : null,
            false_fail_count: 0,
            false_fail_rate: submitted ? 0.0 : null,
            coverage_rate: submitted ? 1.0 : 0.0,
            confusion_matrix: {
              tp_pass_pass: submitted ? 1 : 0,
              fp_false_pass: 0,
              fn_false_fail: 0,
              tn_fail_fail: 0,
            },
          },
          priority_critical_fail: {
            total_pool_cases: 0,
            sampled_cases: 0,
            reviewed_cases: 0,
            unreviewed_cases: 0,
            excluded_cases: 0,
            unknown_cases: 0,
            comparable_cases: 0,
            agreement_count: 0,
            agreement_rate: null,
            false_pass_count: 0,
            false_pass_rate: null,
            false_fail_count: 0,
            false_fail_rate: null,
            coverage_rate: null,
            confusion_matrix: { tp_pass_pass: 0, fp_false_pass: 0, fn_false_fail: 0, tn_fail_fail: 0 },
          },
          overall: {
            total_pool_cases: 1,
            sampled_cases: 1,
            reviewed_cases: submitted ? 1 : 0,
            unreviewed_cases: submitted ? 0 : 1,
            excluded_cases: 0,
            unknown_cases: 0,
            comparable_cases: submitted ? 1 : 0,
            agreement_count: submitted ? 1 : 0,
            agreement_rate: submitted ? 1.0 : null,
            false_pass_count: 0,
            false_pass_rate: submitted ? 0.0 : null,
            false_fail_count: 0,
            false_fail_rate: submitted ? 0.0 : null,
            coverage_rate: submitted ? 1.0 : 0.0,
            confusion_matrix: {
              tp_pass_pass: submitted ? 1 : 0,
              fp_false_pass: 0,
              fn_false_fail: 0,
              tn_fail_fail: 0,
            },
          },
          ojt_gate: {
            status: "pending",
            target_agreement: 0.8,
            min_comparable_cases: 20,
            observed_comparable_cases: submitted ? 1 : 0,
            observed_agreement_rate: submitted ? 1.0 : null,
            false_pass_count: 0,
            sample_size_limit_note: "OJT threshold note",
            technical_vs_business_note: "Technical vs business note",
          },
        }),
      });
    }
  );

  await page.goto("http://127.0.0.1:5178", { waitUntil: "domcontentloaded" });

  // Navigate to Blind Review tab
  const navReviews = page.locator('button:has-text("Đánh giá mù QC"), button:has-text("Blind Review")');
  await expect(navReviews.first()).toBeVisible({ timeout: 10000 });
  await navReviews.first().click();

  await expect(page.locator('[data-testid="section-panel-reviews"]')).toBeVisible();
  await expect(page.locator('[data-testid="blind-lock-banner"]')).toBeVisible();
  await expect(page.locator('[data-testid="blind-unlocked-comparison"]')).toHaveCount(0);

  await page.screenshot({ path: "test-results/phase6_01_blind_locked.png", fullPage: true });

  await page.locator('[data-testid="review-reason-input"]').fill("Đúng nghiệp vụ đặt món");
  await page.locator('[data-testid="btn-submit-blind-review"]').click();

  await expect(page.locator('[data-testid="blind-unlocked-comparison"]')).toBeVisible();
  await expect(page.locator('[data-testid="review-history-list"]')).toBeVisible();
  await expect(page.getByText("Chatbot xác nhận đúng món và hỏi địa chỉ.")).toBeVisible();

  await page.screenshot({ path: "test-results/phase6_02_blind_unlocked.png", fullPage: true });
});
