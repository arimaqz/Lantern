import { describe, expect, test } from "vitest";
import {
  NOTIFICATION_WINDOW_MS,
  appendNotification,
  pruneNotifications,
  type AppNotification,
} from "./notifications";

test("pruneNotifications drops items older than 24 hours", () => {
  const now = Date.parse("2026-03-20T12:00:00.000Z");
  const rows: AppNotification[] = [
    {
      id: "a",
      message: "Fresh",
      created_at: "2026-03-20T11:00:00.000Z",
    },
    {
      id: "b",
      message: "Stale",
      created_at: "2026-03-18T11:00:00.000Z",
    },
  ];
  const kept = pruneNotifications(rows, now);
  expect(kept).toHaveLength(1);
  expect(kept[0]?.id).toBe("a");
  expect(NOTIFICATION_WINDOW_MS).toBe(86_400_000);
});

describe("appendNotification", () => {
  test("prepends trimmed messages and caps through prune", () => {
    const next = appendNotification([], "  Briefing removed.  ");
    expect(next).toHaveLength(1);
    expect(next[0]?.message).toBe("Briefing removed.");
    expect(appendNotification(next, "")).toHaveLength(1);
  });
});