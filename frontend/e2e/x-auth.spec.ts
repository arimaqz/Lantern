import { test, expect } from "@playwright/test";
import fs from "node:fs";
import { execFileSync } from "node:child_process";
const credentials = JSON.parse(
  fs.readFileSync(process.env.LANTERN_E2E_CREDENTIALS_FILE!, "utf8"),
);
test("X credential form is write-only and applies/removes a synthetic token without manual file editing", async ({
  page,
}) => {
  await page.goto("/?view=sources");
  await page.getByLabel("Username", { exact: true }).fill(credentials.username);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.locator('details[aria-label="X sources"] > summary').click();
  await page.getByRole("button", { name: "Reconnect X", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Reconnect X", exact: true });
  const input = dialog.getByLabel("X auth_token", { exact: true });
  await expect(input).toHaveAttribute("type", "password");
  await expect(input).toHaveValue("");
  const synthetic = "synthetic_browser_token_" + "a".repeat(25);
  await page.route("**/api/v1/sources/*/reconnect", (route) =>
    route.fulfill({
      json: {
        id: "11111111-1111-4111-8111-111111111111",
        status: "succeeded",
        safe_error_code: null,
      },
    }),
  );
  await page.route("**/api/v1/sources/*/refresh", (route) =>
    route.fulfill({
      json: {
        id: "11111111-1111-4111-8111-111111111111",
        status: "succeeded",
        safe_error_code: null,
      },
    }),
  );
  await input.fill(synthetic);
  const saving = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/v1/x-credentials") &&
      r.request().method() === "POST",
  );
  await dialog
    .getByRole("button", { name: "Save and test", exact: true })
    .click();
  const response = await saving;
  expect(response.status()).toBe(202);
  expect(await response.text()).not.toContain(synthetic);
  await expect(input).toHaveValue("");
  execFileSync(
    process.env.LANTERN_TEST_PYTHON!,
    ["../scripts/x_credential_browser_fixture.py"],
    { env: process.env, stdio: "pipe" },
  );
  await expect(dialog.getByRole("status")).toContainText(
    "X connection verified",
  );
  const metadata = await page.request.get("/api/v1/x-credentials");
  expect(await metadata.text()).not.toContain(synthetic);
  await dialog
    .getByRole("button", { name: "Remove token from Lantern", exact: true })
    .click();
  const removing = page.waitForResponse((r) =>
    r.url().endsWith("/api/v1/x-credentials/remove"),
  );
  await dialog
    .getByRole("button", { name: "Confirm removal", exact: true })
    .click();
  expect((await removing).status()).toBe(202);
  execFileSync(
    process.env.LANTERN_TEST_PYTHON!,
    ["../scripts/x_credential_browser_fixture.py"],
    { env: process.env, stdio: "pipe" },
  );
  await expect(dialog.getByRole("status")).toContainText(
    "Token removed from Lantern",
  );
  await dialog
    .getByRole("button", { name: "Close Reconnect X", exact: true })
    .click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByRole("tab", { name: "Integrations", exact: true }).click();
  await expect(page.getByLabel("X auth_token", { exact: true })).toHaveValue("");
});
