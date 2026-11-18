import { expect, test } from "@playwright/test";

// Upgrade 3: open the Why? drawer on a track and check the gate ellipse is drawn (backend stopped, demo recording).
test("Why? drawer explains a track and the gate ellipse is drawn", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("load-recording").selectOption("local:demo_dark_glider_conflict");
  await expect(page.getByTestId("replay-pos")).toContainText("1/60");
  await page.getByTestId("scrubber").fill("20");
  await page.getByTestId("scrubber").dispatchEvent("mouseup");
  await expect(page.getByTestId("replay-pos")).toContainText("21/60");

  const why = page.locator("[data-testid^=why-track-]").first();
  await expect(why).toBeVisible();
  const id = (await why.getAttribute("data-testid"))!.replace("why-track-", "");
  await why.click();

  const drawer = page.getByTestId("explain-drawer");
  await expect(drawer).toBeVisible();
  await expect(drawer).toContainText(`Track T${id}`);
  await expect(page.getByTestId("explain-reasons").locator("li").first()).toBeVisible();
  await expect(page.getByTestId("quality-breakdown")).toContainText(/GOOD|FAIR|POOR/);
  await expect(page.getByTestId("radar-canvas")).toHaveAttribute("data-gate", id, { timeout: 5000 });

  // Alert explanation (close the track drawer first: it covers the alert list).
  await page.getByRole("button", { name: "Close explanation" }).click();
  await expect(drawer).toHaveCount(0);
  const whyAlert = page.locator("[data-testid^=why-alert-]").first();
  if (await whyAlert.count()) {
    await whyAlert.click();
    await expect(page.getByTestId("explain-alert-reason")).toContainText(/apart|restricted|ADS-B/);
  }
  await page.screenshot({ path: "../docs/screenshots/explain.png" });
});
