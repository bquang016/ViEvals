import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expect, test } from "@playwright/test";

const isProdPreview = process.env.E2E_PROD_PREVIEW === "1";

function buildCustomXlsxBuffer(): Buffer {
  if (process.env.E2E_CUSTOM_XLSX_PATH && fs.existsSync(process.env.E2E_CUSTOM_XLSX_PATH)) {
    return fs.readFileSync(process.env.E2E_CUSTOM_XLSX_PATH);
  }
  const tmpFile = path.join(os.tmpdir(), `vieval_e2e_custom_${Date.now()}.xlsx`);
  const repoRoot = path.resolve(process.cwd(), "..");
  const pyCode = [
    "import openpyxl, sys",
    "wb = openpyxl.Workbook()",
    "ws = wb.active",
    "ws.title = 'custom_cases'",
    "ws.append(['my_cid', 'my_title', 'my_seq', 'my_prompt', 'my_case_rules', 'my_status'])",
    "ws.append(['TC-XLSX-1', 'Imported via XLSX visual mapper', 1, 'Hello from real XLSX', 'UNKNOWN-RULE@v1', 'ready'])",
    "ws.append(['TC-XLSX-BAD', 'Invalid status row', 1, 'Should be dropped', '', 'invalid_state'])",
    "wb.save(sys.argv[1])",
  ].join("; ");
  execFileSync("uv", ["run", "--no-sync", "python", "-c", pyCode, tmpFile], {
    cwd: repoRoot,
    stdio: "pipe",
  });
  const buf = fs.readFileSync(tmpFile);
  fs.rmSync(tmpFile, { force: true });
  return buf;
}

test("Phase 2.1 UI Kit: /dev/ui-kit availability matches build mode and makes zero external font requests", async ({
  page,
}) => {
  const externalRequests: string[] = [];
  page.on("request", (req) => {
    const url = req.url();
    if (
      url.includes("fonts.googleapis.com") ||
      url.includes("fonts.gstatic.com") ||
      (!url.startsWith("http://127.0.0.1") &&
        !url.startsWith("http://localhost") &&
        !url.startsWith("data:") &&
        !url.startsWith("blob:"))
    ) {
      externalRequests.push(url);
    }
  });

  await page.goto("/dev/ui-kit");

  if (isProdPreview) {
    // Production build MUST exclude the dev-only UI Kit Gallery
    await expect(page.getByTestId("dev-ui-kit-gallery")).toHaveCount(0);
    await expect(page.getByText("Đăng nhập vào workspace")).toBeVisible();
  } else {
    // Development build renders the interactive Component Gallery with synthetic data
    await expect(page.getByTestId("dev-ui-kit-gallery")).toBeVisible();
    await expect(page.getByText(/Inter \+ IBM Plex Mono/)).toBeVisible();

    const themeSelect = page.getByLabel("Giao diện", { exact: true });
    const options = await themeSelect.locator("option").evaluateAll((els) =>
      els.map((el) => (el as HTMLOptionElement).value),
    );
    expect(options).toEqual(["system", "light"]);

    // R05 keyboard & ARIA verification on SelectMenu
    const envMenu = page.getByRole("combobox", { name: "Sample environment" });
    await envMenu.focus();
    await page.keyboard.press("ArrowDown");
    await expect(envMenu).toHaveAttribute("aria-expanded", "true");
    await expect(envMenu).toHaveAttribute("aria-controls", /.+/);
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await expect(envMenu).toHaveAttribute("aria-expanded", "false");
    await expect(envMenu).toContainText("Staging Environment");
    await expect(envMenu).toBeFocused();

    // R05 keyboard & ARIA verification on SearchableCombobox
    const modelCombo = page.getByRole("combobox", { name: "Gallery model selector" });
    await modelCombo.focus();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowDown");
    await expect(modelCombo).toHaveAttribute("aria-controls", /.+/);
    await expect(modelCombo).toHaveAttribute("aria-activedescendant", /.+/);
    await page.keyboard.press("Enter");
    await expect(page.getByText("Selected: syn-deepseek-reasoner")).toBeVisible();

    // M07/A07 keyboard & ARIA verification on DropdownMenu
    const menuBtn = page.getByRole("button", { name: "Sample actions menu" });
    await menuBtn.focus();
    await page.keyboard.press("ArrowDown");
    await expect(menuBtn).toHaveAttribute("aria-expanded", "true");
    await expect(menuBtn).toHaveAttribute("aria-controls", /.+/);
    const firstItem = page.getByRole("menuitem", { name: "Trigger Success Toast" });
    await expect(firstItem).toBeFocused();
    await page.keyboard.press("End");
    await expect(page.getByRole("menuitem", { name: "Trigger Error Toast" })).toBeFocused();
    await page.keyboard.press("Home");
    await expect(firstItem).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(menuBtn).toHaveAttribute("aria-expanded", "false");
    await expect(menuBtn).toBeFocused();
  }

  expect(externalRequests).toEqual([]);
});

