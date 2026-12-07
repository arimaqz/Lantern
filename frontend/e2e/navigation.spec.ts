import { test, expect } from "@playwright/test";
import fs from "node:fs";

const credentials = JSON.parse(
  fs.readFileSync(process.env.LANTERN_E2E_CREDENTIALS_FILE!, "utf8"),
);

async function signIn(page: import("@playwright/test").Page) {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.locator(".brand")).toHaveText("Lantern");
}

async function openNav(
  page: import("@playwright/test").Page,
  label: string,
  mobile: boolean,
) {
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  if (mobile) {
    const menu = nav.locator("details");
    const summary = menu.locator("summary").filter({ hasText: "More" });
    const isOpen = await menu.evaluate(
      (el: HTMLDetailsElement) => el.open,
    );
    if (!isOpen) {
      await summary.click();
    }
    await menu.getByRole("button", { name: label, exact: true }).click();
  } else {
    await nav.getByRole("button", { name: label, exact: true }).click();
  }
}

test("main navigation reaches Sources and Settings at desktop and mobile widths", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await signIn(page);
  await openNav(page, "Sources", false);
  await expect(
    page.getByRole("heading", { name: "Sources", exact: true }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("navigation", { name: "Main navigation" })
      .getByRole("button", { name: "Sources", exact: true }),
  ).toHaveAttribute("aria-current", "page");
  await openNav(page, "Settings", false);
  await expect(
    page.getByRole("heading", { name: "Settings", exact: true }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("navigation", { name: "Main navigation" })
      .getByRole("button", { name: "Settings", exact: true }),
  ).toHaveAttribute("aria-current", "page");

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  await expect(page.getByLabel("Primary destinations")).toHaveCount(0);
  const more = page
    .getByRole("navigation", { name: "Main navigation" })
    .locator("details summary")
    .filter({ hasText: "More" });
  await expect(more).toBeVisible();
  const moreBox = await more.boundingBox();
  expect(moreBox).toBeTruthy();
  expect(moreBox!.x + moreBox!.width).toBeLessThanOrEqual(390);
  await openNav(page, "Sources", true);
  await expect(
    page.getByRole("heading", { name: "Sources", exact: true }),
  ).toBeVisible();
  await openNav(page, "Settings", true);
  await expect(
    page.getByRole("heading", { name: "Settings", exact: true }),
  ).toBeVisible();

  await page.setViewportSize({ width: 320, height: 640 });
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 320);
  const more320 = page
    .getByRole("navigation", { name: "Main navigation" })
    .locator("details summary")
    .filter({ hasText: "More" });
  await expect(more320).toBeVisible();
  const box320 = await more320.boundingBox();
  expect(box320).toBeTruthy();
  expect(box320!.x + box320!.width).toBeLessThanOrEqual(320);
});