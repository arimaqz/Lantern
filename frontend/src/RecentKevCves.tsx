import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { formatCveCatalogSyncNote, type CveCatalogSync } from "./cveCatalogSync";
import { cn } from "./ui";
import { CveOverviewRow, type CveRow } from "./Cves";

const LIMIT = 5;

export function RecentKevCves({
  timezone,
  windowTimezone,
  onViewAll,
  onOpenCve,
  onError,
}: {
  timezone: string;
  windowTimezone: string;
  onViewAll: () => void;
  onOpenCve: (cveId: string) => void;
  onError?: (e: unknown) => void;
}) {
  const [rows, setRows] = useState<CveRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [staleNote, setStaleNote] = useState("");
  const [neverSynced, setNeverSynced] = useState(false);
  const request = useRef(0);

  const load = useCallback(async () => {
    const id = ++request.current;
    setLoading(true);
    setFailed(false);
  try {
      const data = await api<{
        items: CveRow[];
        sync: CveCatalogSync;
      }>(
        "/cves?" +
          new URLSearchParams({
            period: "7d",
            timezone: windowTimezone,
            sort: "kev_added",
            known_exploited: "yes",
            limit: String(LIMIT),
          }),
      );
      if (id !== request.current) return;
      setRows(data.items);
      const kev = (data.sync.sources ?? []).find((s) => s.id === "kev");
      const status = formatCveCatalogSyncNote(data.sync, timezone);
      setNeverSynced(!kev?.total && !kev?.last_success_at);
      if (status.failed && data.items.length) {
        setStaleNote(status.note);
      } else {
        setStaleNote(status.note);
      }
    } catch (e) {
      if (id === request.current) {
        setFailed(true);
        if (!rows.length) onError?.(e);
      }
    } finally {
      if (id === request.current) setLoading(false);
    }
  }, [windowTimezone, onError, rows.length]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className={cn("surface")} aria-label="New to CISA KEV">
      <div className={cn("section-heading")}>
        <div>
          <h2>New to CISA KEV</h2>
          <small>
            Added in the last seven calendar days ({windowTimezone}) · distinct from
            today&apos;s NVD publications
          </small>
        </div>
        <button
          type="button"
          className={cn("text-button")}
          onClick={onViewAll}
        >
          View recent KEV additions
        </button>
      </div>
      {staleNote && (
        <p className="text-xs text-muted" role="status">
          {staleNote}
        </p>
      )}
      {loading && !rows.length && (
        <p className="text-sm text-muted" aria-busy="true">
          Loading KEV additions…
        </p>
      )}
      {failed && !rows.length && (
        <p className="text-sm text-failure" role="alert">
          Could not refresh the KEV catalog.{" "}
          <button type="button" className={cn("text-button")} onClick={() => void load()}>
            Retry
          </button>
        </p>
      )}
      {neverSynced && !rows.length && !loading && !failed && (
        <p className="text-sm text-muted">
          CISA KEV has not synced yet. Entries appear after the first successful
          catalog sync.
        </p>
      )}
      {!neverSynced && !loading && !failed && !rows.length && (
        <p className="text-sm text-muted">No KEV additions in the last seven days.</p>
      )}
      <ul className="grid">
        {rows.map((row) => (
          <li key={row.cve_id} className={cn("feed-card flat")}>
            <CveOverviewRow
              row={row}
              timezone={timezone}
              onOpenCve={onOpenCve}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}