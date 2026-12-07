import { test, expect } from "@playwright/test";
import fs from "node:fs";

const credentials = JSON.parse(
  fs.readFileSync(process.env.LANTERN_E2E_CREDENTIALS_FILE!, "utf8"),
);
const channelId = "UC0123456789abcdefghijkl";
const channelUrl = `https://www.youtube.com/channel/${channelId}`;

test("YouTube source preview, filter, reader and mobile layout", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();

  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Sources", exact: true })
    .click();

  const youtubeSection = page.locator(
    'details.source-platform-section[aria-label="YouTube sources"]',
  );
  await youtubeSection.locator(":scope > summary").click();

  await page.getByRole("button", { name: "Add YouTube source", exact: true }).click();
  await page.getByLabel("Source type", { exact: true }).selectOption("youtube");
  await page.getByRole("textbox", { name: "Source name" }).fill("Fixture YouTube");
  await page.getByLabel("YouTube channel", { exact: true }).fill(channelUrl);
  await page.getByRole("button", { name: "Test source", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Fixture Security Channel", {
    timeout: 20000,
  });
  await page.getByRole("button", { name: "＋ Add source", exact: true }).last().click();
  const row = page.locator(".source-row").filter({ hasText: "Fixture YouTube" });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect.poll(async () => {
    const response = await page.request.get("/api/v1/items?source_kind=youtube");
    if (!response.ok()) return false;
    const { items } = await response.json();
    return items.some((item: { title: string }) => item.title === "Patch Tuesday overview");
  }, { timeout: 15000 }).toBe(true);

  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "All intelligence", exact: true })
    .click();
  await page.getByRole("group", { name: "Platform filters" }).getByRole("button", { name: "YouTube" }).click();
  await expect(page).toHaveURL(/source_kind=youtube/);
  await page
    .locator(".feed-open")
    .filter({ hasText: "Patch Tuesday overview" })
    .first()
    .click();

  const reader = page.getByRole("complementary", { name: "Item reader" });
  await expect(reader.getByRole("link", { name: "Watch on YouTube", exact: true })).toHaveAttribute(
    "href",
    "https://www.youtube.com/watch?v=abcd1234efg",
  );
  await expect(reader.locator(".source-text")).toContainText("CVE-2026-00001");
  await reader.getByRole("button", { name: "Save item", exact: true }).click();
  await reader.getByRole("button", { name: "Close reader", exact: true }).click();

  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await page
      .locator(".feed-open")
      .filter({ hasText: "Patch Tuesday overview" })
      .first()
      .click();
    const dialog = page.getByRole("dialog", { name: "Item reader", exact: true });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("link", { name: "Watch on YouTube" })).toBeVisible();
    await expect(page.locator("body")).toHaveJSProperty("scrollWidth", width);
    await page.keyboard.press("Escape");
  }
});
