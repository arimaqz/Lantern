import { useCallback, useEffect, useState } from "react";
import { api, displayTime } from "./api";
import { cn } from "./ui";
import { recentJobDismissible } from "./jobsUi";

export type JobRow = {
  id: string;
  kind: string;
  status: string;
  label: string;
  run_after: string;
  finished_at: string | null;
  safe_error_code: string | null;
  cancellable: boolean;
  source_id: string | null;
  item_id: string | null;
  dismissible?: boolean;
};

type JobList = {
  active: JobRow[];
  recent: JobRow[];
};

function statusLabel(status: string) {
  switch (status) {
    case "queued":
      return "Queued";
    case "running":
      return "Running";
    case "succeeded":
      return "Finished";
    case "failed":
      return "Failed";
    case "cancelled":
      return "Stopped";
    default:
      return status;
  }
}

export function Jobs({
  timezone,
  onError,
}: {
  timezone: string;
  onError: (e: unknown) => void;
}) {
  const [data, setData] = useState<JobList | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setData(await api<JobList>("/jobs?active=false&recent=true"));
    } catch (e) {
      onError(e);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => {
    let gone = false;
    let timer = 0;
    const tick = async () => {
      if (gone) return;
      try {
        const payload = await api<JobList>("/jobs?active=false&recent=true");
        if (!gone) {
          setData(payload);
          setLoading(false);
        }
      } catch (e) {
        if (!gone && loading) onError(e);
      }
      if (!gone) timer = window.setTimeout(tick, 2000);
    };
    void tick();
    return () => {
      gone = true;
      window.clearTimeout(timer);
    };
  }, [loading, onError]);

  async function stopJob(row: JobRow) {
    try {
      await api(`/jobs/${row.id}/cancel`, { method: "POST" });
      await load();
    } catch (e) {
      onError(e);
    }
  }

  async function clearJob(row: JobRow) {
    try {
      await api(`/jobs/${row.id}/dismiss`, { method: "POST" });
      await load();
    } catch (e) {
      onError(e);
    }
  }

  async function clearAllRecent() {
    try {
      await api("/jobs/dismiss-recent", { method: "POST" });
      await load();
    } catch (e) {
      onError(e);
    }
  }

  const active = data?.active ?? [];
  const recent = data?.recent ?? [];

  return (
    <div className="grid gap-4">
      {loading && !data ? (
        <p className="text-sm text-muted" role="status">
          Loading jobs…
        </p>
      ) : null}
      {!loading && active.length === 0 ? (
        <p className="text-sm text-muted" role="status">
          No queued or running jobs right now.
        </p>
      ) : active.length > 0 ? (
        <div className="mb-6">
          <h3 className="mb-2 text-sm font-medium">In progress</h3>
          <ul className="grid gap-2">
            {active.map((row) => (
              <li
                key={row.id}
                className={cn("flex flex-wrap items-center justify-between gap-2 rounded border border-line px-3 py-2 text-sm")}
              >
                <div>
                  <strong>{row.label}</strong>
                  <span className="text-muted"> · {statusLabel(row.status)}</span>
                  <div className="text-xs text-muted">
                    Since {displayTime(row.run_after, timezone)}
                  </div>
                </div>
                {row.cancellable ? (
                  <button
                    type="button"
                    className={cn("button secondary")}
                    onClick={() => void stopJob(row)}
                  >
                    Stop
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {recent.length > 0 ? (
        <div>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium">Recently finished (24h)</h3>
            <button
              type="button"
              className={cn("text-button")}
              onClick={() => void clearAllRecent()}
            >
              Clear all
            </button>
          </div>
          <ul className="grid gap-2 text-sm text-muted">
            {recent.map((row) => (
              <li
                key={row.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-line px-3 py-2"
              >
                <span>
                  {row.label} · {statusLabel(row.status)}
                  {row.safe_error_code
                    ? ` (${row.safe_error_code.replaceAll("_", " ")})`
                    : ""}
                  <span className="ms-2 block text-xs sm:inline sm:ms-2">
                    {row.finished_at
                      ? displayTime(row.finished_at, timezone)
                      : displayTime(row.run_after, timezone)}
                  </span>
                </span>
                {recentJobDismissible(row.dismissible) ? (
                  <button
                    type="button"
                    className={cn("button secondary")}
                    onClick={() => void clearJob(row)}
                  >
                    Clear
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}