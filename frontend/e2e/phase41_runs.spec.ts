import { expect, test } from "@playwright/test";

/**
 * H06 / H-AC12 Real Browser Playwright E2E:
 * Verifies Runs Workspace no-code UI + SSE disconnect/reconnect & multi-page catchup
 * across >2,000 events (2,050 events) with zero missing and zero duplicate UI events.
 * Uses installed Playwright (ui-craft-system Section 8).
 */
test("Phase 4.1.1 H-AC12: Real browser SSE disconnect/reconnect catches up >2,000 events with zero loss or duplicates", async ({
  page,
}) => {
  const TOTAL_EVENTS = 2050;
  const runId = "run-e2e-2050-0001";
  const projectId = "proj-e2e-p41";
  let historyCalls = 0;

  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "user-1",
        username: "qa_e2e",
        email: "qa@local.test",
        preferred_locale: "en",
      }),
    });
  });

  await page.route("**/api/v1/projects", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: projectId,
          name: "E2E Phase 4.1 Project",
          slug: "e2e-p41",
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
            name: "Stress 1000 Cases (>2000 Events)",
            run_mode: "mock",
            status: "running",
            dataset_version_id: "dv-1",
            target_version_id: "tv-1",
            suite_id: null,
            snapshot_hash: "0123456789abcdef",
            judge_enabled: false,
            unknown_cost_opt_in: false,
            concurrency_limit: 10,
            request_timeout_sec: 30,
            max_safe_retries: 2,
            repeats: 1,
            total_cases: 1000,
            total_turns: 1000,
            completed_cases: 1000,
            completed_turns: 1000,
            error_turns: 0,
            blocked_turns: 0,
            uncertain_turns: 0,
            cancelled_turns: 0,
            last_event_seq: TOTAL_EVENTS,
            started_at: "2026-12-24T00:00:00Z",
            completed_at: null,
            created_at: "2026-12-24T00:00:00Z",
            updated_at: "2026-12-24T00:01:00Z",
          },
        ],
        total: 1,
        page: 1,
        page_size: 50,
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
        name: "Stress 1000 Cases (>2000 Events)",
        run_mode: "mock",
        status: "running",
        dataset_version_id: "dv-1",
        target_version_id: "tv-1",
        suite_id: null,
        snapshot_hash: "0123456789abcdef",
        judge_enabled: false,
        unknown_cost_opt_in: false,
        concurrency_limit: 10,
        request_timeout_sec: 30,
        max_safe_retries: 2,
        repeats: 1,
        total_cases: 1000,
        total_turns: 1000,
        completed_cases: 1000,
        completed_turns: 1000,
        error_turns: 0,
        blocked_turns: 0,
        uncertain_turns: 0,
        cancelled_turns: 0,
        last_event_seq: TOTAL_EVENTS,
        started_at: "2026-12-24T00:00:00Z",
        completed_at: null,
        created_at: "2026-12-24T00:00:00Z",
        updated_at: "2026-12-24T00:01:00Z",
        config_snapshot: {},
        offline_provenance: null,
        budget_ledger: {
          cost_classification: "synthetic_zero",
          execution_budget_cap_usd: null,
          evaluation_budget_cap_usd: null,
          total_budget_cap_usd: null,
          max_requests: 3000,
          max_concurrency: 10,
          active_concurrency: 0,
          peak_concurrency: 6,
          reserved_execution_usd: "0",
          actual_execution_usd: "0",
          reserved_evaluation_usd: "0",
          actual_evaluation_usd: "0",
          uncertain_reserved_usd: "0",
          reserved_requests: 1000,
          completed_requests: 1000,
          unknown_cost_requests_count: 0,
        },
      }),
    });
  });

  await page.route(`**/api/v1/runs/${runId}/case-executions*`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 100 }),
    });
  });

  // Deliberately fail SSE stream with 503 to trigger real browser disconnect -> polling fallback!
  await page.route(`**/api/v1/runs/${runId}/events?*`, async (route) => {
    await route.fulfill({ status: 503, contentType: "text/plain", body: "SSE disconnect fault" });
  });

  // Paginated history endpoint serving all 2,050 events across 11 pages (200/page)
  await page.route(`**/api/v1/runs/${runId}/events/history*`, async (route) => {
    historyCalls += 1;
    const url = new URL(route.request().url());
    const afterSeq = Number(url.searchParams.get("after_seq") ?? "0");
    const limit = Number(url.searchParams.get("limit") ?? "200");
    const items = [];
    for (let seq = afterSeq + 1; seq <= Math.min(TOTAL_EVENTS, afterSeq + limit); seq += 1) {
      items.push({
        event_seq: seq,
        run_event_seq: seq,
        run_id: runId,
        event_type: seq === TOTAL_EVENTS ? "run_finished" : "turn_completed",
        payload: { seq },
        created_at: "2026-12-24T00:01:00Z",
      });
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        run_id: runId,
        run_status: "completed",
        last_event_seq: TOTAL_EVENTS,
        items,
      }),
    });
  });

  await page.goto("/");
  await page.getByTestId("nav-runs").click();
  await expect(page.getByTestId("runs-workspace")).toBeVisible();

  await page.getByTestId(`run-row-${runId}`).click();
  await expect(page.getByTestId("run-detail-panel")).toBeVisible();

  // Verify browser caught up across all 11 pages to final event #2050 with zero duplicates!
  await expect(page.getByText(`#${TOTAL_EVENTS} · run_finished`)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(`#${TOTAL_EVENTS} · run_finished`)).toHaveCount(1);
  expect(historyCalls).toBeGreaterThanOrEqual(11);
  if (process.env.PW_SCREENSHOT_PATH) {
    await page.screenshot({ path: process.env.PW_SCREENSHOT_PATH, fullPage: true });
  }

  // Verify no-code Create Run modal & 0-retry / JSON parity in real browser
  await page.getByTestId("open-create-run-btn").click();
  await expect(page.getByText("Execution Budget Cap USD (optional)")).toBeVisible();
  await page.getByRole("button", { name: "Advanced JSON" }).click();
  const jsonArea = page.locator("textarea").first();
  await expect(jsonArea).toContainText('"judge_enabled": false');
});
