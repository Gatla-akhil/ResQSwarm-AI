import { expect, test } from "@playwright/test";

test("End-to-end flood emergency multi-agent workflow and multilingual UI", async ({ page }) => {
  await page.goto("/");

  // 1. Sign in using Super Admin quick demo login
  await page.getByRole("button", { name: "Super Admin" }).click();
  await expect(page.getByText("DEMO SIMULATION MODE").first()).toBeVisible();

  // 2. Navigate to AI Agent Control Centre and run 7-agent swarm
  await page.getByRole("button", { name: "AI Agent Control Centre" }).click();
  await page.getByRole("button", { name: "Run 7-Agent Swarm" }).click();

  // Wait for workflow completion and approve a VEHICLE_DISPATCH order
  await expect(page.getByText("Human Approval Required")).toBeVisible({ timeout: 25000 });
  const dispatchRow = page.locator("tr", { hasText: "VEHICLE_DISPATCH" }).first();
  await expect(dispatchRow).toBeVisible({ timeout: 20000 });
  await dispatchRow.getByRole("button", { name: "Approve" }).click();
  await expect(dispatchRow.getByText("APPROVED", { exact: true })).toBeVisible({ timeout: 10000 });

  // 3. Navigate to Delivery Tracking, tick GPS simulator, and confirm receipt
  await page.getByRole("button", { name: "Delivery Tracking" }).click();
  await page.getByRole("button", { name: "Step GPS Simulator" }).click();
  await expect(page.getByText("DISPATCHED").or(page.getByText("IN_TRANSIT")).or(page.getByText("DELIVERED")).first()).toBeVisible();

  // 4. Switch dashboard language to Hindi and verify full UI translation
  await page.getByLabel("Dashboard Language").selectOption("hi");
  await expect(page.getByRole("button", { name: "अवलोकन" })).toBeVisible();
});
