import { useCallback, useEffect, useState } from "react";
import { api, displayTime } from "./api";
import { sourceErrorMessage } from "./sourceErrors";
import { cn } from "./ui";

type RunHistory = {
  status: string;
  suggested_action: string;
  current_explanation: string | null;
  runs: {
    finished_at: string;
    outcome: string;
    inserted: number | null;
    safe_error_code: string | null;
    explanation: string | null;
    suggested_action?: string;
  }[];
};

const STATUS_LABEL: Record<string, string> = {
  paused: "Paused",
  in_progress: "Check running",
  never_ran: "Never checked",
  retry_scheduled: "Retry scheduled",
  queued: "Queued for check",
  overdue: "Overdue",
  healthy: "Healthy",
  healthy_no_new: "Healthy · no new articles yet",
  failed: "Needs attention",
};

export function SourceRunHistory({
  sourceId,
  timezone,
  refreshKey,
  onRetry,
  onReconnect,
  onSettings,
}: {
  sourceId: string;
  timezone: string;
  refreshKey: number;
  onRetry?: () => void;
  onReconnect?: () => void;
  onSettings?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<RunHistory | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const row = await api<RunHistory>("/sources/" + sourceId + "/runs");
      setData(row);
    } catch {
      setData(null);
      setError("Could not load run history.");
    } finally {
      setLoading(false);
    }
  }, [sourceId]);

  useEffect(() => {
    if (!open) return;
    void load();
  }, [load, refreshKey, open]);

  const action = data?.suggested_action;
  const actionControl =
    action === "retry" && onRetry ? (
      <button type="button" className={cn("text-button")} onClick={() => onRetry()}>
        Retry now
      </button>
    ) : action === "reconnect" && onReconnect ? (
      <button type="button" className={cn("text-button")} onClick={() => onReconnect()}>
        Reconnect
      </button>
    ) : action === "settings" && onSettings ? (
      <button type="button" className={cn("text-button")} onClick={() => onSettings()}>
        Open settings
      </button>
    ) : null;

  return (
    <details
      className="mt-2 text-sm"
      open={open}
      onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}
    >
      <summary className="cursor-pointer text-accent">Run history</summary>
      {loading && <p className="text-muted">Loading…</p>}
      {error && (
        <p className={cn("failure")}>
          {error}{" "}
          <button type="button" className={cn("text-button")} onClick={() => void load()}>
            Retry
          </button>
        </p>
      )}
      {data && !error && (
        <div className="mt-2 grid gap-1 text-muted">
          <p>
            Status:{" "}
            <span className="font-medium">
              {STATUS_LABEL[data.status] || data.status.replaceAll("_", " ")}
            </span>
          </p>
          {data.current_explanation && (
            <p className={cn("failure")}>{data.current_explanation}</p>
          )}
          {actionControl}
          <ul className="mt-2 grid gap-1">
            {data.runs.map((r, i) => (
              <li key={i} className="border-t border-line pt-1">
                <span className="font-medium">{r.outcome}</span> ·{" "}
                {displayTime(r.finished_at, timezone)}
                {r.outcome === "success" && (
                  <> · {r.inserted ?? 0} new item{(r.inserted ?? 0) === 1 ? "" : "s"}</>
                )}
                {r.safe_error_code && (
                  <span className="block text-xs">
                    {sourceErrorMessage(r.safe_error_code)}
                  </span>
                )}
                {r.explanation && (
                  <span className="block text-xs">{r.explanation}</span>
                )}
              </li>
            ))}
            {!data.runs.length && <li>No finished runs recorded yet.</li>}
          </ul>
        </div>
      )}
    </details>
  );
}