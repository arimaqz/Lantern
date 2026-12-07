import { displayTime, type Source } from "./api";

export const CISA_KEV_FEED_URL =
  "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json";

export interface CveCatalogSourceSync {
  id: string;
  label: string;
  total_label: string;
  total: number;
  health: string;
  safe_error_code?: string | null;
  last_success_at?: string | null;
}

export interface CveCatalogSync {
  sources?: CveCatalogSourceSync[];
  total: number;
  checkpoint: Record<string, unknown>;
  kev?: {
    total: number;
    health: string;
    safe_error_code?: string | null;
    last_success_at?: string | null;
    checkpoint?: Record<string, unknown>;
  };
}

function formatIssue(code: string): string {
  return code.replace(/^upstream_/, "").replaceAll("_", " ");
}

export function formatCveCatalogSyncNote(
  sync: CveCatalogSync,
  timezone: string,
): { note: string; failed: boolean } {
  const sources =
    sync.sources && sync.sources.length > 0
      ? sync.sources
      : legacySources(sync);
  const counts = sources.map(
    (s) => `${s.total.toLocaleString()} ${s.total_label}`,
  );
  const parts = [...counts];
  let failed = false;
  for (const source of sources) {
    const err = source.safe_error_code?.trim();
    if (err) {
      failed = true;
      parts.push(`${source.label} issue: ${formatIssue(err)}`);
    } else if (source.last_success_at) {
      parts.push(
        `${source.label} synced ${displayTime(source.last_success_at, timezone)}`,
      );
    } else if (source.health !== "healthy") {
      parts.push(`${source.label} sync pending`);
    }
  }
  return { note: parts.join(" · "), failed };
}

/** Map catalog sync rows to Source-shaped rows for Sources → CVE section attention. */
export function catalogSyncAsSource(
  row: CveCatalogSourceSync,
  url: string,
): Source {
  return {
    id: "00000000-0000-4000-8000-00000000c155",
    name: row.label,
    url,
    enabled: true,
    archived: false,
    adapter_type: "kev",
    health: row.health,
    config_version: 1,
    interval_seconds: 3600,
    etag: null,
    last_modified: null,
    last_success_at: row.last_success_at ?? null,
    last_attempt_at: null,
    next_due_at: new Date(0).toISOString(),
    last_new_item_at: null,
    failure_count: 0,
    safe_error_code: row.safe_error_code ?? null,
    cve_mentions: false,
  };
}

export function cveCatalogSyncSources(sync: CveCatalogSync | null | undefined): CveCatalogSourceSync[] {
  if (!sync) return [];
  if (sync.sources && sync.sources.length > 0) return sync.sources;
  return legacySources(sync);
}

function legacySources(sync: CveCatalogSync): CveCatalogSourceSync[] {
  const ck = sync.checkpoint || {};
  const kev = sync.kev || { total: 0, health: "unverified" };
  return [
    {
      id: "nvd",
      label: "NVD",
      total_label: "NVD records",
      total: sync.total,
      health: "unverified",
      safe_error_code:
        typeof ck.last_error === "string" ? ck.last_error : null,
      last_success_at:
        typeof ck.last_success_at === "string" ? ck.last_success_at : null,
    },
    {
      id: "kev",
      label: "CISA KEV",
      total_label: "CISA KEV entries",
      total: kev.total,
      health: kev.health,
      safe_error_code: kev.safe_error_code,
      last_success_at:
        kev.last_success_at ??
        (typeof kev.checkpoint?.last_success_at === "string"
          ? kev.checkpoint.last_success_at
          : null),
    },
  ];
}