import { test, expect } from "@playwright/test";
import fs from "node:fs";
import AxeBuilder from "@axe-core/playwright";
const CANCEL_RSS_URL = "https://example.org/cancel.xml";
const credentials = JSON.parse(
  fs.readFileSync(process.env.LANTERN_E2E_CREDENTIALS_FILE!, "utf8"),
);
fs.mkdirSync("test-results/evidence", { recursive: true });
test("Lantern, source types, columns, story corrections and source cancellation", async ({
  page,
}) => {
  test.setTimeout(60000);
  page.setDefaultTimeout(8000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("heading", { name: "Today at a glance" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Today's feed summary" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "All intelligence", exact: true })
    .click();
  await page.getByText("View options", { exact: true }).click();
  await page.getByLabel("Stream columns").selectOption("3");
  await expect(page.locator(".feed-list")).toHaveClass(/columns-3/);
  await expect(page.locator(".feed-meta .platform-badge")).toHaveText([
    "RSS / Atom",
    "RSS / Atom",
    "RSS / Atom",
  ]);
  await page
    .getByRole("group", { name: "Platform filters" })
    .getByRole("button", { name: "Telegram", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "No matching reports" }),
  ).toBeVisible();
  await expect(page).toHaveURL(/source_kind=telegram/);
  await page
    .getByRole("group", { name: "Platform filters" })
    .getByRole("button", { name: "RSS / Atom", exact: true })
    .click();
  await expect(page.locator(".feed-card")).toHaveCount(3);
  await page.reload();
  await expect(page.locator(".feed-list")).toHaveClass(/columns-3/);
  await page.locator(".feed-open").first().click();
  const movedTitle = await page.getByRole("complementary", { name: "Item reader" })
    .getByRole("heading", { level: 2 }).innerText();
  await page.getByRole("tab", { name: "Coverage", exact: true }).click();
  await page.getByLabel("Move into loaded report story").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Move this report into the selected story" }).click();
  await expect(page.locator(".coverage-report")).toHaveCount(2);
  await page.getByRole("button", { name: "Close reader" }).click();
  await expect(page.locator(".feed-card")).toHaveCount(2);
  await page.locator(".story-count").click();
  await page.getByRole("tab", { name: "Coverage", exact: true }).click();
  await expect(page.locator(".coverage-report")).toHaveCount(2);
  await page.locator(".coverage-report").filter({ hasText: movedTitle }).click();
  await expect(page.getByRole("complementary", { name: "Item reader" })
    .getByRole("heading", { level: 2 })).toHaveText(movedTitle);
  await page.getByRole("tab", { name: "Coverage", exact: true }).click();
  const correction = page.waitForResponse(r => r.url().endsWith("/story-corrections/solo"));
  await page
    .getByRole("button", { name: "Remove from this story", exact: true })
    .click();
  expect((await correction).status()).toBe(204);
  await expect(page.locator(".coverage-report")).toHaveCount(1);
  await expect(page.getByText("Removed from grouped story for you.")).toBeVisible();
  await expect.poll(async () => {
    const result = await page.request.get("/api/v1/items?grouped=true&source_kind=rss");
    return (await result.json()).items.map(((item: { title: string; story_size: number }) =>
      [item.title, item.story_size]));
  }).toHaveLength(3);
  await page.getByRole("button", { name: "Close reader" }).click();
  await expect(page.locator(".feed-card")).toHaveCount(3);
  await page
    .getByRole("button", { name: "Sources", exact: false })
    .first()
    .click();
  await page.getByRole("button", { name: "Add source", exact: true }).click();
  await page
    .getByRole("textbox", { name: "Source name" })
    .fill("Cancellation fixture");
  await page
    .getByRole("textbox", { name: "Feed URL" })
    .fill(CANCEL_RSS_URL);
  await page.getByRole("button", { name: "Test source", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Cancel test", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Cancel test", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Test cancelled");
  await expect(page.getByRole("textbox", { name: "Feed URL" })).toBeEnabled();
  const sourcesAfterPreview = await page.request.get("/api/v1/sources");
  expect(sourcesAfterPreview.ok()).toBe(true);
  expect(await sourcesAfterPreview.json()).not.toEqual(
    expect.arrayContaining([expect.objectContaining({ url: CANCEL_RSS_URL })]),
  );
  await page.getByRole("button", { name: "Close Add source" }).click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByRole("tab", { name: "Local AI", exact: true }).click();
  await page.getByLabel("Classification method").selectOption("decision");
  await expect(page.getByLabel("Decision model")).toHaveValue("multilingual");
  await page.getByRole("button", { name: "Save grouping settings" }).click();
  await expect(page.getByRole("status")).toContainText("Story settings saved");
  await page.getByLabel("Classification method").selectOption("llm");
  await page.getByRole("button", { name: "Save grouping settings" }).click();
  await page.getByRole("tab", { name: "Profile", exact: true }).click();
  await page.getByLabel("Appearance", { exact: true }).selectOption("light");
  await page.getByRole("button", { name: "Overview", exact: false }).click();
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 1600);
  const light = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    light.violations.map((v) => ({
      id: v.id,
      nodes: v.nodes.map((n) => n.target),
    })),
  ).toEqual([]);
  await page.screenshot({
    path: "test-results/evidence/glacier-light.png",
    fullPage: true,
  });
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByLabel("Appearance", { exact: true }).selectOption("dark");
  await page.getByRole("button", { name: "Overview", exact: false }).click();
  await page.screenshot({
    path: "test-results/evidence/polar-night.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  expect(errors).toEqual([]);
});