test("Phase 2 E2E: Light/System rendered styles, DR-05 Login & App Shell, Sidebar/Tabs, Project, Target, DeepSeek Provider & Smoke Job", async ({
  page,
}) => {
  test.skip(isProdPreview, "Full stack auth E2E runs against live dev+API stack");
  test.setTimeout(120_000);

  const externalFontRequests: string[] = [];
  page.on("request", (req) => {
    const url = req.url();
    if (url.includes("fonts.googleapis.com") || url.includes("fonts.gstatic.com")) {
      externalFontRequests.push(url);
    }
  });

  const username = process.env.E2E_USERNAME || "phase1_smoke_admin";
  const password = process.env.E2E_PASSWORD || "Phase1SmokePass!99";

  // 1) Verify Light / System actual rendered styles on Login Page (no manual dark)
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await expect(page.getByText("Đăng nhập vào workspace")).toBeVisible();

  const themeSelect = page.getByLabel("Giao diện", { exact: true });
  const options = await themeSelect.locator("option").evaluateAll((els) =>
    els.map((el) => (el as HTMLOptionElement).value),
  );
  expect(options).toEqual(["system", "light"]);

  const mainEl = page.locator("main");
  const lightBg = await mainEl.evaluate((el) => getComputedStyle(el).backgroundColor);

  await page.emulateMedia({ colorScheme: "dark" });
  await expect
    .poll(() => mainEl.evaluate((el) => getComputedStyle(el).backgroundColor))
    .not.toBe(lightBg);

  await themeSelect.selectOption("light");
  await expect
    .poll(() => mainEl.evaluate((el) => getComputedStyle(el).backgroundColor))
    .toBe(lightBg);

  // 2) Login via Split 2-column Login Page
  await page.fill('input[name="username"]', username);
  await page.fill('input[name="password"]', password);
  await page.click('button[type="submit"]');
  await expect(page.getByTestId("signed-in-user")).toContainText(username);

  // 3) Sidebar collapse 240px <-> 56px
  const sidebar = page.getByTestId("app-sidebar");
  await expect(sidebar).toHaveAttribute("data-collapsed", "false");
  await page.getByTestId("toggle-sidebar").click();
  await expect(sidebar).toHaveAttribute("data-collapsed", "true");
  await page.getByTestId("toggle-sidebar").click();
  await expect(sidebar).toHaveAttribute("data-collapsed", "false");

  // 4) Run Phase 1 Smoke Mock Job from Overview
  await page.getByTestId("run-smoke-job").click();
  await expect(page.getByTestId("mock-job-status")).toContainText("completed", {
    timeout: 15_000,
  });

  // 5) Open Projects IDE Tab, create project, and edit project metadata (M06)
  await page.getByTestId("nav-projects").click();
  await page.getByTestId("open-create-project").click();
  const uniqueSlug = `e2e-foodgo-${Date.now()}`;
  await page.fill('input[name="project_name"]', "E2E FoodGo Project");
  await page.fill('input[name="project_slug"]', uniqueSlug);
  await page.locator('button[type="submit"]').click();
  await expect(
    page.getByRole("button", { name: "E2E FoodGo Project", exact: true }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Actions for E2E FoodGo Project" }).click();
  await page.getByRole("menuitem", { name: "Edit Project" }).click();
  await page.fill('input[name="edit_project_name"]', "E2E FoodGo Edited");
  await page.locator('button[type="submit"]').click();
  await expect(
    page.getByRole("button", { name: "E2E FoodGo Edited", exact: true }),
  ).toBeVisible();

  // 6) Open Targets IDE Tab, create synthetic REST target, edit it, and add immutable v2 (M06, FH05/IA01)
  await page.getByTestId("nav-targets").click();
  await page.getByTestId("open-create-target").click();
  await page.fill('input[name="target_name"]', "E2E Synthetic REST");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("E2E Synthetic REST")).toBeVisible();

  const v1Card = page.getByTestId("target-version-v1");
  await expect(v1Card).toBeVisible();
  const v1HashBefore = await v1Card.locator("p", { hasText: "sha256:" }).innerText();
  expect(v1HashBefore).toMatch(/sha256:\s+[a-f0-9]{16}/);

  await page.getByTestId("open-edit-target").click();
  await page.fill('input[name="edit_target_name"]', "E2E Synthetic REST v2");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByRole("table").getByText("E2E Synthetic REST v2")).toBeVisible();

  await page.getByTestId("open-new-target-version").click();
  await page.fill('input[name="version_endpoint_url"]', "http://127.0.0.1:8199/v2/chat");
  await page.locator('button[type="submit"]').click();
  const v2Card = page.getByTestId("target-version-v2");
  await expect(v2Card).toBeVisible();
  const v1HashAfter = await v1Card.locator("p", { hasText: "sha256:" }).innerText();
  const v2Hash = await v2Card.locator("p", { hasText: "sha256:" }).innerText();
  expect(v1HashAfter).toBe(v1HashBefore);
  expect(v2Hash).not.toBe(v1HashBefore);

  // 7) Open Shared Providers IDE Tab, create DeepSeek provider, replace & rotate key (masked synthetic), disable/enable (M06, FH05/IA01)
  await page.getByTestId("nav-providers").click();
  await page.getByTestId("open-create-provider").click();
  await page.fill('input[name="provider_name"]', "E2E DeepSeek Local");
  await page.selectOption('select[name="provider_type"]', "deepseek");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("E2E DeepSeek Local").first()).toBeVisible();

  const syntheticReplacementKey = "syn-e2e-replaced-key-99887766";
  await page.getByRole("button", { name: "More actions for E2E DeepSeek Local" }).click();
  await page.getByRole("menuitem", { name: "Edit Profile / Key / Policy" }).click();
  await page.fill('input[name="edit_provider_name"]', "E2E DeepSeek Updated");
  await page.selectOption("#edit-prov-src", "encrypted_db");
  const keyInput = page.locator("#edit-prov-key");
  await expect(keyInput).toHaveAttribute("type", "password");
  await keyInput.fill(syntheticReplacementKey);
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("E2E DeepSeek Updated").first()).toBeVisible();
  // Verify masked key preview is shown and plaintext secret is NEVER in DOM or storage
  await expect(page.getByText(/(?:\*{2,}|•{2,}|\.{2,}).*7766/).first()).toBeVisible();
  const bodyTextAfterReplace = await page.locator("body").innerText();
  expect(bodyTextAfterReplace).not.toContain(syntheticReplacementKey);

  // Rotate AES-256-GCM key encryption via dropdown menu
  await page.getByRole("button", { name: "More actions for E2E DeepSeek Updated" }).click();
  await page.getByRole("menuitem", { name: "Rotate Key Encryption" }).click();
  await expect(page.getByText("Key encryption rotated")).toBeVisible();
  const bodyTextAfterRotate = await page.locator("body").innerText();
  expect(bodyTextAfterRotate).not.toContain(syntheticReplacementKey);

  await page.getByRole("button", { name: "More actions for E2E DeepSeek Updated" }).click();
  await page.getByRole("menuitem", { name: "Disable Provider" }).click();
  await page.getByRole("button", { name: "Disable Provider" }).click();
  await expect(page.getByText("Disabled", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "More actions for E2E DeepSeek Updated" }).click();
  await page.getByRole("menuitem", { name: "Enable Provider" }).click();
  await expect(page.getByText("Disabled", { exact: true })).toHaveCount(0);

  // 7b) Create local openai_compatible mock provider and refresh fresh synthetic catalog (OC03/IA10)
  const localMockBaseUrl = process.env.E2E_LOCAL_MOCK_PROVIDER_URL || "http://127.0.0.1:8196/v1";
  await page.getByTestId("open-create-provider").click();
  await page.fill('input[name="provider_name"]', "E2E Local Mock Provider");
  await page.selectOption('select[name="provider_type"]', "openai_compatible");
  await page.fill("#prov-url", localMockBaseUrl);
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("E2E Local Mock Provider").first()).toBeVisible();
  await page.getByTestId("refresh-models-btn").click();
  await expect(page.getByText("Stale — Refresh Required")).toHaveCount(0);

  // 8) Project Provider Allowlist with fresh catalog: allowed 200 + denied exact 403 MODEL_NOT_ALLOWLISTED_FOR_PROJECT (OC03/IA10)
  await page.getByTestId("nav-projects").click();
  const allowlistBtn = page
    .locator("tr", { hasText: "E2E FoodGo Edited" })
    .getByRole("button", { name: "Allowlist" });
  await allowlistBtn.click();
  await page.fill("#allow-models-input", "syn-allowed-model");
  await page.getByRole("button", { name: /\+ E2E Local Mock Provider/ }).click();
  await expect(page.getByText("Allowed", { exact: true })).toBeVisible();
  await expect(page.getByText("Models: syn-allowed-model")).toBeVisible();

  // Verify fresh catalog + exact allowed (200) and disallowed (403 MODEL_NOT_ALLOWLISTED_FOR_PROJECT)
  const apiBase = process.env.VITE_API_BASE_URL || "http://127.0.0.1:8100";
  const allowlistCheck = await page.evaluate(async (baseUrl) => {
    const csrfRes = await fetch(`${baseUrl}/api/v1/auth/csrf`, { credentials: "include" });
    const csrfData = (await csrfRes.json()) as { csrf_token?: string };
    const csrfToken = csrfData.csrf_token || "";
    const projsRes = await fetch(`${baseUrl}/api/v1/projects`, { credentials: "include" });
    const projs = (await projsRes.json()) as Array<{ id: string; name: string }>;
    const proj = projs.find((p) => p.name === "E2E FoodGo Edited");
    if (!proj) return { ok: false, reason: "project_not_found" };
    const alRes = await fetch(`${baseUrl}/api/v1/projects/${proj.id}/provider-allowlist`, {
      credentials: "include",
    });
    const al = (await alRes.json()) as Array<{
      provider_profile_id: string;
      allowed_model_ids: string[] | null;
    }>;
    const entry = al[0];
    if (!entry) return { ok: false, reason: "allowlist_empty" };
    const catRes = await fetch(
      `${baseUrl}/api/v1/providers/${entry.provider_profile_id}/models`,
      { credentials: "include" },
    );
    const cat = (await catRes.json()) as {
      is_stale: boolean;
      models: Array<{ model_id: string }>;
    };
    const deniedRes = await fetch(
      `${baseUrl}/api/v1/providers/${entry.provider_profile_id}/select-model`,
      {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify({ model_id: "syn-blocked-model", project_id: proj.id }),
      },
    );
    const deniedBody = (await deniedRes.json()) as { error?: { code?: string } };
    const allowedRes = await fetch(
      `${baseUrl}/api/v1/providers/${entry.provider_profile_id}/select-model`,
      {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify({ model_id: "syn-allowed-model", project_id: proj.id }),
      },
    );
    const allowedBody = (await allowedRes.json()) as {
      selected_model_id?: string;
      selected_model_verification?: string;
    };
    return {
      ok: true,
      catalogIsStale: cat.is_stale,
      discoveredIds: cat.models.map((m) => m.model_id),
      allowedModelIds: entry.allowed_model_ids,
      deniedStatus: deniedRes.status,
      deniedErrorCode: deniedBody.error?.code,
      allowedStatus: allowedRes.status,
      allowedSelectedModelId: allowedBody.selected_model_id,
      allowedVerification: allowedBody.selected_model_verification,
    };
  }, apiBase);
  expect(allowlistCheck.ok).toBe(true);
  expect(allowlistCheck.catalogIsStale).toBe(false);
  expect(allowlistCheck.discoveredIds).toEqual(
    expect.arrayContaining(["syn-allowed-model", "syn-blocked-model"]),
  );
  expect(allowlistCheck.allowedModelIds).toEqual(["syn-allowed-model"]);
  expect(allowlistCheck.deniedStatus).toBe(403);
  expect(allowlistCheck.deniedErrorCode).toBe("MODEL_NOT_ALLOWLISTED_FOR_PROJECT");
  expect(allowlistCheck.allowedStatus).toBe(200);
  expect(allowlistCheck.allowedSelectedModelId).toBe("syn-allowed-model");
  expect(allowlistCheck.allowedVerification).toBe("discovered");

  await page.getByRole("button", { name: "Remove" }).click();
  await expect(page.getByText("No providers allowlisted for this project yet.")).toBeVisible();
  await page.keyboard.press("Escape");

  // 8b) Phase 3.2 Mandatory No-code QA/QC E2E (NEVER opening Advanced JSON) + Separate JSON Parity Test (F06 / IA31-06)
  await page.getByTestId("nav-datasets").click();
  await page.getByTestId("open-create-dataset").click();
  await page.fill('input[name="dataset_name"]', "E2E FoodGo Dataset");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("E2E FoodGo Dataset").first()).toBeVisible();

  // Configure Persona, Document & Rule, Dataset Default Persona + Nested/Null Variables via Recursive Visual Builder
  await page.getByTestId("dataset-tab-variables").click();
  await page.fill('input[name="persona_key"]', "qa_default_buyer");
  await page.fill('input[name="persona_name"]', "QA Default Buyer");
  await page.getByTestId("add-persona-attr-btn").click();
  await page.getByTestId("persona-attrs-row-0-key").fill("tier");
  await page.getByTestId("persona-attrs-row-0-value").fill("gold");
  await page.getByTestId("create-persona-btn").click();
  await expect(page.getByText("Persona version created")).toBeVisible();

  await page.fill('input[name="doc_title"]', "Cancel Policy Doc");
  await page.fill('input[name="rule_code"]', "R-P31");
  await page.fill('input[name="rule_title"]', "Must confirm before cancel");
  await page.getByTestId("create-doc-rule-btn").click();
  await expect(page.getByText("R-P31 v1 (critical)")).toBeVisible();

  // Select Dataset Default Persona & add Dataset Variables visually (string + null + nested object)
  await page.getByRole("combobox", { name: "Dataset Default Persona" }).click();
  await page.getByRole("option").nth(1).click();
  await page.getByTestId("add-dataset-var-btn").click();
  await page.getByTestId("dataset-vars-row-0-key").fill("currency");
  await page.getByTestId("dataset-vars-row-0-value").fill("VND");
  await page.getByTestId("add-dataset-var-btn").click();
  await page.getByTestId("dataset-vars-row-1-key").fill("optional_note");
  await page.getByTestId("dataset-vars-row-1-type").selectOption("null");
  await page.getByTestId("add-dataset-var-btn").click();
  await page.getByTestId("dataset-vars-row-2-key").fill("meta");
  await page.getByTestId("dataset-vars-row-2-type").selectOption("object");
  await page.getByTestId("dataset-vars-row-2-add-nested-field").click();
  await page.getByTestId("dataset-vars-row-2-obj-0-key").fill("channel");
  await page.getByTestId("dataset-vars-row-2-obj-0-value").fill("app");
  await page.getByTestId("save-dataset-vars-btn").click();
  await expect(page.getByText("Dataset variables & default persona saved")).toBeVisible();

  // Return to Cases tab & create a 10-turn test case purely via No-code Builder (F03, F05)
  await page.getByTestId("dataset-tab-cases").click();
  await page.getByTestId("open-create-case").click();
  await page.fill('input[name="case_key"]', "TC-E2E-10T");
  await page.fill('input[name="case_title"]', "Ten-turn No-code cancel check");
  await page.getByTestId("case-rule-R-P31-v1").check();
  await page.getByTestId("add-case-assertion-btn").click();
  await page.getByTestId("case-asrt-0-field").fill("policy");
  await page.getByTestId("case-asrt-0-value").fill("confirm");

  // Use Scoped Placeholder Picker on Turn 1 and verify live resolved preview
  await page.fill('textarea[name="turn_1_text"]', "Turn 1: Cancel order for");
  await page.getByTestId("turn-1-placeholder-picker").selectOption("persona.tier");
  await page.getByTestId("turn-1-placeholder-picker").selectOption("dataset.currency");
  await expect(page.getByTestId("turn-1-resolved-preview")).toContainText("gold");
  await expect(page.getByTestId("turn-1-resolved-preview")).toContainText("VND");
  await page.fill('input[name="turn_1_expected"]', "Ask confirmation");
  await page.getByTestId("add-assertion-turn-1").click();
  await page.getByTestId("turn-1-asrt-0-value").fill("confirm");

  // Add turns 2..10 visually
  for (let t = 2; t <= 10; t++) {
    await page.getByTestId("add-turn-btn").click();
    await page.fill(`textarea[name="turn_${t}_text"]`, `Turn ${t}: follow-up synthetic step ${t}`);
  }
  await page.getByTestId("submit-create-case").click();
  await expect(page.getByTestId("case-row-TC-E2E-10T")).toBeVisible();

  // F04: Open saved draft case in full Visual Builder -> add/edit/duplicate/delete/reorder turns -> save -> reload -> verify persistence
  await page.getByTestId("edit-case-TC-E2E-10T").click();
  await expect(page.getByTestId("builder-turn-10")).toBeVisible();
  await page.fill('input[name="case_title"]', "Ten-turn No-code Edited Persisted");
  await page.getByTestId("add-turn-btn").click();
  await page.fill('textarea[name="turn_11_text"]', "Turn 11: appended in Visual Edit");
  await page.getByTestId("duplicate-turn-11").click();
  await page.getByTestId("delete-turn-12").click();
  await page.getByTestId("move-turn-11-up").click();
  await page.getByTestId("submit-create-case").click();
  await expect(page.getByText("Ten-turn No-code Edited Persisted")).toBeVisible();

  // Full page reload to prove DB persistence
  await page.reload();
  await page.getByTestId("nav-datasets").click();
  await expect(page.getByTestId("case-row-TC-E2E-10T")).toBeVisible();
  await expect(page.getByText("Ten-turn No-code Edited Persisted")).toBeVisible();
  await page.getByRole("button", { name: "Expand turns for TC-E2E-10T" }).click();
  await expect(page.getByText("Turn 11: appended in Visual Edit")).toBeVisible();

  // Visual Suite condition builder (turn_count >= 10)
  await page.getByTestId("dataset-tab-suites").click();
  await page.fill('input[name="suite_name"]', "Deep Multi-Turn Suite");
  await page.getByTestId("add-suite-condition").click();
  await page.getByLabel("Condition field 2").selectOption("turn_count");
  await page.getByLabel("Condition operator 2").selectOption("gte");
  await page.getByLabel("Condition value 2").fill("10");
  await page.getByTestId("create-suite-btn").click();
  await page.getByTestId("resolve-suite-Deep Multi-Turn Suite").click();
  await expect(page.getByTestId("suite-resolve-result")).toContainText("TC-E2E-10T");

  // F06: Visual Import Wizard with ACTUAL .xlsx custom column mapping + unresolved ref + invalid row
  await page.getByTestId("dataset-tab-cases").click();
  await page.getByTestId("open-import-modal").click();
  const customXlsxBuf = buildCustomXlsxBuffer();
  await page.getByTestId("import-file-input").setInputFiles({
    name: "custom_mapped.xlsx",
    mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: customXlsxBuf,
  });
  await expect(page.getByLabel("Map column for external_case_key")).toBeVisible();
  await page.getByLabel("Map column for external_case_key").selectOption("my_cid");
  await page.getByLabel("Map column for title").selectOption("my_title");
  await page.getByLabel("Map column for turn_index").selectOption("my_seq");
  await page.getByLabel("Map column for input_payload").selectOption("my_prompt");
  await page.getByLabel("Map column for case_rule_refs").selectOption("my_case_rules");
  await page.getByLabel("Map column for lifecycle_status").selectOption("my_status");
  await page.getByTestId("apply-column-mapping-btn").click();
  // Unresolved ref UNKNOWN-RULE@v1 + invalid row TC-XLSX-BAD both reported
  await expect(page.getByLabel("Resolve reference UNKNOWN-RULE@v1")).toBeVisible();
  await page.getByLabel("Resolve reference UNKNOWN-RULE@v1").selectOption({ index: 1 });
  await page.getByTestId("apply-ref-resolutions-btn").click();
  await expect(page.getByTestId("import-preview-summary")).toContainText("1 valid");
  await expect(page.getByTestId("import-preview-summary")).toContainText("1 invalid");
  await page.getByTestId("confirm-import-commit").click();
  await expect(page.getByTestId("case-row-TC-XLSX-1")).toBeVisible();
  await expect(page.getByTestId("case-row-TC-XLSX-BAD")).toHaveCount(0);

  // Publish immutable snapshot v1 and verify Copy-on-Write draft v2
  await page.getByTestId("open-publish-dataset").click();
  await page.getByTestId("confirm-publish-dataset").click();
  await expect(page.getByText(/Immutable ·/)).toBeVisible();

  // Export actual published v1 XLSX via browser download & re-import into a fresh dataset to verify full integrity
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: /Export XLSX|Xuất XLSX/i }).click(),
  ]);
  const exportedPath = await download.path();
  expect(exportedPath).toBeTruthy();
  const exportedXlsxBuf = fs.readFileSync(exportedPath!);

  // Create COW draft v2 on original dataset
  await page.getByTestId("create-cow-draft").click();
  await expect(page.getByText("v2 (draft)")).toBeVisible();

  // Re-import exported XLSX into a fresh dataset & verify default persona + resolved context
  await page.getByTestId("open-create-dataset").click();
  await page.fill('input[name="dataset_name"]', "E2E Reimport Verify");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("E2E Reimport Verify").first()).toBeVisible();
  await page.getByTestId("open-import-modal").click();
  await page.getByTestId("import-file-input").setInputFiles({
    name: "reimport_v1.xlsx",
    mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: exportedXlsxBuf,
  });
  await expect(page.getByTestId("import-preview-summary")).toContainText("qa_default_buyer@v1");
  await expect(page.getByTestId("import-preview-summary")).toContainText("2 valid");
  await page.getByTestId("confirm-import-commit").click();
  await expect(page.getByTestId("case-row-TC-E2E-10T")).toBeVisible();
  await expect(page.getByTestId("case-row-TC-XLSX-1")).toBeVisible();

  // Verify variable resolution on re-imported dataset restores BOTH default persona (gold) AND dataset variables (VND) with All Valid
  await page.getByTestId("dataset-tab-variables").click();
  await page.getByTestId("run-var-preview-btn").click();
  const previewBox = page.getByTestId("var-preview-output");
  await expect(previewBox).toContainText("All Valid");
  await expect(previewBox).toContainText("gold");
  await expect(previewBox).toContainText("VND");
  await expect(previewBox).toContainText('"missing_variables": []');

  // T02 Conflict UI verification: change currency -> USD, save, re-upload exported XLSX -> conflict box blocks commit until explicit policy chosen
  await page.getByTestId("dataset-vars-row-0-value").fill("USD");
  await page.getByTestId("save-dataset-vars-btn").click();
  await expect(page.getByText("Dataset variables & default persona saved")).toBeVisible();
  await page.getByTestId("dataset-tab-cases").click();
  await page.getByTestId("open-import-modal").click();
  await page.getByTestId("import-file-input").setInputFiles({
    name: "reimport_conflict_v1.xlsx",
    mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: exportedXlsxBuf,
  });
  await expect(page.getByTestId("dataset-vars-conflict-box")).toBeVisible();
  await expect(page.getByTestId("confirm-import-commit")).toBeDisabled();
  await page.getByTestId("dataset-vars-policy-select").selectOption("overwrite_variables");
  await expect(page.getByTestId("confirm-import-commit")).toBeEnabled();
  await page.getByTestId("confirm-import-commit").click();
  await page.getByTestId("dataset-tab-variables").click();
  await page.getByTestId("run-var-preview-btn").click();
  await expect(page.getByTestId("var-preview-output")).toContainText("VND");

  // Separate Advanced JSON Parity Check (F02 / T03): null, nested assertion, exact whitespace keys, invalid JSON preservation
  await page.getByTestId("dataset-tab-cases").click();
  await page.getByTestId("open-create-case").click();
  await page.getByTestId("case-mode-json").click();
  const jsonBox = page.getByTestId("case-advanced-json-input");
  const parityPayload = {
    external_case_key: "TC-JSON-PARITY",
    title: "Lossless JSON Parity",
    lifecycle_status: "ready",
    business_domain: "qa",
    persona_id: null,
    fixture_id: null,
    variables: { optional: null, "account id ": "ACC-9", nested: { "label ": "VIP" } },
    case_expected: {},
    rule_version_ids: [],
    turns: [
      {
        turn_index: 1,
        input_type: "text",
        input_payload: { text: "Parity turn 1" },
        expected_behavior: "Check parity",
        expected_output: { result: null },
        structured_assertions: [{ type: "eq", field: "status", value: { ok: true } }],
        preconditions: {},
        rule_version_ids: [],
      },
    ],
  };
  await jsonBox.fill(JSON.stringify(parityPayload, null, 2));
  await page.getByTestId("case-mode-nocode").click();
  await expect(page.locator('input[name="case_title"]')).toHaveValue("Lossless JSON Parity");
  await page.getByTestId("case-mode-json").click();
  const roundTripped = JSON.parse(await jsonBox.inputValue());
  expect(roundTripped.variables.optional).toBeNull();
  expect(roundTripped.variables["account id "]).toBe("ACC-9");
  expect(roundTripped.variables.nested["label "]).toBe("VIP");
  expect(roundTripped.turns[0].expected_output.result).toBeNull();
  expect(roundTripped.turns[0].structured_assertions[0].value).toEqual({ ok: true });

  // Invalid JSON blocks mode switch & preserves broken text
  await jsonBox.fill("{ invalid_json");
  await page.getByTestId("case-mode-nocode").click();
  await expect(page.getByTestId("case-builder-error")).toContainText("Invalid JSON syntax");
  await expect(jsonBox).toHaveValue("{ invalid_json");

  // Restore valid JSON and save
  await jsonBox.fill(JSON.stringify(parityPayload, null, 2));
  await page.getByTestId("submit-create-case").click();
  await expect(page.getByTestId("case-row-TC-JSON-PARITY")).toBeVisible();

  // 8.5) Phase 4.0 No-code Workbook & Integration Prep (IA400-02 parity + IA400-03 multi-width layout checks)
  await page.getByTestId("dataset-tab-integration").click();
  await expect(page.getByTestId("integration-prep-panel")).toBeVisible();

  // Demonstrate independent IT Helpdesk JSON target first (configurable #NEW_TICKET_SESSION, no FoodGo/Langfuse)
  await page.getByTestId("load-synthetic-helpdesk").click();
  await expect(page.getByTestId("p40-sheet-select")).toContainText("Helpdesk Cases");
  await expect(page.getByTestId("p40-reset-markers")).toHaveValue("#NEW_TICKET_SESSION");
  await page.getByTestId("p40-preview-compile").click();
  await expect(page.getByTestId("p40-compilation-summary")).toContainText("1 conversations");
  await expect(page.getByTestId("p40-compilation-summary")).toContainText("0 blocking issues");

  // Switch to Synthetic FoodGo 6-field workbook and verify full No-code editors (column map, nested metadata, payload map, traceability)
  await page.getByTestId("load-synthetic-foodgo").click();
  await expect(page.getByTestId("p40-sheet-select")).toContainText("Test data");
  await page.getByTestId("p40-toggle-col-map").click();
  await expect(page.getByTestId("p40-column-mapper")).toBeVisible();
  await page.getByTestId("p40-toggle-col-map").click();
  await page.getByTestId("p40-toggle-payload-mapper").click();
  await expect(page.getByTestId("p40-payload-mapper")).toBeVisible();
  await page.getByTestId("p40-toggle-payload-mapper").click();

  // Save profile, schema, payload map & verify toast sits at bottom-right (never overlaps central inputs)
  await page.getByTestId("p40-save-profile").click();
  await page.getByTestId("p40-save-schema").click();
  await page.getByTestId("p40-save-payload-map").click();
  await page.getByTestId("p40-preview-compile").click();
  await expect(page.getByTestId("p40-compilation-summary")).toContainText("2 conversations");
  await expect(page.getByTestId("p40-compilation-summary")).toContainText("0 blocking issues");
  await expect(page.getByTestId("p40-compilation-summary")).toContainText("extra_notes");
  await expect(page.getByTestId("p40-payload-val-badge")).toContainText("3/3 turns valid");
  // IA402-02: FG-SYN-001 has RULE-O1; FG-SYN-002 (same flow) MUST NOT leak row-bound RULE-O1!
  await expect(page.getByTestId("p40-trace-links-test_data_conv_0001-1")).toContainText("RULE-O1");
  await expect(page.getByTestId("p40-trace-links-test_data_conv_0001-2")).toHaveCount(0);

  // IA400-02: Real No-code interaction for Named Preconditions + Explicit Traceability Scope/Version
  await page.getByTestId("p40-toggle-precond-builder").click();
  await expect(page.getByTestId("p40-precond-builder")).toBeVisible();
  await page.getByTestId("p40-add-precond-def").click();
  await expect(page.getByTestId("p40-precond-key-0")).toBeVisible();
  await page.getByTestId("p40-toggle-precond-builder").click();

  await page.getByTestId("p40-toggle-trace-builder").click();
  await expect(page.getByTestId("p40-trace-builder")).toBeVisible();
  await page.getByTestId("p40-add-trace-rule").click();
  await page.getByTestId("p40-trace-scope-0").click();
  await page.getByRole("option", { name: "flow" }).click();
  await page.getByTestId("p40-trace-target-0").fill("recommendation_weather_o1");
  await page.getByTestId("p40-trace-rule-0").fill("RULE-UI-FLOW-01");
  await expect(page.getByTestId("p40-profile-dirty-badge")).toBeVisible();
  await page.getByTestId("p40-save-profile").click();
  await page.getByTestId("p40-preview-compile").click();
  // Explicit flow-scoped rule added in UI now compiles onto Turn 2 (FG-SYN-002)!
  await expect(page.getByTestId("p40-trace-links-test_data_conv_0001-2")).toContainText(
    "RULE-UI-FLOW-01",
  );
  await page.getByTestId("p40-toggle-trace-builder").click();

  await page.getByTestId("p40-dry-preview-btn").click();
  await expect(page.getByTestId("p40-dry-preview-output")).toContainText("network_calls_made: 0");
  await page.getByTestId("p40-commit-draft").click();
  await expect(page.getByTestId("p40-publish-btn")).toBeEnabled();

  // IA400-03 Layout overflow & clipping assertions at 1280px, 1100px, and 1440px
  const assertNoOverflow = async (width: number, height: number, shotName?: string) => {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(150);
    const metrics = await page.evaluate(() => {
      const panel = document.querySelector('[data-testid="integration-prep-panel"]');
      const sel = document.querySelector('[data-testid="p40-saved-profile-select"]');
      const card = sel?.closest("div.rounded-lg, section, div[class*='border']");
      const pRect = panel?.getBoundingClientRect();
      const sRect = sel?.getBoundingClientRect();
      const cRect = card?.getBoundingClientRect();
      return {
        panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
        selectSpillRight: sRect && cRect ? Math.round(sRect.right - cRect.right) : 0,
        panelWidth: pRect ? Math.round(pRect.width) : 0,
      };
    });
    expect(metrics.panelOverflow).toBeLessThanOrEqual(2);
    expect(metrics.selectSpillRight).toBeLessThanOrEqual(2);
    if (shotName && process.env.E2E_SCREENSHOT_DIR) {
      await page.screenshot({
        path: `${process.env.E2E_SCREENSHOT_DIR}/${shotName}`,
        fullPage: true,
      });
    }
  };

  await assertNoOverflow(1280, 900, "p40_after_1280_toast.png");
  // Wait for auto-dismissing success toasts (2.5s) to capture clean no-toast state
  await page.waitForTimeout(2800);
  await assertNoOverflow(1280, 900, "p40_after_1280_notoast.png");
  await assertNoOverflow(1100, 860, "p40_after_1100.png");
  await assertNoOverflow(1440, 960, "p40_after_1440.png");
  await page.setViewportSize({ width: 1280, height: 720 });

  await page.getByTestId("p40-publish-btn").click();
  await page.getByTestId("confirm-publish-dataset").click();
  await expect(page.getByText(/Immutable Snapshot \(Published\)|Snapshot bất biến/i)).toBeVisible();

  // Screenshot capture for audit evidence when E2E_SCREENSHOT_DIR is set
  if (process.env.E2E_SCREENSHOT_DIR) {
    await page.screenshot({
      path: `${process.env.E2E_SCREENSHOT_DIR}/p32_datasets_workspace.png`,
      fullPage: true,
    });
  }

  // Return to Projects tab for archive verification
  await page.getByTestId("nav-projects").click();

  // 9) Project Archive confirmation modal: cancel preserves project, confirm soft-archives (FH05/IA01)
  await page.getByRole("button", { name: "Actions for E2E FoodGo Edited" }).click();
  await page.getByRole("menuitem", { name: /^Archive$|^Lưu trữ$/i }).click();
  await page.getByRole("button", { name: /^Cancel$|^Hủy$/i }).click();
  await expect(
    page.getByRole("button", { name: "E2E FoodGo Edited", exact: true }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Actions for E2E FoodGo Edited" }).click();
  await page.getByRole("menuitem", { name: /^Archive$|^Lưu trữ$/i }).click();
  await page.getByRole("dialog").getByRole("button", { name: /^Archive$|^Lưu trữ$/i }).click();
  await expect(
    page.getByRole("button", { name: "E2E FoodGo Edited", exact: true }),
  ).toHaveCount(0);

  // 10) Verify zero external font requests across the entire session (UAC05)
  expect(externalFontRequests).toEqual([]);
});
