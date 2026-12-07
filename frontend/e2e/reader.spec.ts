import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
// Fixture credentials stay in scratch; traces and video are disabled.
const credentials = JSON.parse(
  fs.readFileSync(
    process.env.LANTERN_E2E_CREDENTIALS_FILE ||
      path.resolve("../../../work/e2e-config.json"),
    "utf8",
  ),
) as { username: string; password: string };
fs.mkdirSync("test-results/evidence", { recursive: true });
test("authenticated reader, persistence, sources and cited digest", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("heading", { name: "Today at a glance" }),
  ).toBeVisible();
  await expect(page.locator(".feed-card")).toHaveCount(3);
  await expect(page.locator(".feed-card-bottom small")).toHaveText([
    /^Published /,
    /^Published /,
    /^Published /,
  ]);
  await expect(page.getByText("Published today", { exact: true })).toBeVisible();
  const accessibility = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  fs.writeFileSync(
    "test-results/evidence/accessibility.json",
    JSON.stringify(accessibility, null, 2),
  );
  expect(accessibility.violations).toEqual([]);
  await page
    .locator(".feed-open")
    .filter({ hasText: "Identity infrastructure advisory" })
    .click();
  await expect(
    page.getByRole("complementary", { name: "Item reader" }),
  ).toContainText("Original sources");
  await expect(
    page.getByRole("button", { name: "Mark unread", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("complementary", { name: "Item reader" })
    .getByRole("button", { name: "Save item", exact: true })
    .click();
  await expect(
    page
      .getByRole("complementary", { name: "Item reader" })
      .getByRole("button", { name: "Unsave item", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Close reader" }).click();
  await page.getByRole("button", { name: "Saved items", exact: false }).click();
  await expect(page.locator(".feed-card")).toHaveCount(1);
  await page.reload();
  await expect(page.locator(".feed-card")).toHaveCount(1);
  await page.getByRole("button", { name: "Sources", exact: false }).click();
  const rss = page.locator('details[aria-label="RSS / Atom sources"]');
  await rss.locator(":scope > summary").click();
  await rss.getByRole("button", { name: "Pause", exact: true }).click();
  await expect(rss.locator(".health-badge")).toHaveText("Paused");
  await page.getByRole("button", { name: "Resume", exact: true }).click();
  await expect(rss.locator(".health-badge")).toHaveText("unverified");
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByRole("tab", { name: "Local AI", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Local models" }),
  ).toBeVisible();
  await page.getByLabel("Provider", { exact: true }).selectOption("unsloth");
  await page.route("**/api/v1/ai/models?provider=unsloth", (route) =>
    route.fulfill({
      json: {
        provider: "unsloth",
        status: "provider_key_required",
        models: [],
      },
    }),
  );
  await page.getByRole("button", { name: "Check local models" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "provider key required" }),
  ).toContainText("provider key required");
  await page.getByRole("button", { name: "Briefings", exact: false }).click();
  await page
    .getByRole("button", { name: "Create briefing", exact: true })
    .click();
  await page.getByLabel("Content", { exact: true }).selectOption("24h");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Create briefing", exact: true })
    .click();
  await page.locator(".briefing-card").first().click();
  await expect(page.locator(".briefing-item")).toHaveCount(3);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export Markdown" }).click();
  const file = await (await download).path();
  expect(fs.readFileSync(file!, "utf8")).toContain(
    "https://example.org/reports/",
  );
  await page.getByRole("button", { name: "Overview", exact: false }).click();
  await expect(page.locator(".feed-card")).toHaveCount(3);
  await page.screenshot({
    path: "test-results/evidence/desktop.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  await page.locator(".feed-open").first().click();
  await expect(page.getByRole("dialog", { name: "Item reader" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Close Item reader" }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/evidence/mobile-reader.png",
    fullPage: false,
  });
  const mobileA11y = await new AxeBuilder({ page })
    .include(".reader-mobile")
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  fs.writeFileSync(
    "test-results/evidence/accessibility-mobile.json",
    JSON.stringify(mobileA11y, null, 2),
  );
  expect(mobileA11y.violations).toEqual([]);
  expect(errors).toEqual([]);
});
