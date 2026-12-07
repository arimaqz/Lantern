import { expect, test } from "vitest";
import type { AiQueueJob } from "./api";
import { isDailySummaryGenerating } from "./dailySummaryUi";

function job(status: AiQueueJob["status"]): AiQueueJob {
  return {
    id: "job-1",
    kind: "daily_summary",
    label: "Today's summary",
    status,
    position: 1,
    ahead: 0,
  };
}

test("blocks summarize today while the daily summary job is queued or running", () => {
  expect(isDailySummaryGenerating(false, job("queued"))).toBe(true);
  expect(isDailySummaryGenerating(false, job("running"))).toBe(true);
  expect(isDailySummaryGenerating(true, undefined)).toBe(true);
  expect(isDailySummaryGenerating(false, job("succeeded"))).toBe(false);
  expect(isDailySummaryGenerating(false, undefined)).toBe(false);
});