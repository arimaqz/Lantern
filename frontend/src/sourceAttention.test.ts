import { describe, expect, it } from "vitest";
import type { Source } from "./api";
import { sourceNeedsAttention, summarizeSectionAttention } from "./sourceAttention";

function source(partial: Partial<Source>): Source {
  return {
    id: "1",
    name: "Test",
    url: "https://example.org/feed",
    adapter_type: "rss",
    enabled: true,
    health: "unavailable",
    safe_error_code: null,
    config_version: 1,
    last_success_at: null,
    next_due_at: "2026-01-01T00:00:00Z",
    archived: false,
    ...partial,
  } as Source;
}

describe("sourceNeedsAttention", () => {
  it("ignores healthy and unverified sources", () => {
    expect(sourceNeedsAttention(source({ health: "healthy" }))).toBe(false);
    expect(sourceNeedsAttention(source({ health: "unverified" }))).toBe(false);
    expect(
      sourceNeedsAttention(source({ enabled: false, health: "unavailable" })),
    ).toBe(false);
  });

  it("flags unavailable and auth_required", () => {
    expect(sourceNeedsAttention(source({ health: "unavailable" }))).toBe(true);
    expect(
      sourceNeedsAttention(
        source({
          adapter_type: "x",
          health: "auth_required",
          safe_error_code: "x_auth_required",
        }),
      ),
    ).toBe(true);
  });
});

describe("summarizeSectionAttention", () => {
  it("collapses RSSHub failures in a social section", () => {
    const sources = [
      source({
        adapter_type: "telegram",
        safe_error_code: "rsshub_unreachable",
      }),
      source({
        id: "2",
        adapter_type: "telegram",
        safe_error_code: "rsshub_unreachable",
      }),
    ];
    const { count, hints } = summarizeSectionAttention(sources);
    expect(count).toBe(2);
    expect(hints).toHaveLength(1);
    expect(hints[0]).toContain("RSSHub");
    expect(hints[0]).toContain("2 sources");
  });
});
