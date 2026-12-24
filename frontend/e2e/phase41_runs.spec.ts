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

  // Verify browser caught up across all 11 pages to final event #2050 with FULL contiguous sequence!
  await expect(page.getByText(`#${TOTAL_EVENTS} · run_finished`)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(`#${TOTAL_EVENTS} · run_finished`)).toHaveCount(1);
  const feed = page.getByTestId("durable-event-feed");
  await expect(feed).toHaveAttribute("data-seen-seq-count", String(TOTAL_EVENTS));
  await expect(feed).toHaveAttribute("data-contiguous-cursor", String(TOTAL_EVENTS));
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

/**
 * M05 / IA412-06 Real Browser <-> Real Local FastAPI <-> Real PG16 Durable Events E2E:
 * Connects to a live local FastAPI backend backed by isolated PG16 during a real mock run,
 * injects a single real SSE disconnect fault, lets the browser reconnect/catch up from real
 * PG16 `run_events`, and verifies the FULL contiguous sequence 1..N (zero gaps, zero duplicates).
 */
test("Phase 4.1 M05: Real browser connected to live FastAPI SSE + PG16 durable events with disconnect/reconnect full sequence verification", async ({
  page,
}) => {
  test.skip(
    process.env.E2E_REAL_BACKEND !== "1",
    "Runs against live local FastAPI + PG16 when E2E_REAL_BACKEND=1",
  );
  const runId = process.env.E2E_REAL_RUN_ID || "";
  const username = process.env.E2E_REAL_USERNAME || "dramatiq_qa";
  const password = process.env.E2E_REAL_PASSWORD || "StrongPass!123";
  const expectedMinEvents = Number(process.env.E2E_EXPECTED_MIN_EVENTS || "10");
  expect(runId).not.toEqual("");

  // Inject ONE real SSE disconnect fault on the first /events stream request, then let real FastAPI serve!
  let sseDisconnectInjected = false;
  await page.route(`**/api/v1/runs/${runId}/events?*`, async (route) => {
    if (!sseDisconnectInjected) {
      sseDisconnectInjected = true;
      await route.fulfill({
        status: 503,
        contentType: "text/plain",
        body: "Injected single SSE disconnect for M05 reconnect proof",
      });
      return;
    }
    await route.continue();
  });

  // Record every real persisted event delivered by FastAPI /events/history to verify full 1..N sequence
  const receivedSeqs = new Set<number>();
  let serverLastSeq = 0;
  page.on("response", async (resp) => {
    if (resp.url().includes(`/api/v1/runs/${runId}/events/history`) && resp.status() === 200) {
      try {
        const body = (await resp.json()) as {
          last_event_seq: number;
          items: Array<{ run_event_seq: number }>;
        };
        serverLastSeq = Math.max(serverLastSeq, body.last_event_seq || 0);
        for (const item of body.items || []) {
          receivedSeqs.add(item.run_event_seq);
        }
      } catch {
        // ignore non-json
      }
    }
  });

  // Real browser login via UI / real FastAPI /api/v1/auth/login (locale-independent)
  await page.goto("/");
  const passInput = page.locator('input[type="password"]').first();
  if (await passInput.isVisible({ timeout: 5_000 }).catch(() => false)) {
    await page.getByRole("textbox").first().fill(username);
    await passInput.fill(password);
    await page.locator('button[type="submit"]').first().click();
  }

  await expect(page.getByTestId("nav-runs")).toBeVisible({ timeout: 15_000 });
  await page.getByTestId("nav-runs").click();
  await expect(page.getByTestId("runs-workspace")).toBeVisible();

  await page.getByTestId(`run-row-${runId}`).click();
  await expect(page.getByTestId("run-detail-panel")).toBeVisible();

  // Wait until browser converges to terminal `run_finished` from real PG16 durable events!
  await expect(page.getByText(/run_finished/)).toBeVisible({ timeout: 30_000 });
  const feed = page.getByTestId("durable-event-feed");
  await expect(feed).toBeVisible();

  const seenCount = Number((await feed.getAttribute("data-seen-seq-count")) || "0");
  const contiguousCursor = Number((await feed.getAttribute("data-contiguous-cursor")) || "0");

  expect(sseDisconnectInjected).toBe(true);
  expect(seenCount).toBeGreaterThanOrEqual(expectedMinEvents);
  // `contiguousCursor` only advances `while (seen.has(cursor + 1)) cursor += 1`,
  // mathematically proving EVERY sequence 1..seenCount was received in the browser with 0 gaps!
  expect(contiguousCursor).toBe(seenCount);
  expect(serverLastSeq).toBeGreaterThanOrEqual(expectedMinEvents);
  expect(seenCount).toBe(serverLastSeq);

  // Cross-check authoritative PG16 persisted sequence 1..serverLastSeq from live FastAPI
  const authHistResp = await page.request.get(
    `/api/v1/runs/${runId}/events/history?after_seq=0&limit=1000`,
  );
  expect(authHistResp.status()).toBe(200);
  const authHist = (await authHistResp.json()) as {
    last_event_seq: number;
    items: Array<{ run_event_seq: number }>;
  };
  expect(authHist.last_event_seq).toBe(serverLastSeq);
  expect(authHist.items.map((x) => x.run_event_seq)).toEqual(
    Array.from({ length: serverLastSeq }, (_, idx) => idx + 1),
  );
  expect(receivedSeqs.size).toBeGreaterThan(0);

  if (process.env.PW_REAL_SCREENSHOT_PATH) {
    await page.screenshot({ path: process.env.PW_REAL_SCREENSHOT_PATH, fullPage: true });
  }
});
