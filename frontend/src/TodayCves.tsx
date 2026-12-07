import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { cn } from "./ui";
import { CveOverviewRow, type CveRow } from "./Cves";

const LIMIT = 8;

export function TodayCves({
  timezone,
  onViewAll,
  onError,
}: {
  timezone: string;
  onViewAll: () => void;
  onError?: (e: unknown) => void;
}) {
  const [rows, setRows] = useState<CveRow[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const request = useRef(0);

  const load = useCallback(async () => {
    const id = ++request.current;
    setLoading(true);
    setFailed(false);
    try {
      const data = await api<{
        items: CveRow[];
        total: number;
      }>(
        "/cves?" +
          new URLSearchParams({
            period: "today",
            timezone,
            limit: String(LIMIT),
          }),
      );
      if (id !== request.current) return;
      setRows(data.items);
      setTotal(data.total);
    } catch (e) {
      if (id === request.current) {
        setFailed(true);
        onError?.(e);
      }
    } finally {
      if (id === request.current) setLoading(false);
    }
  }, [timezone, onError]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className={cn("surface")} aria-label="Today's published CVEs">
      <div className={cn("section-heading")}>
        <div>
          <h2>Today&apos;s CVEs</h2>
          <small>
            NVD catalog for your local midnight window · {timezone} · listed here
            separately; selected CVEs may appear in AI today&apos;s feed summary
          </small>
        </div>
        <button type="button" className={cn("text-button")} onClick={onViewAll}>
          View CVE catalog
        </button>
      </div>
      {loading && !rows.length && (
        <p className="text-sm text-muted" aria-busy="true">
          Loading today&apos;s CVEs…
        </p>
      )}
      {failed && (
        <p className="text-sm text-failure" role="alert">
          Could not load today&apos;s CVE catalog.{" "}
          <button type="button" className={cn("text-button")} onClick={() => void load()}>
            Retry
          </button>
        </p>
      )}
      {!loading && !failed && !rows.length && (
        <p className="text-sm text-muted">
          No CVEs collected for this window in the local catalog.
        </p>
      )}
      <ul className="grid">
        {rows.map((row) => (
          <li key={row.cve_id} className={cn("feed-card flat")}>
            <CveOverviewRow row={row} timezone={timezone} />
          </li>
        ))}
      </ul>
      {total > rows.length && (
        <p className="mt-2 text-xs text-muted">
          {total.toLocaleString()} published today · showing {rows.length}
        </p>
      )}
    </section>
  );
}
