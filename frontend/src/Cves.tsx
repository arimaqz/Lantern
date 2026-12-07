import { useCallback, useEffect, useRef, useState } from "react";
import { api, displayCalendarDate, displayTime, safeLink } from "./api";
import { formatCveCatalogSyncNote, type CveCatalogSync } from "./cveCatalogSync";
import { cn } from "./ui";
import { Bidi, Icon } from "./visuals";

export interface CveNewsMention {
  item_id: string;
  title: string;
  original_url: string;
  published_at: string | null;
}

export interface CveRow {
  cve_id: string;
  title: string | null;
  published_at: string | null;
  modified_at: string | null;
  summary: string;
  severity: "critical" | "high" | "medium" | "low" | "unknown";
  cvss_score: number | null;
  cvss_version: string | null;
  nvd_url: string | null;
  nvd_present?: boolean;
  known_exploited: boolean;
  kev_date_added: string | null;
  kev_due_date: string | null;
  kev_required_action: string | null;
  kev_ransomware_use: "known" | "unknown" | null;
  kev_source_url: string | null;
  in_news: boolean;
  cited_in_summary: boolean;
  news_titles: string[];
  news_mentions: CveNewsMention[];
}

const severityLevels = [
  ["critical", "Critical"],
  ["high", "High"],
  ["medium", "Medium"],
  ["low", "Low"],
  ["unknown", "Unknown"],
] as const;

type SeverityLevel = (typeof severityLevels)[number][0];

const periods = [
  ["30d", "30 days"],
  ["7d", "7 days"],
  ["today", "Today"],
  ["all", "All retained"],
] as const;

const sortModes = [
  ["published", "NVD publication"],
  ["kev_added", "Recently added to KEV"],
] as const;

const kevFilters = [
  ["", "Any KEV status"],
  ["yes", "Known exploited"],
  ["no", "Not on KEV list"],
] as const;

const newsFilters = [
  ["", "Any mention"],
  ["yes", "In the news"],
  ["no", "Not in the news"],
] as const;

type SeverityKey = "critical" | "high" | "medium" | "low" | "unknown" | "";

function severityBadge(level: SeverityKey): string {
  const base =
    "rounded-md border px-2 py-0.5 text-xs font-semibold uppercase ring-1 ring-inset ";
  const map: Record<Exclude<SeverityKey, "">, string> = {
    critical:
      base +
      "border-cve-critical/35 bg-cve-critical-soft text-cve-critical ring-cve-critical/25",
    high: base + "border-cve-high/40 bg-cve-high-soft text-cve-high ring-cve-high/30",
    medium:
      base + "border-cve-medium/40 bg-cve-medium-soft text-cve-medium ring-cve-medium/25",
    low: base + "border-cve-low/40 bg-cve-low-soft text-cve-low ring-cve-low/25",
    unknown:
      base + "border-cve-unknown/30 bg-cve-unknown-soft text-cve-unknown ring-cve-unknown/20",
  };
  return level && level in map ? map[level as keyof typeof map] : map.unknown;
}

function summaryRemainder(title: string | null, summary: string): string {
  const body = summary.replace(/\s+/g, " ").trim();
  const heading = (title ?? "").replace(/\s+/g, " ").trim();
  if (!heading) return body;
  const left = body.toLowerCase();
  const right = heading.toLowerCase();
  let index = 0;
  const limit = Math.min(left.length, right.length);
  while (index < limit && left[index] === right[index]) index += 1;
  if (index < 48) return body;
  const boundary = body.lastIndexOf(" ", index);
  const rest = body
    .slice(boundary >= 24 ? boundary : index)
    .replace(/^[\s.:;—-]+/, "")
    .trim();
  if (rest.length < 24 || right.includes(rest.toLowerCase())) return "";
  return rest;
}

function severityChipActive(level: SeverityKey): string {
  return severityBadge(level).replace("text-xs", "text-xs pointer-coarse:min-h-11");
}

function readCveFilters(initialPeriod?: string) {
  const p = new URLSearchParams(location.search);
  return {
    q: p.get("cve_q") || "",
    severities: p.getAll("cve_severity") as SeverityLevel[],
    period: p.get("cve_period") || initialPeriod || "30d",
    inNews: p.get("cve_in_news") || "",
    knownExploited: p.get("cve_kev") || "",
    sort: p.get("cve_sort") || "published",
  };
}

