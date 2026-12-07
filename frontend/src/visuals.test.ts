import { describe, it, expect } from "vitest";
import { direction, visibleCopy } from "./visuals";
describe("mixed Persian and English content direction", () => {
  it("keeps a Persian paragraph RTL with Latin identifiers and URLs", () => {
    expect(
      direction(
        "گزارش امنیت امروز درباره CVE-2026-12345 و https://example.org/advisory منتشر شد.",
      ),
    ).toBe("rtl");
    expect(direction("This English report quotes سلام briefly.")).toBe("ltr");
    expect(direction("https://example.org/CVE-2026-12345")).toBe("ltr");
  });
  it("drops bidi overrides and keeps the Persian joiner", () => {
    expect(visibleCopy("safe\u202eevil")).toBe("safeevil");
    expect(visibleCopy("نیم\u200cفاصله")).toBe("نیم\u200cفاصله");
  });
});
