import { test, expect } from "@playwright/test";
import fs from "node:fs";
import { execFileSync } from "node:child_process";
import AxeBuilder from "@axe-core/playwright";
const credentials = JSON.parse(
  fs.readFileSync(process.env.LANTERN_E2E_CREDENTIALS_FILE!, "utf8"),
);
test.beforeAll(() => {
  execFileSync(
    process.env.LANTERN_TEST_PYTHON!,
    ["../scripts/private_browser_fixture.py"],
    { env: process.env, stdio: "pipe" },
  );
});
fs.mkdirSync("test-results/evidence", { recursive: true });
test("owner reads private Telegram in the normal stream; other accounts cannot see it", async ({
  page,
  browser,
}) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto("/?view=feed");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page
    .getByRole("group", { name: "Platform filters" })
    .getByRole("button", { name: "Telegram", exact: true })
    .click();
  const card = page
    .locator(".feed-card")
    .filter({ hasText: "گزارش خصوصی ساختگی" });
  await expect(card).toBeVisible();
  await expect(card.locator(".platform-badge")).toHaveText("Telegram");
  await expect(card.locator(".private-badge")).toHaveText("Private · Only you");
  await expect(card.locator(".source-origins a")).toHaveAttribute(
    "href",
    "https://t.me/c/123/10",
  );
  await card.locator(".feed-open").click();
  const reader = page.getByRole("complementary", { name: "Item reader" });
  await expect(reader.locator(".source-text")).toContainText(
    "synthetic-private-news-fixture",
  );
  await expect(
    reader.getByRole("tab", { name: "AI summary", exact: true }),
  ).toHaveCount(0);
  await expect(
    reader.getByRole("tab", { name: "Coverage", exact: true }),
  ).toHaveCount(0);
  await reader.getByRole("button", { name: "Save item", exact: true }).click();
  await expect(
    reader.getByRole("button", { name: "Unsave item", exact: true }),
  ).toBeVisible();
  for (const theme of ["light", "dark"]) {
    await page
      .getByRole("button", {
        name: theme === "light" ? "Use Glacier Light" : "Use Graphite & Cobalt",
        exact: true,
      })
      .click();
    const a11y = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(
      a11y.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
    ).toEqual([]);
    await page.screenshot({
      path: "test-results/evidence/tailwind-private-" + theme + ".png",
      fullPage: true,
    });
  }
  await reader
    .getByRole("button", { name: "Close reader", exact: true })
    .click();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: /Saved items/ })
    .click();
  await expect(
    page.locator(".feed-card").filter({ hasText: "گزارش خصوصی ساختگی" }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.locator(".feed-card").filter({ hasText: "گزارش خصوصی ساختگی" }),
  ).toBeVisible();
  await page.setViewportSize({width:980,height:900});
  await page.locator('.feed-open').filter({hasText:'گزارش خصوصی ساختگی'}).click();
  await expect(page.getByRole('dialog',{name:'Item reader',exact:true})).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth',390);
  await page.getByRole('button',{name:'Back to stream',exact:true}).click();
  await page.setViewportSize({width:1600,height:1000});
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Sources", exact: true })
    .click();
  for (const platform of ["Telegram", "X", "RSS / Atom"])
    await expect(
      page.locator(`details[aria-label="${platform} sources"]`),
    ).toBeVisible();
  const telegram = page.locator('details[aria-label="Telegram sources"]');
  await telegram.locator("summary").click();
  await telegram.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Private channel connection" }),
  ).toBeVisible();
  await page.getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Sources", exact: true }).click();
  for(const [platform,kind] of [['Telegram','telegram'],['X','x'],['RSS / Atom','rss']]){
    const section = page.locator(`details[aria-label="${platform} sources"]`);
    await section.locator(":scope > summary").click();
    await section.getByRole('button',{name:'Add '+platform+' source',exact:true}).click();
    await expect(page.getByLabel('Source type',{exact:true})).toHaveValue(kind);
    await page.getByRole('button',{name:'Close Add source',exact:true}).click();
  }
  const sourcesA11y=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21aa','wcag22aa']).analyze();
  expect(sourcesA11y.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)}))).toEqual([]);
  await page.screenshot({
    path: "test-results/evidence/tailwind-sources.png",
    fullPage: true,
  });
  const other = await browser.newContext();
  const otherPage = await other.newPage();
  await otherPage.goto("/?view=feed&source_kind=telegram");
  await otherPage.getByLabel("Username", { exact: true }).fill("other-fixture");
  await otherPage
    .getByLabel("Password", { exact: true })
    .fill("synthetic-other-password");
  await otherPage.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    otherPage.getByRole("heading", {
      name: "No matching reports",
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    otherPage.getByText("Synthetic private channel", { exact: true }),
  ).toHaveCount(0);
  await other.close();
});
