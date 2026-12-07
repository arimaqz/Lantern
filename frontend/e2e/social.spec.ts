import { test, expect } from "@playwright/test";
import fs from "node:fs";
const credentials = JSON.parse(
  fs.readFileSync(process.env.LANTERN_E2E_CREDENTIALS_FILE!, "utf8"),
);
test("public Telegram and X source setup exposes typed profiles", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page
    .getByRole("button", { name: "Sources", exact: false })
    .first()
    .click();
  await page.getByRole("button", { name: "Add source", exact: true }).click();
  await page
    .getByLabel("Source type", { exact: true })
    .selectOption("telegram");
  await page
    .getByRole("textbox", { name: "Source name" })
    .fill("OnHex fixture");
  await page
    .getByRole("textbox", { name: "Public Telegram channel" })
    .fill("@onhex_ir");
  await page.getByRole("button", { name: "Test source", exact: true }).click();
  await page.getByRole("button", { name: "Cancel test", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Test cancelled");
  await page
    .getByRole("button", { name: "＋ Add source", exact: true })
    .last()
    .click();
  const channel = page
    .locator(".source-row")
    .filter({ hasText: "OnHex fixture" });
  await expect(channel).toContainText("Telegram");
  await expect(channel).toContainText("https://t.me/onhex_ir");
  await page.getByRole("button", { name: "Add source", exact: true }).click();
  await page.getByLabel("Source type", { exact: true }).selectOption("x");
  await page
    .getByRole("textbox", { name: "Source name" })
    .fill("BleepingComputer X fixture");
  await page
    .getByRole("textbox", { name: "X account" })
    .fill("@BleepinComputer");
  await page
    .getByRole("button", { name: "＋ Add source", exact: true })
    .last()
    .click();
  const account = page
    .locator(".source-row")
    .filter({ hasText: "BleepingComputer X fixture" });
  await expect(account).toContainText("https://x.com/bleepincomputer");
  await expect(account.locator(".tag")).toHaveText("X");
});
