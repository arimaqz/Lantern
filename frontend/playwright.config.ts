import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: process.env.LANTERN_ORIGIN || "http://127.0.0.1:8082",
    channel: process.env.LANTERN_BROWSER_CHANNEL || undefined,
    headless: true,
    trace: "off",
    screenshot: "off",
  },
  reporter: "list",
});
