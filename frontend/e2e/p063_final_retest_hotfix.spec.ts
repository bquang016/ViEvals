import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

test.use({ channel: "msedge" });

const MODE = (process.env.P063_MODE || "after").toLowerCase();
const SHOT_DIR =
  process.env.P063_SHOT_DIR ||
  path.resolve(process.cwd(), "test-results/p063_final_retest_hotfix_evidence");
const USERNAME = process.env.E2E_USERNAME || "phase1_smoke_admin";
const PASSWORD = process.env.E2E_PASSWORD || "Phase1SmokePass!99";
const API_BASE = process.env.E2E_API_BASE || "http://127.0.0.1:8100";

function ensureShotDir() {
  fs.mkdirSync(SHOT_DIR, { recursive: true });
}

interface SeededFixture {
  projectId: string;
  draftDatasetId: string;
  draftDatasetName: string;
  publishedDatasetName: string;
  targetName: string;
  runName: string;
  headers: Record<string, string>;
}

async function login(page: Page): Promise<string> {
  await page.goto("/", { waitUntil: "networkidle" });
  const loginVisible = await page
    .locator('input[name="username"]')
    .isVisible()
    .catch(() => false);
  if (loginVisible) {
    await page.fill('input[name="username"]', USERNAME);
    await page.fill('input[name="password"]', PASSWORD);
    await page.click('button[type="submit"]');
    await expect(page.getByTestId("signed-in-user")).toBeVisible({ timeout: 15_000 });
  }
  const csrfRes = await page.request.get(`${API_BASE}/api/v1/auth/csrf`);
  const csrfJson = (await csrfRes.json()) as { csrf_token: string };
  return csrfJson.csrf_token;
}

async function seedFixtureInCurrentProject(page: Page, csrfToken: string): Promise<SeededFixture> {
  const headers = { "X-CSRF-Token": csrfToken, Origin: "http://127.0.0.1:5178" };
  const projsRes = await page.request.get(`${API_BASE}/api/v1/projects`);
  const projs = (await projsRes.json()) as Array<{ id: string; name: string }>;
  const proj = projs.find((p) => p.name === "E2E FoodGo Edited") ?? projs[0];
  expect(proj).toBeTruthy();

  const tag = `${MODE}-${Date.now().toString().slice(-5)}`;
  const draftDatasetName = `P063 Draft WB ${tag}`;
  const publishedDatasetName = `P063 Pub DS ${tag}`;
  const targetName = `P063 Target ${tag}`;
  const runName = `P063 Mock Run ${tag}`;

  // 1) Create Draft Dataset (H01 workbook import -> draft -> publish will run directly in browser UI)
  const dsDraftRes = await page.request.post(`${API_BASE}/api/v1/projects/${proj.id}/datasets`, {
    headers,
    data: { name: draftDatasetName, description: "P063 H01 E2E fixture" },
  });
  expect(dsDraftRes.status()).toBe(201);
  const dsDraft = (await dsDraftRes.json()) as { id: string };

  // 2) Create Published Dataset (for H02 Live Preflight & H03 Run detail)
  const dsPubRes = await page.request.post(`${API_BASE}/api/v1/projects/${proj.id}/datasets`, {
    headers,
    data: { name: publishedDatasetName, description: "P063 H02/H03 E2E fixture" },
  });
  expect(dsPubRes.status()).toBe(201);
  const dsPub = (await dsPubRes.json()) as { id: string };
  await page.request.post(`${API_BASE}/api/v1/datasets/${dsPub.id}/cases`, {
    headers,
    data: {
      external_case_key: `P063-PUB-${tag}`,
      title: "Published case for preflight",
      lifecycle_status: "ready",
      turns: [
        {
          turn_index: 1,
          input_type: "text",
          input_payload: { text: "Xin chao" },
          expected_behavior: "Chao lai lich su",
        },
      ],
    },
  });
  const pubVerRes = await page.request.post(`${API_BASE}/api/v1/datasets/${dsPub.id}/publish`, {
    headers,
    data: {},
  });
  expect(pubVerRes.status()).toBe(200);
  const pubVer = (await pubVerRes.json()) as { id: string };

  // 3) Create Target (REST, local mock endpoint)
  const tgtRes = await page.request.post(`${API_BASE}/api/v1/projects/${proj.id}/targets`, {
    headers,
    data: {
      name: targetName,
      target_type: "chatbot",
      adapter_type: "rest",
      environment: "test",
      initial_config: { endpoint_url: "http://127.0.0.1:8199/chat", auth_type: "none" },
    },
  });
  expect(tgtRes.status()).toBe(201);
  const tgt = (await tgtRes.json()) as { id: string };
  const tvListRes = await page.request.get(`${API_BASE}/api/v1/targets/${tgt.id}/versions`);
  const tvList = (await tvListRes.json()) as Array<{ id: string }>;
  const tvId = tvList[0].id;

  // 4) Create Mock Run (ZERO paid calls!) so H03 has a real Run Detail without trace
  const preRes = await page.request.post(`${API_BASE}/api/v1/projects/${proj.id}/runs/preflight`, {
    headers,
    data: {
      name: runName,
      run_mode: "mock",
      dataset_version_id: pubVer.id,
      target_version_id: tvId,
    },
  });
  expect(preRes.status()).toBe(200);
  const pre = (await preRes.json()) as { preflight_token: string };
  const runRes = await page.request.post(`${API_BASE}/api/v1/projects/${proj.id}/runs`, {
    headers,
    data: {
      name: runName,
      run_mode: "mock",
      dataset_version_id: pubVer.id,
      target_version_id: tvId,
      preflight_token: pre.preflight_token,
    },
  });
  expect(runRes.status()).toBe(201);

  return {
    projectId: proj.id,
    draftDatasetId: dsDraft.id,
    draftDatasetName,
    publishedDatasetName,
    targetName,
    runName,
    headers,
  };
}

