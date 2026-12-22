import { expect, test } from "@playwright/test";

const isProdPreview = process.env.E2E_PROD_PREVIEW === "1";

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

    const themeSelect = page.getByLabel("Giao diện");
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
  }

  expect(externalRequests).toEqual([]);
});

test("Phase 2 E2E: Light/System rendered styles, DR-05 Login & App Shell, Sidebar/Tabs, Project, Target, DeepSeek Provider & Smoke Job", async ({
  page,
}) => {
  test.skip(isProdPreview, "Full stack auth E2E runs against live dev+API stack");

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

  const themeSelect = page.getByLabel("Giao diện");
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

  // 5) Open Projects IDE Tab & create project with FoodGo Langflow template
  await page.getByTestId("nav-projects").click();
  await page.getByTestId("open-create-project").click();
  const uniqueSlug = `e2e-foodgo-${Date.now()}`;
  await page.fill('input[name="project_name"]', "E2E FoodGo Project");
  await page.fill('input[name="project_slug"]', uniqueSlug);
  await page.locator('button[type="submit"]').click();
  await expect(
    page.getByRole("button", { name: "E2E FoodGo Project", exact: true }),
  ).toBeVisible();

  // 6) Open Targets IDE Tab & create synthetic REST target
  await page.getByTestId("nav-targets").click();
  await page.getByTestId("open-create-target").click();
  await page.fill('input[name="target_name"]', "E2E Synthetic REST");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("E2E Synthetic REST")).toBeVisible();

  // 7) Open Shared Providers IDE Tab & create DeepSeek provider profile (no live cloud calls)
  await page.getByTestId("nav-providers").click();
  await page.getByTestId("open-create-provider").click();
  await page.fill('input[name="provider_name"]', "E2E DeepSeek Local");
  await page.selectOption('select[name="provider_type"]', "deepseek");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("E2E DeepSeek Local").first()).toBeVisible();

  // 8) Verify zero external font requests across the entire session (UAC05)
  expect(externalFontRequests).toEqual([]);
});
