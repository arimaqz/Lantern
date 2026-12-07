import { sourceLabel } from "./stories";
import { sourceErrorMessage } from "./sourceErrors";
import { displayTime, type Source } from "./api";
import { cn } from "./ui";
import { Bidi } from "./visuals";
import { PlatformBadge } from "./Platform";
import { SourceSectionAttention } from "./SourceSectionAttention";
import { SourceVerifyingNote, SourceVerifyButton } from "./SourceVerifyControl";
import {
  CISA_KEV_FEED_URL,
  type CveCatalogSourceSync,
} from "./cveCatalogSync";

const KEV_BUSY_ID = "catalog-kev";

export function CveSourcesPanel({
  catalog,
  kev,
  catalogForAttention,
  userRole,
  actionBusyId,
  verifyingSourceIds,
  timezone,
  onAction,
  onEdit,
  onKevRefresh,
  onVerifyAll,
  verifyBusy,
}: {
  catalog: Source[];
  kev?: CveCatalogSourceSync | null;
  catalogForAttention?: Source[];
  userRole: string;
  actionBusyId: string | null;
  verifyingSourceIds: ReadonlySet<string>;
  timezone: string;
  onAction: (s: Source, action: "refresh" | "verify" | "toggle") => void;
  onEdit: (s: Source) => void;
  onKevRefresh?: () => void;
  onVerifyAll?: () => void;
  verifyBusy?: boolean;
}) {
  const row = (s: Source) => (
    <div className={cn("source-row")} key={s.id}>
      <div className={cn("source-title")}>
        <strong>
          <Bidi text={s.name} />
        </strong>
        <span className={cn("tag")}>{sourceLabel(s.adapter_type)}</span>
        <small>
          <bdi dir="ltr">{s.url}</bdi>
        </small>
      </div>
      <div className={cn("source-timing")}>
        <span
          className={cn(
            "health-badge " + (s.enabled ? s.health : "paused"),
          )}
        >
          {!s.enabled ? "Paused" : s.health.replaceAll("_", " ")}
        </span>
        <small>
          Last success:{" "}
          {s.last_success_at
            ? displayTime(s.last_success_at, timezone)
            : "Not yet"}
        </small>
        <small>
          Next sync:{" "}
          {s.enabled ? displayTime(s.next_due_at, timezone) : "Paused"}
        </small>
        {s.safe_error_code && (
          <small className={cn("failure")} title={s.safe_error_code}>
            {sourceErrorMessage(s.safe_error_code, s.adapter_type)}
          </small>
        )}
        <SourceVerifyingNote active={verifyingSourceIds.has(s.id)} />
      </div>
      {userRole === "admin" && (
        <div className={cn("row-actions")}>
          <button
            type="button"
            className={cn("text-button quiet")}
            disabled={actionBusyId === s.id}
            onClick={() => onEdit(s)}
          >
            Edit
          </button>
          <SourceVerifyButton
            active={verifyingSourceIds.has(s.id)}
            enabled={s.enabled && actionBusyId !== s.id}
            onClick={() => onAction(s, "verify")}
          />
          <button
            type="button"
            className={cn("text-button quiet")}
            disabled={actionBusyId === s.id}
            onClick={() => onAction(s, "toggle")}
          >
            {s.enabled ? "Pause" : "Resume"}
          </button>
          <button
            type="button"
            className={cn("button secondary")}
            disabled={!s.enabled || actionBusyId === s.id}
            onClick={() => onAction(s, "refresh")}
          >
            Sync now
          </button>
        </div>
      )}
    </div>
  );

  const kevRow = (entry: CveCatalogSourceSync) => (
    <div className={cn("source-row")} key="kev">
      <div className={cn("source-title")}>
        <strong>
          <Bidi text={entry.label} />
        </strong>
        <span className={cn("tag")}>{sourceLabel("kev")}</span>
        <small>
          <bdi dir="ltr">{CISA_KEV_FEED_URL}</bdi>
        </small>
      </div>
      <div className={cn("source-timing")}>
        <span className={cn("health-badge " + entry.health)}>
          {entry.health.replaceAll("_", " ")}
        </span>
        <small>
          {entry.total.toLocaleString()} {entry.total_label.toLowerCase()}
        </small>
        <small>
          Last success:{" "}
          {entry.last_success_at
            ? displayTime(entry.last_success_at, timezone)
            : "Not yet"}
        </small>
        <small>Next sync: About hourly</small>
        {entry.safe_error_code && (
          <small className={cn("failure")} title={entry.safe_error_code}>
            {sourceErrorMessage(entry.safe_error_code, "kev")}
          </small>
        )}
      </div>
      {userRole === "admin" && onKevRefresh && (
        <div className={cn("row-actions")}>
          <button
            type="button"
            className={cn("button secondary")}
            disabled={actionBusyId === KEV_BUSY_ID}
            onClick={() => onKevRefresh()}
          >
            Sync now
          </button>
        </div>
      )}
    </div>
  );

  const catalogCount = catalog.length + (kev ? 1 : 0);
  const attentionSources = catalogForAttention ?? catalog;
  return (
    <details
      className={cn("source-collapse mb-4")}
      aria-label="CVE catalog sources"
    >
      <summary>
        <div className="flex w-full flex-wrap items-center gap-2">
          <PlatformBadge kind="cve" />
          <span className="min-w-0 text-xs text-muted sm:flex-1">
            NVD published CVEs and CISA Known Exploited Vulnerabilities (
            {catalogCount})
          </span>
          <SourceSectionAttention sources={attentionSources} compact />
        </div>
      </summary>
      <div className="mt-2 border-t border-line pt-2">
        {userRole === "admin" &&
          onVerifyAll &&
          attentionSources.some((s) => s.enabled) && (
            <div className="mb-2 flex justify-end">
              <button
                type="button"
                className={cn("text-button")}
                disabled={verifyBusy}
                onClick={() => onVerifyAll()}
              >
                Verify CVE
              </button>
            </div>
          )}
        <SourceSectionAttention sources={attentionSources} />
        {catalog.map((s) => row(s))}
        {kev ? kevRow(kev) : null}
        {!catalog.length && !kev ? (
          <p className="text-sm text-muted">
            CVE catalog sources are not ready yet.
          </p>
        ) : null}
      </div>
    </details>
  );
}

export { KEV_BUSY_ID };