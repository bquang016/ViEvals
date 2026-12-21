import { expect, test } from "@playwright/test";

test("Phase 1 end-to-end smoke: login, /me, enqueue mock job, persisted completed result", async ({
  page,
}) => {
  const username = process.env.E2E_USERNAME || "phase1_smoke_admin";
  const password = process.env.E2E_PASSWORD || "Phase1SmokePass!99";

  await page.goto("/");
  await expect(page.getByText("ViEvals — Khung Kỹ Thuật Phase 1")).toBeVisible();

  await page.fill('input[name="username"]', username);
  await page.fill('input[name="password"]', password);
  await page.click('button[type="submit"]');

  await expect(page.getByTestId("signed-in-user")).toContainText(username);

  await page.getByTestId("run-smoke-job").click();
  await expect(page.getByTestId("mock-job-status")).toContainText("completed", {
    timeout: 15_000,
  });
});
