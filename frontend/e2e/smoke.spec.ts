import { expect, test } from "@playwright/test";

test("Phase 1 end-to-end smoke: Light/System rendered style, login, /me, mock job", async ({
  page,
}) => {
  const username = process.env.E2E_USERNAME || "phase1_smoke_admin";
  const password = process.env.E2E_PASSWORD || "Phase1SmokePass!99";

  // Start with OS light mode
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await expect(page.getByText("ViEvals — Khung Kỹ Thuật Phase 1")).toBeVisible();

  // F07 / FA06 Revised v2: ONLY system & light options (no manual dark)
  const themeSelect = page.getByLabel("Giao diện");
  const options = await themeSelect.locator("option").evaluateAll((els) =>
    els.map((el) => (el as HTMLOptionElement).value),
  );
  expect(options).toEqual(["system", "light"]);

  const mainEl = page.locator("main");
  const lightBg = await mainEl.evaluate((el) => getComputedStyle(el).backgroundColor);

  // Switch OS to dark while theme = system -> actual rendered background changes to dark
  await page.emulateMedia({ colorScheme: "dark" });
  await expect
    .poll(() => mainEl.evaluate((el) => getComputedStyle(el).backgroundColor))
    .not.toBe(lightBg);
  const darkBg = await mainEl.evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(darkBg).not.toBe(lightBg);

  // Switch selector to Light while OS is still dark -> actual rendered background reverts to light
  await themeSelect.selectOption("light");
  await expect
    .poll(() => mainEl.evaluate((el) => getComputedStyle(el).backgroundColor))
    .toBe(lightBg);

  // Login, verify /me, enqueue mock job -> persisted completed result
  await page.fill('input[name="username"]', username);
  await page.fill('input[name="password"]', password);
  await page.click('button[type="submit"]');

  await expect(page.getByTestId("signed-in-user")).toContainText(username);

  await page.getByTestId("run-smoke-job").click();
  await expect(page.getByTestId("mock-job-status")).toContainText("completed", {
    timeout: 15_000,
  });
});
