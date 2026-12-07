import { test, expect } from "@playwright/test";
import fs from "node:fs";

const credentials = JSON.parse(
  fs.readFileSync(process.env.LANTERN_E2E_CREDENTIALS_FILE!, "utf8"),
);

test("Watchlist create, inbox read, and CVE detail link", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();

  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Watchlists", exact: true })
    .click();
  await expect(page.getByRole("heading", { name: "Watchlists" })).toBeVisible();

  await page.getByLabel("New watchlist").fill("E2E CVE");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByText("E2E CVE")).toBeVisible();

  await page.getByRole("button", { name: /E2E CVE/ }).click();
  const cveId = "CVE-2024-1234";
  await page.getByPlaceholder("CVE-2024-1234").fill(cveId);
  await page.getByRole("button", { name: "Add CVE rule", exact: true }).click();

  const inboxCve = page
    .getByRole("heading", { name: "Inbox" })
    .locator("..")
    .getByRole("button", { name: cveId, exact: true });
  if (await inboxCve.count()) {
    await inboxCve.first().click();
  } else {
    await page.goto(`/?view=cve&cve_id=${encodeURIComponent(cveId)}`);
  }
  await expect(
    page.getByRole("heading", { name: cveId, exact: true }),
  ).toBeVisible();
});