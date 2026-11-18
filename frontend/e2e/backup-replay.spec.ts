import { expect, test } from "@playwright/test";

// Upgrade 1 backup demo: play a committed recording with the backend stopped.
test("plays a demo recording in the browser with no backend", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("conn-status")).not.toHaveText(/LIVE/);

  const load = page.getByTestId("load-recording");
  await expect(load.locator("option[value='local:demo_dark_glider_conflict']")).toHaveCount(1);
  await load.selectOption("local:demo_dark_glider_conflict");

  await expect(page.getByTestId("replay-badge")).toContainText("REPLAY");
  await expect(page.getByTestId("replay-badge")).toContainText("OFFLINE FILE");
  await expect(page.getByTestId("replay-pos")).toContainText("1/60");
  await expect(page.getByTestId("sim-badge")).toContainText("SIMULATED DATA");

  // Alert ticks drawn on the scrubber.
  expect(await page.getByTestId("tick-warning").count()).toBeGreaterThan(0);

  // Arrow keys step one scan.
  await page.locator("body").click({ position: { x: 5, y: 300 } });
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("replay-pos")).toContainText("2/60");

  // Play at 8x and see the position advance.
  await page.getByRole("combobox", { name: "Replay speed" }).selectOption("8");
  await page.getByTestId("replay-play").click();
  await expect
    .poll(async () => Number((await page.getByTestId("replay-pos").textContent())?.split("/")[0]), { timeout: 10_000 })
    .toBeGreaterThan(6);

  // The radar canvas is drawing (not blank) and tracks are listed.
  const lit = await page.getByTestId("radar-canvas").evaluate((c: HTMLCanvasElement) => {
    const d = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] > 150) n++;
    return n;
  });
  expect(lit).toBeGreaterThan(500);
  await expect(page.getByTestId("track-table").locator("tbody tr")).not.toHaveCount(0);
  await page.screenshot({ path: "../docs/screenshots/backup-replay.png" });
});
