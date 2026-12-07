import { test, expect } from "@playwright/test";

test("WSTG: SPA shell exposes hardened headers", async ({ request }) => {
  const response = await request.get("/");
  expect(response.status()).toBe(200);
  const headers = response.headers();
  const csp = headers["content-security-policy"] ?? "";
  expect(csp).toContain("script-src 'self'");
  expect(csp).toContain("frame-ancestors 'none'");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["x-frame-options"]).toBe("DENY");
});

test("WSTG: API health stays anonymous and minimal", async ({ request }) => {
  const response = await request.get("/api/v1/health/live");
  expect(response.status()).toBe(200);
  const body = await response.json();
  expect(body).toEqual({ status: expect.any(String) });
  expect(Object.keys(body)).toEqual(["status"]);
});
