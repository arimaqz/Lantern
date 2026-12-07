import type { AiQueueJob } from "./api";

export function isDailySummaryGenerating(
  busy: boolean,
  dailyJob: AiQueueJob | undefined,
): boolean {
  const dailyActive =
    Boolean(dailyJob) &&
    (dailyJob!.status === "queued" || dailyJob!.status === "running");
  return busy || dailyActive;
}