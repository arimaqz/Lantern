import { describe, expect, it } from "vitest";
import { safeLink, displayTime } from "./api";
describe("untrusted source links", () => {
  it.each([
    "javascript:alert(1)",
    "data:text/html,x",
    "file:///etc/passwd",
    "https://user:secret@example.org",
  ])("rejects %s", (value) => expect(safeLink(value)).toBeUndefined());
  it("preserves original query and fragment", () =>
    expect(safeLink("https://example.org/post?id=2#section")).toBe(
      "https://example.org/post?id=2#section",
    ));
  it("labels missing dates", () =>
    expect(displayTime(null)).toBe("Unknown date"));
});