test.describe(`VIEVALS-P06.3 Real Browser E2E (${MODE.toUpperCase()})`, () => {
  test.setTimeout(60_000);

  test("H01 + H02 + H03 on actual served :5178 UI", async ({ page }) => {
    ensureShotDir();
    const csrf = await login(page);
    const fx = await seedFixtureInCurrentProject(page, csrf);
    await page.reload({ waitUntil: "domcontentloaded" });
    await expect(page.getByTestId("signed-in-user")).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByRole("combobox", { name: /Chọn dự án|Select project/i }).first(),
    ).toContainText("E2E FoodGo Edited", { timeout: 10_000 });

    // --- H01 (BUG-010 RT03): Datasets -> Draft -> Tích hợp Workbook ---
    await page.getByRole("button", { name: /Datasets & Test Cases/i }).click();
    await page.waitForTimeout(800);
    const dsItem = page.getByRole("button", { name: new RegExp(fx.draftDatasetName, "i") }).first();
    await expect(dsItem).toBeVisible({ timeout: 10_000 });
    await dsItem.evaluate((el) => (el as HTMLElement).click());
    await page.waitForTimeout(800);
    await page.getByTestId("dataset-tab-integration").evaluate((el) => (el as HTMLElement).click());
    await page.waitForTimeout(600);
    // Execute actual UI workbook load -> commit draft workflow
    await page.getByTestId("p40-toggle-advanced").evaluate((el) => (el as HTMLElement).click());
    await page.waitForTimeout(300);
    await page.getByTestId("load-synthetic-foodgo").evaluate((el) => (el as HTMLElement).click());
    await page.waitForTimeout(800);
    await page.getByTestId("p40-commit-draft").evaluate((el) => (el as HTMLElement).click());
    await page.waitForTimeout(1500);

    const headerPublishCount = await page.getByTestId("open-publish-dataset").count();
    const p40PublishCount = await page.getByTestId("p40-publish-btn").count();
    await page.screenshot({
      path: path.join(SHOT_DIR, `${MODE}_h01_datasets_publish_cta.png`),
      fullPage: false,
    });
    console.log(
      `[H01:${MODE}] open-publish-dataset=${headerPublishCount}, p40-publish-btn=${p40PublishCount}`,
    );

    if (MODE === "before") {
      expect(headerPublishCount).toBe(1);
      expect(p40PublishCount).toBe(1);
    } else {
      expect(headerPublishCount).toBe(1);
      expect(p40PublishCount).toBe(0);
      // Also verify publishing via the single CTA creates strictly 1 immutable snapshot (API persisted check)
      await page.getByTestId("open-publish-dataset").click();
      await page.getByTestId("confirm-publish-dataset").click();
      await page.waitForTimeout(900);
      await expect(page.getByText(/Immutable/i).first()).toBeVisible({ timeout: 10_000 });
      await expect(page.getByTestId("open-publish-dataset")).toHaveCount(0);

      const versRes = await page.request.get(`${API_BASE}/api/v1/datasets/${fx.draftDatasetId}/versions`);
      expect(versRes.status()).toBe(200);
      const vers = (await versRes.json()) as Array<{
        version_number: number;
        status: string;
        is_immutable: boolean;
        content_hash?: string;
      }>;
      const publishedVers = vers.filter((v) => v.status === "published");
      expect(publishedVers).toHaveLength(1);
      expect(publishedVers[0].version_number).toBe(1);
      expect(publishedVers[0].is_immutable).toBe(true);
      expect((publishedVers[0].content_hash ?? "").length).toBeGreaterThanOrEqual(32);

      // Negative publish guard: re-publishing already-published dataset (no draft) MUST be rejected
      const dupPubRes = await page.request.post(`${API_BASE}/api/v1/datasets/${fx.draftDatasetId}/publish`, {
        headers: fx.headers,
        data: {},
      });
      expect([400, 409, 422]).toContain(dupPubRes.status());

      // Negative publish guard: empty draft dataset (0 cases) MUST be blocked from publishing
      const emptyDsRes = await page.request.post(`${API_BASE}/api/v1/projects/${fx.projectId}/datasets`, {
        headers: fx.headers,
        data: { name: `P063 Empty Guard ${Date.now().toString().slice(-4)}`, description: "Negative publish guard" },
      });
      expect(emptyDsRes.status()).toBe(201);
      const emptyDs = (await emptyDsRes.json()) as { id: string };
      const emptyPubRes = await page.request.post(`${API_BASE}/api/v1/datasets/${emptyDs.id}/publish`, {
        headers: fx.headers,
        data: {},
      });
      expect([400, 409, 422]).toContain(emptyPubRes.status());
      console.log(
        `[H01:after:persisted] publishedVersions=${publishedVers.length} v=${publishedVers[0].version_number} dupStatus=${dupPubRes.status()} emptyGuardStatus=${emptyPubRes.status()}`,
      );
    }

    // --- H02 (BUG-016 RT06): Execution Runs -> New Run -> Live Preflight (ZERO live calls) ---
    await page.getByRole("button", { name: /Execution Runs/i }).click();
    await page.waitForTimeout(600);
    await page.getByTestId("open-create-run-btn").click();
    await page.waitForTimeout(500);

    // Select Published Dataset (SelectMenu renders option buttons)
    const dsCombo = page.getByRole("combobox", { name: /Published dataset version/i }).first();
    await dsCombo.click();
    await page.getByRole("button", { name: new RegExp(fx.publishedDatasetName, "i") }).first().click();
    await page.waitForTimeout(200);

    // Select Target Version
    const tgtCombo = page.getByRole("combobox", { name: /Target version/i }).first();
    await tgtCombo.click();
    await page.getByRole("button", { name: new RegExp(fx.targetName, "i") }).first().click();
    await page.waitForTimeout(200);

    // Switch Run Mode to Live
    const modeCombo = page.getByRole("combobox", { name: /Run mode/i }).first();
    await modeCombo.click();
    await page.getByRole("button", { name: /Live|Chạy thật/i }).first().click();
    await page.waitForTimeout(200);

    const preflightPromise = page.waitForResponse(
      (res) => res.url().includes("/runs/preflight") && res.request().method() === "POST",
      { timeout: 15_000 },
    );
    await page.getByTestId("run-preflight-btn").click();
    const preflightRes = await preflightPromise;
    expect(preflightRes.status()).toBe(200);
    const preflightJson = (await preflightRes.json()) as {
      effective_max_requests: number;
      warnings: Array<{ code: string; message: string }>;
    };
    const expectedCap = preflightJson.effective_max_requests;
    await page.waitForTimeout(400);

    const preflightDialog = page.locator('[role="dialog"]').last();
    await expect(preflightDialog).toBeVisible({ timeout: 10_000 });
    const visibleText = await preflightDialog.innerText();
    await page.screenshot({
      path: path.join(SHOT_DIR, `${MODE}_h02_live_preflight.png`),
      fullPage: false,
    });
    console.log(
      `[H02:${MODE}] effective_max_requests=${expectedCap} warnings=${JSON.stringify(preflightJson.warnings)}`,
    );

    if (MODE === "before") {
      expect(visibleText).toContain("UNKNOWN_COST_NO_HARD_MONETARY_CAP");
      expect(visibleText).toContain("Target monetary cost is Unknown");
    } else {
      const primaryWarning = page.getByTestId("preflight-warning-primary").first();
      await expect(primaryWarning).toBeVisible();
      const primaryText = await primaryWarning.innerText();
      expect(primaryText).toContain(
        `Chưa xác định được chi phí từ chatbot. Lượt chạy này được giới hạn tối đa ${expectedCap} yêu cầu.`,
      );
      expect(primaryText).not.toContain("UNKNOWN_COST_NO_HARD_MONETARY_CAP");
      expect(primaryText).not.toContain("Target monetary cost is Unknown");

      // Technical diagnostic MUST be collapsed by default, and reveal raw code only when expanded
      const techDetails = page.getByTestId("preflight-warning-technical").first();
      await expect(techDetails).toBeVisible();
      expect(await techDetails.getAttribute("open")).toBeNull();
      await techDetails.locator("summary").click();
      await expect(techDetails).toHaveAttribute("open", "");
      const techText = await techDetails.innerText();
      expect(techText).toContain("[UNKNOWN_COST_NO_HARD_MONETARY_CAP]");
      expect(techText).toContain(`${expectedCap} requests`);

      // Hard request cap & Live guardrail remain intact (zero paid live calls executed)
      expect(expectedCap).toBeGreaterThan(0);
      expect(visibleText).toContain(String(expectedCap));
      console.log(
        `[H02:after:guardrails] dynamicCap=${expectedCap} collapsedByDefault=true techRevealed=true`,
      );
    }

    // Close Create Run modal without creating/starting a Live run (ZERO paid calls!)
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);

    // --- H03 (BUG-002 RT12): Run Detail Trace CTA + Targets & Versions Trace CTA ---
    await page.getByText(fx.runName, { exact: false }).first().click();
    await page.waitForTimeout(800);
    const runDetailTraceBtnCount = await page.getByTestId("run-detail-open-trace-config").count();
    await page.screenshot({
      path: path.join(SHOT_DIR, `${MODE}_h03_run_detail_trace.png`),
      fullPage: false,
    });
    console.log(`[H03:${MODE}] run-detail-open-trace-config=${runDetailTraceBtnCount}`);

    if (MODE === "before") {
      expect(runDetailTraceBtnCount).toBe(0);
    } else {
      expect(runDetailTraceBtnCount).toBeGreaterThanOrEqual(1);
      await page.getByTestId("run-detail-open-trace-config").first().click();
      await page.waitForTimeout(400);
      await expect(
        page.getByText(/Cấu hình Trace & Trích xuất bằng chứng|Trace Connector/i).first(),
      ).toBeVisible({ timeout: 10_000 });
      await page.screenshot({
        path: path.join(SHOT_DIR, `${MODE}_h03_run_detail_trace_modal.png`),
        fullPage: false,
      });
      await page.keyboard.press("Escape");
      await page.waitForTimeout(300);
    }

    // Targets & Versions -> Trace status banner + click NEW banner CTA opens TraceConfigModal
    await page.getByRole("button", { name: /Targets & Phiên bản/i }).click();
    await page.waitForTimeout(600);
    const targetTraceBtn = page.getByTestId("open-target-trace-config");
    await expect(targetTraceBtn).toBeVisible({ timeout: 10_000 });
    if (MODE === "after") {
      const banner = page.getByTestId("targets-trace-status-banner");
      await expect(banner).toBeVisible({ timeout: 10_000 });
      const bannerText = await banner.innerText();
      // Truthful unconfigured/configured status (never equating connector with live trace working)
      expect(bannerText).toMatch(/Chưa cấu hình Trace|Đã cấu hình Trace/);
      // Click the NEW banner CTA (targets-trace-banner-cta)
      const bannerCta = page.getByTestId("targets-trace-banner-cta");
      await expect(bannerCta).toBeEnabled();
      await bannerCta.click();
      await page.waitForTimeout(400);
      await expect(
        page.getByText(/Cấu hình Trace & Trích xuất bằng chứng|Trace Connector/i).first(),
      ).toBeVisible({ timeout: 10_000 });
      await page.screenshot({
        path: path.join(SHOT_DIR, `${MODE}_h03_targets_trace_modal.png`),
        fullPage: false,
      });
      await page.keyboard.press("Escape");
      await page.waitForTimeout(200);
      console.log(`[H03:after:targets] bannerText=${bannerText.replace(/\s+/g, " ")} bannerCtaOpenedModal=true`);
    } else {
      await targetTraceBtn.click();
      await page.waitForTimeout(400);
      await expect(
        page.getByText(/Cấu hình Trace & Trích xuất bằng chứng|Trace Connector/i).first(),
      ).toBeVisible({ timeout: 10_000 });
      await page.screenshot({
        path: path.join(SHOT_DIR, `${MODE}_h03_targets_trace_modal.png`),
        fullPage: false,
      });
      await page.keyboard.press("Escape");
    }
  });
});
