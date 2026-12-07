import { cn } from "./ui";
import {
  briefingPointSourcePrefix,
  refAnchorId,
  refDisplayLabel,
} from "./briefingCitations";
import { Bidi, direction } from "./visuals";
import { useEffect, useState } from "react";
import {
  api,
  safeLink,
  displayTime,
  type AiQueue,
  type AiQueueJob,
  type Briefing,
  type Job,
} from "./api";
import { isDailySummaryGenerating } from "./dailySummaryUi";

function ordinal(value: number): string {
  const mod100 = value % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${value}th`;
  if (value % 10 === 1) return `${value}st`;
  if (value % 10 === 2) return `${value}nd`;
  if (value % 10 === 3) return `${value}rd`;
  return `${value}th`;
}

export function aiQueueStatus(job: AiQueueJob, depth: number): string {
  if (job.status === "running") return `${job.label} is running now.`;
  if (job.ahead === 0) return `${job.label} is next in the AI queue.`;
  const ahead =
    job.ahead === 1 ? "1 request is ahead" : `${job.ahead} requests are ahead`;
  return `${job.label} is ${ordinal(job.position)} of ${depth} in the AI queue. ${ahead}.`;
}

function digestItemLabel(
  items: { kind?: string }[],
  briefingKind: string,
  pointCount?: number,
): string {
  const reports = items.filter((item) => item.kind !== "cve").length;
  const cves = items.filter((item) => item.kind === "cve").length;
  if (briefingKind === "title_digest" && pointCount) {
    const parts = [`${pointCount} lines`];
    if (reports) parts.push(`${reports} reports`);
    if (cves) parts.push(`${cves} CVEs`);
    return parts.join(" · ");
  }
  const parts: string[] = [];
  if (reports) parts.push(`${reports} reports`);
  if (cves) parts.push(`${cves} CVEs`);
  return parts.length ? parts.join(" · ") : "0 items";
}
export async function waitForJob(
  job: Job,
  onStatus: (s: string) => void,
  errorMessages: Record<string, string> = {},
): Promise<Job> {
  const messages: Record<string, string> = {
    dependency_unavailable:
      "The local AI service could not be reached. Check that its server and selected model are running.",
    ai_timeout: "The local model did not respond within the time limit.",
    ai_request_rejected_check_model:
      "The local server rejected the request. Check model compatibility and server settings.",
    invalid_provider_response:
      "The local model returned an invalid result. Nothing was published.",
    ai_output_truncated:
      "The model reached its output limit. Nothing was published.",
    ai_empty_response: "The local model returned an empty answer.",
    no_items_today:
      "No reports were published on that day in this timezone.",
    invalid_briefing_day: "That date is not valid for a briefing.",
  };
  for (let i = 0; i < 450; i++) {
    const current = i === 0 ? job : await api<Job>("/jobs/" + job.id);
    if (current.status === "succeeded") return current;
    if (["failed", "cancelled"].includes(current.status))
      throw new Error(
        errorMessages[current.safe_error_code || ""] ||
          messages[current.safe_error_code || ""] ||
          current.safe_error_code?.replaceAll("_", " ") ||
          current.status,
      );
    const queue = await api<AiQueue>("/ai/queue").catch(() => null);
    const place = queue?.yours.find((item) => item.id === current.id);
    onStatus(
      place
        ? aiQueueStatus(place, queue?.depth ?? place.position)
        : current.status === "queued" && current.safe_error_code
          ? "Retry pending: " + current.safe_error_code.replaceAll("_", " ")
          : current.status === "running"
            ? "Processing…"
            : "Queued…",
    );
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(
    "Still processing. You can return later to check the saved result.",
  );
}
export function DailySummary({
  briefings,
  enabled,
  timezone,
  onChanged,
  onError,
  aiQueue,
  onOpenJobs,
}: {
  briefings: Briefing[];
  enabled: boolean;
  timezone: string;
  onChanged: () => Promise<void>;
  onError: (e: unknown) => void;
  aiQueue: AiQueue | null;
  onOpenJobs?: () => void;
}) {
  const [busy, setBusy] = useState(false),
    [status, setStatus] = useState(""),
    [runJobId, setRunJobId] = useState<string | null>(null),
    [cancelling, setCancelling] = useState(false);
  const dailyJob = aiQueue?.yours.find((job) => job.kind === "daily_summary");
  const dailyActive = isDailySummaryGenerating(busy, dailyJob);
  const cancelJobId = dailyJob?.id ?? runJobId;
  const day = (date: Date) =>
    new Intl.DateTimeFormat("en-CA", {
      timeZone: timezone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(date);
  const todayLocal = day(new Date());
  const summary = briefings.find(
    (b) =>
      ["daily_summary", "title_digest"].includes(b.body.kind) &&
      b.body.timezone === timezone &&
      day(new Date(b.window_start)) === todayLocal,
  );

  useEffect(() => {
    if (!dailyActive || !dailyJob) return;
    setStatus(aiQueueStatus(dailyJob, aiQueue?.depth ?? dailyJob.position));
  }, [dailyActive, dailyJob, aiQueue?.depth]);

  async function runDaily(existingId?: string) {
    setBusy(true);
    setRunJobId(existingId ?? null);
    try {
      const job = existingId
        ? await api<Job>("/jobs/" + existingId)
        : await api<Job>("/daily-summaries", {
            method: "POST",
            body: JSON.stringify({ timezone }),
          });
      setRunJobId(job.id);
      const finished = await waitForJob(job, setStatus);
      await onChanged();
      const briefingId = finished.result?.briefing_id;
      let savedKind: string | undefined;
      if (briefingId) {
        const list = await api<Briefing[]>("/briefings");
        savedKind = list.find((row) => row.id === briefingId)?.body.kind;
      }
      setStatus(
        savedKind === "title_digest"
          ? "AI synthesis did not run. A title-only digest was saved."
          : "Today’s briefing saved.",
      );
    } catch (e) {
      const message = e instanceof Error ? e.message : "";
      if (message === "cancelled") {
        setStatus("Stopped.");
        await onChanged();
      } else {
        onError(e);
        setStatus("Could not complete the briefing.");
      }
    } finally {
      setBusy(false);
      setRunJobId(null);
    }
  }

  return (
    <section className={cn("surface daily-summary")}>
      <div className={cn("section-heading")}>
        <div>
          <h2>Today's feed summary</h2>
          <small>
            {enabled
              ? `Intelligence stream and today’s NVD CVEs when AI summarizes · ${timezone}`
              : `Intelligence stream only · title digest when AI is off · ${timezone}`}
          </small>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            className={cn("button secondary")}
            disabled={isDailySummaryGenerating(busy, dailyJob)}
            onClick={() => void runDaily(dailyJob?.id)}
          >
            {isDailySummaryGenerating(busy, dailyJob)
              ? "Generating…"
              : summary
                ? enabled
                  ? "Update today’s summary"
                  : "Update title digest"
                : enabled
                  ? "Summarize today"
                  : "Create title digest"}
          </button>
          {dailyActive && cancelJobId ? (
            <button
              type="button"
              className={cn("button secondary")}
              disabled={cancelling}
              onClick={async () => {
                setCancelling(true);
                try {
                  await api("/jobs/" + cancelJobId + "/cancel", { method: "POST" });
                  setStatus("Stopping…");
                  await onChanged();
                } catch (e) {
                  onError(e);
                } finally {
                  setCancelling(false);
                }
              }}
            >
              Stop
            </button>
          ) : null}
        </div>
      </div>
      {(status || dailyActive) && (
        <p role="status" aria-live="polite">
          {status ||
            (dailyJob
              ? aiQueueStatus(dailyJob, aiQueue?.depth ?? dailyJob.position)
              : "")}
          {dailyActive && onOpenJobs ? (
            <>
              {" "}
              <button type="button" className={cn("text-button")} onClick={onOpenJobs}>
                Open jobs
              </button>
            </>
          ) : null}
        </p>
      )}
      {summary ? (
        <details className={cn("daily-result")}>
          <summary>
            {summary.body.kind === "daily_summary"
              ? "Read today’s AI summary"
              : "Read today’s title-only digest"}{" "}
            ·{" "}
            {digestItemLabel(
              summary.body.items,
              summary.body.kind,
              summary.body.points?.length,
            )}
          </summary>
          <div className={cn("eyebrow")}>
            {summary.body.kind === "daily_summary"
              ? "AI GENERATED · EXCERPTS ONLY"
              : "TITLE-ONLY DIGEST · NO AI SUMMARY"}
          </div>
          {summary.body.points?.length ? (
            <ul className="my-3 list-disc space-y-2 px-5 leading-6 marker:text-accent">
              {summary.body.points.map((p, i) => (
                <li key={i} dir={direction(p.text)} className="text-start">
                  {(() => {
                    const prefix = briefingPointSourcePrefix(p.source);
                    return prefix ? (
                      <span className={cn("subtle")}>{prefix}</span>
                    ) : null;
                  })()}
                  <Bidi text={p.text} />{" "}
                  <bdi dir="ltr">
                    {(p.evidence_ids ?? p.citation_ids ?? []).map((c) => (
                      <a
                        key={c}
                        href={
                          "#" +
                          refAnchorId(summary.id, c, summary.body.items)
                        }
                        className="text-accent underline"
                        tabIndex={0}
                      >
                        [{refDisplayLabel(c, summary.body.items)}]{" "}
                      </a>
                    ))}
                  </bdi>
                </li>
              ))}
            </ul>
          ) : null}
          <p className={cn("subtle")}>{summary.body.coverage}</p>
          <small>
            {summary.body.model_id && summary.body.model_id !== "none"
              ? summary.body.model_id + " · "
              : ""}
            {displayTime(summary.created_at, timezone)}
          </small>
          <div className={cn("digest-sources")}>
            {summary.body.items.map((m) => (
              <div
                className={cn("briefing-item")}
                id={refAnchorId(
                  summary.id,
                  m.evidence_id || `ev${m.citation}`,
                  summary.body.items,
                )}
                key={m.evidence_id || m.citation}
              >
                <span>[{m.citation}]</span>
                <div>
                  <strong>
                    {m.kind === "cve" && m.cve_id ? (
                      <bdi dir="ltr" className="font-mono">
                        {m.cve_id}
                      </bdi>
                    ) : null}
                    {m.kind === "cve" && m.cve_id ? " · " : null}
                    <Bidi text={m.title} block />
                  </strong>
                  <small>
                    <Bidi text={m.publisher_names?.join(" · ") || ""} />
                  </small>
                  {m.urls.map((url) => (
                    <a
                      className={cn("source-link")}
                      key={url}
                      href={safeLink(url)}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      <bdi dir="ltr">{url}</bdi>
                    </a>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </details>
      ) : (
        <p className={cn("subtle")}>
          {enabled
            ? "Create a cited overview of today’s reports and published CVEs from the NVD catalog."
            : "Create a title-only digest of intelligence reports. CVE catalog entries are included only in AI summaries."}
        </p>
      )}
    </section>
  );
}
