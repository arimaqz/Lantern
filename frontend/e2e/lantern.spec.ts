import { test, expect } from "@playwright/test";
import fs from "node:fs";
import AxeBuilder from "@axe-core/playwright";
const credentials = JSON.parse(
  fs.readFileSync(process.env.LANTERN_E2E_CREDENTIALS_FILE!, "utf8"),
);
fs.mkdirSync("test-results/evidence", { recursive: true });
test("Lantern themes, Persian content, today filters, private boundary and mobile reader focus", async ({
  page,
}) => {
  page.setDefaultTimeout(8000);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.locator(".brand")).toHaveText("Lantern");
  await page
    .getByRole("button", { name: "Published today", exact: false })
    .click();
  await expect(page.getByLabel("Publication period")).toHaveValue("today");
  await page.getByLabel("Publication period").selectOption("7d");
  await expect(page).toHaveURL(/period=7d/);
  await page.getByText("View options", { exact: true }).click();
  await page.getByLabel("Reading density").selectOption("compact");
  await expect(page.locator(".feed-list")).toHaveClass(/density-compact/);
  await page
    .locator(".feed-open")
    .filter({ hasText: "گزارش آزمایشی امنیت امروز" })
    .click();
  const reader = page.getByRole("complementary", { name: "Item reader" });
  await expect(reader.locator("h2 .bidi")).toHaveAttribute("dir", "rtl");
  await expect(reader.locator(".source-text")).toHaveAttribute("dir", "rtl");
  await expect(reader.locator(".source-text bdi").first()).toHaveText(
    "CVE-2026-12345",
  );
  await expect(reader.locator(".source-text")).toContainText("\n\n");
  await expect(
    reader.getByRole("link", { name: "Open original", exact: true }),
  ).toHaveAttribute("href", /example.org\/reports/);
  for (const theme of ["light", "dark"]) {
    if (theme === "light")
      await page.getByRole("button", { name: "Use Glacier Light" }).click();
    else
      await page
        .getByRole("button", { name: "Use Graphite & Cobalt", exact: true })
        .click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const a11y = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    fs.writeFileSync(
      "test-results/evidence/tailwind-reader-" + theme + ".json",
      JSON.stringify(a11y, null, 2),
    );
    await page.screenshot({
      path: "test-results/evidence/tailwind-reader-" + theme + ".png",
      fullPage: true,
    });
    expect(
      a11y.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
    ).toEqual([]);
    await page.screenshot({
      path: "test-results/evidence/lantern-persian-" + theme + ".png",
      fullPage: true,
    });
  }
  await reader
    .getByRole("button", { name: "Close reader", exact: true })
    .click();
  await page.setViewportSize({ width: 390, height: 844 });
  const report = page
    .locator(".feed-open")
    .filter({ hasText: "گزارش آزمایشی امنیت امروز" });
  await report.click();
  const dialog = page.getByRole("dialog", { name: "Item reader", exact: true });
  await expect(dialog).toBeVisible();
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(report).toBeFocused();
  const mobileNav = page.getByRole("navigation", { name: "Main navigation" });
  await mobileNav.locator("details summary").filter({ hasText: "More" }).click();
  await mobileNav.getByRole("button", { name: "Sources", exact: true }).click();
  const telegram = page.locator('details[aria-label="Telegram sources"]');
  await telegram.locator("summary").click();
  await telegram.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Private channel connection" }),
  ).toBeVisible();
  await expect(
    page
      .locator("section")
      .filter({ has: page.getByRole("heading", { name: "Private channel connection" }) })
      .locator(".tag")
      .filter({ hasText: "setup required" }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("navigation", { name: "Main navigation" })
      .getByRole("button", { name: "Private Telegram", exact: true }),
  ).toHaveCount(0);
  // Account click expands a menu; it does not log out.
  await page.locator(".account-menu summary").click();
  await expect(
    page.getByRole("button", { name: "Sign out", exact: true }),
  ).toBeVisible();
});
