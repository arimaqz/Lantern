import { type ReactNode, useEffect, useState } from "react";
import {
  ApiError,
  api,
  displayCalendarDate,
  displayTime,
  safeLink,
} from "./api";
import { cn } from "./ui";
import { Bidi } from "./visuals";
import { CollectionPicker } from "./CollectionPicker";
import { WatchlistAddFromCve } from "./WatchlistAddFromCve";
import type { CveNewsMention, CveRow } from "./Cves";

type CveDetail = CveRow & {
  kev_vendor_project?: string | null;
  kev_product?: string | null;
};

export function CveDetailPage({
  cveId,
  timezone,
  onBack,
  onOpenReport,
  onError,
}: {
  cveId: string;
  timezone: string;
  onBack: () => void;
  onOpenReport?: (itemId: string) => void;
  onError?: (e: unknown) => void;
}) {
  const [attempt, setAttempt] = useState(0);
  const [row, setRow] = useState<CveDetail | null>(null);
  const [loadedId, setLoadedId] = useState<string | null>(null);
  const [problem, setProblem] = useState<"missing" | "retry" | null>(null);
  const [showCollection, setShowCollection] = useState(false);

  useEffect(() => {
    let gone = false;
    const requested = cveId;
    setRow(null);
    setLoadedId(null);
    setProblem(null);
    setShowCollection(false);
    api<CveDetail>("/cves/" + encodeURIComponent(requested))
      .then((data) => {
        if (gone || data.cve_id.toUpperCase() !== requested.toUpperCase()) return;
        setRow(data);
        setProblem(null);
        setLoadedId(requested);
      })
      .catch((e) => {
        if (gone) return;
        const missing = e instanceof ApiError && e.status === 404;
        setRow(null);
        setProblem(missing ? "missing" : "retry");
        setLoadedId(requested);
        if (!missing) onError?.(e);
      });
    return () => {
      gone = true;
    };
  }, [cveId, attempt, onError]);

  if (loadedId !== cveId) {
    return <p className="text-sm text-muted">Loading {cveId}…</p>;
  }
  if (problem === "retry") {
    return (
      <section className={cn("surface")}>
        <h1 className="font-mono text-xl font-bold text-ink">{cveId}</h1>
        <p className="text-sm text-muted">The CVE record could not be loaded.</p>
        <button
          type="button"
          className={cn("text-button")}
          onClick={() => setAttempt((value) => value + 1)}
        >
          Retry
        </button>
      </section>
    );
  }
  if (!row || row.cve_id.toUpperCase() !== cveId.toUpperCase()) {
    return (
      <section className={cn("surface")}>
        <h1 className="font-mono text-xl font-bold text-ink">{cveId}</h1>
        <p className="text-sm text-muted">CVE not found in the local catalog.</p>
        <button type="button" className={cn("text-button")} onClick={onBack}>
          Back to catalog
        </button>
      </section>
    );
  }

  const mentions = row.news_mentions ?? [];
  const cvssValue = !row.nvd_present
    ? "Not in local NVD catalog"
    : row.cvss_score != null
      ? `${row.severity} · ${row.cvss_score} (${row.cvss_version ?? "unknown"})`
      : "CVSS not available";

  return (
    <section className={cn("surface")} aria-labelledby="cve-detail-heading">
      <div className={cn("section-heading")}>
        <div>
          <h1 id="cve-detail-heading" className="font-mono text-xl font-bold text-ink">
            {row.cve_id}
          </h1>
          {row.title && <Bidi className="text-sm text-muted" text={row.title} block />}
        </div>
        <ActionRow>
          <button type="button" className={cn("text-button")} onClick={onBack}>
            Back
          </button>
        </ActionRow>
      </div>
      <dl className="grid gap-3 text-sm">
        <DetailRow
          label="NVD publication"
          value={
            row.published_at
              ? displayTime(row.published_at, timezone)
              : "Not in local NVD catalog"
          }
        />
        <DetailRow
          label="NVD last modified"
          value={
            row.modified_at
              ? displayTime(row.modified_at, timezone)
              : "Not in local NVD catalog"
          }
        />
        <DetailRow label="CVSS" value={cvssValue} />
        <DetailRow
          label="CISA date added"
          value={
            row.kev_date_added
              ? displayCalendarDate(row.kev_date_added)
              : "Not on CISA KEV list"
          }
        />
        {row.kev_vendor_project && (
          <DetailRow label="Vendor / project" value={row.kev_vendor_project} />
        )}
        {row.kev_product && <DetailRow label="Product" value={row.kev_product} />}
        {row.kev_required_action && (
          <DetailRow label="CISA required action" value={row.kev_required_action} />
        )}
        {row.kev_due_date && (
          <DetailRow label="Agency due date" value={row.kev_due_date} />
        )}
        {row.kev_ransomware_use && (
          <DetailRow label="Known ransomware use" value={row.kev_ransomware_use} />
        )}
      </dl>
      <div className="mt-4 flex flex-wrap gap-3 text-sm">
        {row.nvd_url && (
          <a
            className="text-accent"
            href={safeLink(row.nvd_url)}
            target="_blank"
            rel="noreferrer"
          >
            NVD record
          </a>
        )}
        {row.kev_source_url && (
          <a
            className="text-accent"
            href={safeLink(row.kev_source_url)}
            target="_blank"
            rel="noreferrer"
          >
            CISA KEV entry
          </a>
        )}
      </div>
      {row.summary && (
        <p className="mt-4 text-sm leading-relaxed text-ink">
          <Bidi text={row.summary} block />
        </p>
      )}
      <div className="mt-6 flex flex-wrap items-center gap-2 border-t border-line pt-4">
        <WatchlistAddFromCve cveId={row.cve_id} onError={onError} />
        {showCollection ? (
          <CollectionPicker cveId={row.cve_id} onError={onError} />
        ) : (
          <button
            type="button"
            className={cn("button secondary")}
            onClick={() => setShowCollection(true)}
          >
            Add to collection
          </button>
        )}
      </div>
      {mentions.length > 0 && (
        <RelatedNews heading="Related in Lantern" mentions={mentions} onOpenReport={onOpenReport} />
      )}
    </section>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid gap-0.5">
      <dt className="text-sm font-bold text-ink">{label}</dt>
      <dd>
        <Bidi text={value} />
      </dd>
    </div>
  );
}

function ActionRow({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-2">{children}</div>;
}

function RelatedNews({
  heading,
  mentions,
  onOpenReport,
}: {
  heading: string;
  mentions: CveNewsMention[];
  onOpenReport?: (itemId: string) => void;
}) {
  return (
    <div className="mt-6 border-t border-line pt-4">
      <h3 className="text-sm font-bold text-ink">{heading}</h3>
      <ul className="mt-2 grid gap-2">
        {mentions.map((ref) => (
          <li key={ref.item_id} className="text-sm">
            {onOpenReport ? (
              <button
                type="button"
                className="text-left text-accent"
                onClick={() => onOpenReport(ref.item_id)}
              >
                <Bidi text={ref.title} />
              </button>
            ) : (
              <Bidi text={ref.title} />
            )}
            {ref.original_url && (
              <a
                className="ms-2 text-xs text-muted"
                href={safeLink(ref.original_url)}
                target="_blank"
                rel="noreferrer"
              >
                Original
              </a>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}