export function Cves({
  timezone,
  initialPeriod,
  initialSort,
  onOpenCve,
  onOpenReport,
  onError,
}: {
  timezone: string;
  initialPeriod?: string;
  initialSort?: string;
  onOpenCve?: (cveId: string) => void;
  onOpenReport?: (itemId: string) => void;
  onError?: (e: unknown) => void;
}) {
  const initial = readCveFilters(initialPeriod);
  const [q, setQ] = useState(initial.q);
  const [severities, setSeverities] = useState<SeverityLevel[]>(
    initial.severities,
  );
  const [period, setPeriod] = useState(initial.period);
  const [inNews, setInNews] = useState(initial.inNews);
  const [knownExploited, setKnownExploited] = useState(initial.knownExploited);
  const [sort, setSort] = useState(initial.sort);
  const [rows, setRows] = useState<CveRow[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [syncNote, setSyncNote] = useState("");
  const [syncFailed, setSyncFailed] = useState(false);
  const request = useRef(0);

  const load = useCallback(
    async (cursor?: string) => {
      const id = ++request.current;
      if (!cursor) setRows([]);
      setLoading(true);
      const p = new URLSearchParams({
        q,
        period,
        timezone,
        in_news: inNews,
        known_exploited: knownExploited,
        sort,
        limit: "40",
      });
      for (const level of severities) p.append("severity", level);
      if (cursor) p.set("cursor", cursor);
      try {
        setSyncFailed(false);
        const data = await api<{
          items: CveRow[];
          next_cursor: string | null;
          total: number;
          sync: CveCatalogSync;
          exact_cve_available: string | null;
        }>("/cves?" + p);
        if (id !== request.current) return;
        setRows((old) => {
          const merged = cursor ? [...old, ...data.items] : data.items;
          const seen = new Set<string>();
          return merged.filter((row) => {
            if (seen.has(row.cve_id)) return false;
            seen.add(row.cve_id);
            return true;
          });
        });
        setNext(data.next_cursor);
        setTotal(data.total);
        const status = formatCveCatalogSyncNote(data.sync, timezone);
        setSyncFailed(status.failed);
        setSyncNote(status.note);
        setExactCve(data.exact_cve_available);
      } catch (e) {
        if (id === request.current) {
          setSyncNote("");
          onError?.(e);
        }
      } finally {
        if (id === request.current) setLoading(false);
      }
    },
    [q, severities, period, timezone, inNews, knownExploited, sort, onError],
  );

  useEffect(() => {
    if (initialPeriod) setPeriod(initialPeriod);
  }, [initialPeriod]);
  useEffect(() => {
    if (initialSort === "kev_added" || initialSort === "published") setSort(initialSort);
  }, [initialSort]);
  const [exactCve, setExactCve] = useState<string | null>(null);

  useEffect(() => {
    const p = new URLSearchParams(location.search);
    p.set("view", "cves");
    if (q) p.set("cve_q", q);
    else p.delete("cve_q");
    p.delete("cve_severity");
    severities.forEach((level) => p.append("cve_severity", level));
    if (period && period !== "30d") p.set("cve_period", period);
    else if (period) p.set("cve_period", period);
    if (inNews) p.set("cve_in_news", inNews);
    else p.delete("cve_in_news");
    if (knownExploited) p.set("cve_kev", knownExploited);
    else p.delete("cve_kev");
    if (sort !== "published") p.set("cve_sort", sort);
    else p.delete("cve_sort");
    history.replaceState(null, "", "?" + p.toString());
  }, [q, severities, period, inNews, knownExploited, sort]);

  useEffect(() => {
    const t = setTimeout(() => load(), 200);
    return () => clearTimeout(t);
  }, [load]);

  const chip =
    "inline-flex min-h-8 items-center rounded-md border px-2.5 py-1.5 text-xs font-semibold pointer-coarse:min-h-11 ";
  const chipOn = "border-accent bg-nav-active text-accent";
  const chipOff = "border-line text-muted hover:bg-raised hover:text-ink";

  return (
    <section className={cn("feed-panel")} aria-label="Published CVEs">
      <div className={cn("feed-toolbar")}>
        <label className={cn("search-box")}>
          <Icon name="search" />
          <span className="sr-only">Search CVEs</span>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="CVE ID or keywords"
            aria-label="Search CVEs"
          />
        </label>
      </div>
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Severity">
        <button
          type="button"
          className={chip + (severities.length === 0 ? chipOn : chipOff)}
          aria-pressed={severities.length === 0}
          onClick={() => setSeverities([])}
        >
          All
        </button>
        {severityLevels.map(([id, label]) => {
          const on = severities.includes(id);
          return (
            <button
              key={id}
              type="button"
              className={chip + (on ? severityChipActive(id as SeverityKey) : chipOff)}
              aria-pressed={on}
              onClick={() =>
                setSeverities((prev) =>
                  prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id],
                )
              }
            >
              {label}
            </button>
          );
        })}
      </div>
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Catalog sort">
        {sortModes.map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={chip + (sort === id ? chipOn : chipOff)}
            aria-pressed={sort === id}
            onClick={() => setSort(id)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="mb-3 flex flex-wrap items-center gap-1.5 border-b border-line pb-3">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Publication window">
          {periods.map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={chip + (period === id ? chipOn : chipOff)}
              aria-pressed={period === id}
              onClick={() => setPeriod(id)}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="mx-1 hidden h-4 w-px bg-line sm:block" aria-hidden="true" />
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="CISA KEV">
          {kevFilters.map(([id, label]) => (
            <button
              key={id || "any-kev"}
              type="button"
              className={chip + (knownExploited === id ? chipOn : chipOff)}
              aria-pressed={knownExploited === id}
              onClick={() => setKnownExploited(id)}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="mx-1 hidden h-4 w-px bg-line sm:block" aria-hidden="true" />
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="News mention">
          {newsFilters.map(([id, label]) => (
            <button
              key={id || "any"}
              type="button"
              className={chip + (inNews === id ? chipOn : chipOff)}
              aria-pressed={inNews === id}
              onClick={() => setInNews(id)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      {syncNote && (
        <p
          className={
            "mb-2 text-xs " + (syncFailed ? cn("failure") : "text-muted")
          }
        >
          {syncNote}
        </p>
      )}
      {exactCve && (
        <p className="mb-2 text-sm text-muted">
          <strong className="text-ink">{exactCve}</strong> is in the catalog but
          hidden by filters.{" "}
          {onOpenCve && (
            <button
              type="button"
              className="text-accent underline"
              onClick={() => onOpenCve(exactCve)}
            >
              Open CVE detail
            </button>
          )}
        </p>
      )}
      {!(loading && !rows.length) && (
        <p className="mb-2 text-xs text-muted">
          {total.toLocaleString()} match{total === 1 ? "" : "es"}
        </p>
      )}
      <div className={cn("cve-results")}>
        <ul className="grid">
          {rows.map((row) => (
            <li key={row.cve_id} className={cn("feed-card flat")}>
              <CveBody
                row={row}
                timezone={timezone}
                onOpenReport={onOpenReport}
                onOpenCve={onOpenCve}
              />
            </li>
          ))}
        </ul>
        {loading && !rows.length && (
          <p className={cn("empty")} aria-busy="true">
            Loading CVEs…
          </p>
        )}
        {!rows.length && !loading && (
          <p className={cn("empty")}>
            {syncFailed
              ? "CVE sync failed. Inspect the NVD catalog source or try again later."
              : q || severities.length || inNews
                ? "No CVEs match these filters."
                : total === 0
                  ? "No CVEs in the catalog yet. NVD sync may still be running."
                  : "No CVEs match this window."}
          </p>
        )}
        {next && (
          <button
            className={cn("button secondary load-more")}
            disabled={loading}
            onClick={() => load(next)}
          >
            Load more
          </button>
        )}
      </div>
    </section>
  );
}

/** Compact CVE row for overview; omits briefing/news cross-links. */
export function CveOverviewRow({
  row,
  timezone,
  onOpenCve,
}: {
  row: CveRow;
  timezone: string;
  onOpenCve?: (cveId: string) => void;
}) {
  return (
    <CveBody row={row} timezone={timezone} overview onOpenCve={onOpenCve} />
  );
}

function CveBody({
  row,
  timezone,
  onOpenReport,
  onOpenCve,
  overview = false,
}: {
  row: CveRow;
  timezone: string;
  onOpenReport?: (itemId: string) => void;
  onOpenCve?: (cveId: string) => void;
  overview?: boolean;
}) {
  const mentions = row.news_mentions ?? [];
  const inIntelNews = !overview && mentions.length > 0;
  const bodyClass = overview
    ? "flex min-w-0 flex-col gap-2"
    : cn("cve-card-body");
  return (
    <div className={bodyClass}>
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        {onOpenCve ? (
          <button
            type="button"
            className="shrink-0 font-mono text-sm font-medium text-accent"
            onClick={() => onOpenCve(row.cve_id)}
          >
            {row.cve_id}
          </button>
        ) : (
          <a
            href={safeLink(row.nvd_url || row.kev_source_url || "")}
            target="_blank"
            rel="noreferrer"
            className="shrink-0 font-mono text-sm font-medium text-accent no-underline hover:underline"
          >
            {row.cve_id}
          </a>
        )}
        <span className={severityBadge(row.severity)}>
          {row.severity}
          {row.cvss_score != null ? " · " + row.cvss_score : ""}
          {!row.nvd_present ? " · no NVD record" : ""}
        </span>
        {row.known_exploited && (
          <span className="rounded-md border border-failure/40 bg-failure/10 px-2 py-0.5 text-xs font-semibold text-failure">
            Known exploited
          </span>
        )}
        {row.published_at && (
          <time className="text-xs text-muted" dateTime={row.published_at}>
            Published {displayTime(row.published_at, timezone)}
          </time>
        )}
        {row.kev_date_added && (
          <time className="text-xs text-muted" dateTime={row.kev_date_added}>
            Added to KEV {displayCalendarDate(row.kev_date_added)}
          </time>
        )}
        {inIntelNews && (
          <span className="rounded-md border border-accent bg-raised px-2 py-0.5 text-xs font-semibold text-accent">
            In the news
          </span>
        )}
      </div>
      {row.title && (
        <Bidi
          className="line-clamp-1 text-sm font-semibold leading-snug text-ink"
          text={row.title}
        />
      )}
      {row.known_exploited && row.kev_required_action && !overview && (
        <p className="text-xs text-muted">
          CISA required action: <Bidi text={row.kev_required_action} />
          {row.kev_due_date ? (
            <>
              {" "}
              · Agency due date{" "}
              <time dateTime={row.kev_due_date}>{row.kev_due_date}</time>
            </>
          ) : null}
        </p>
      )}
      {summaryRemainder(row.title, row.summary).length > 24 && (
        <Bidi
          className={overview ? cn("excerpt") : cn("excerpt-one")}
          text={
            overview
              ? summaryRemainder(row.title, row.summary).slice(0, 220)
              : summaryRemainder(row.title, row.summary)
          }
        />
      )}
      {!overview && (inIntelNews || row.cited_in_summary) && (
        <div className="mt-2 border-s-2 border-accent ps-2">
          {row.cited_in_summary && !inIntelNews && (
            <p className="mb-1 text-xs font-semibold text-accent">Cited in AI summary</p>
          )}
          {inIntelNews && (
            <>
              <p className="mb-1 text-xs font-semibold text-muted">Mentioned in</p>
              <ul className="m-0 list-none space-y-1.5 p-0">
                {mentions.slice(0, 5).map((ref) => (
                  <li key={ref.item_id || ref.title} className="text-xs leading-snug">
                    {ref.item_id && onOpenReport ? (
                      <button
                        type="button"
                        className="inline max-w-full text-left font-semibold text-accent no-underline hover:underline"
                        onClick={() => onOpenReport(ref.item_id)}
                      >
                        <Bidi text={ref.title} />
                      </button>
                    ) : (
                      <Bidi className="font-semibold text-ink" text={ref.title} />
                    )}
                    {ref.published_at && (
                      <time className="ms-1 text-muted" dateTime={ref.published_at}>
                        · {displayTime(ref.published_at, timezone)}
                      </time>
                    )}
                    {ref.original_url && (
                      <a
                        href={safeLink(ref.original_url)}
                        target="_blank"
                        rel="noreferrer"
                        className="ms-1.5 inline-flex align-middle text-muted no-underline hover:text-accent"
                        aria-label={"Original article: " + ref.title}
                        title="Open original article"
                      >
                        ↗
                      </a>
                    )}
                  </li>
                ))}
              </ul>
              {mentions.length > 5 && (
                <p className="mt-1 text-xs text-muted">
                  +{mentions.length - 5} more reports mention this CVE
                </p>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
