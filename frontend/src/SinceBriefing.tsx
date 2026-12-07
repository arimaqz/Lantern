import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  displayCalendarDate,
  displayTime,
  safeLink,
  utcQueryInstant,
} from "./api";
import { cn } from "./ui";
import { Bidi } from "./visuals";

type Row = {
  item_id?: string;
  story_size?: number;
  title: string;
  at: string;
  urls?: string[];
  cve_id?: string;
  kev_date_added?: string;
  kind?: "new_story" | "story_coverage" | "revision" | "kev_added";
};

type SincePayload = {
  label: string;
  has_completed_briefing?: boolean;
  cutoff: string;
  as_of: string;
  partial?: boolean;
  counts: {
    new_stories: number;
    updates: number;
    kev_additions: number;
    new_stories_total?: number;
    updates_total?: number;
    kev_total?: number;
    fresh_stories?: number;
    fresh_stories_total?: number;
    coverage_stories?: number;
    coverage_stories_total?: number;
  };
  new_stories: Row[];
  updates: Row[];
  kev_additions: Row[];
};

function sinceQuery(limit: number, cutoff: string, asOf: string) {
  const p = new URLSearchParams({
    limit: String(limit),
    cutoff: utcQueryInstant(cutoff),
    as_of: utcQueryInstant(asOf),
  });
  return "/overview/since-briefing?" + p.toString();
}

function StoryRows({
  rows,
  timezone,
  onOpenItem,
}: {
  rows: Row[];
  timezone: string;
  onOpenItem: (id: string) => void;
}) {
  return (
    <ul className="grid gap-2 text-sm">
      {rows.map((row) => (
        <li key={row.item_id}>
          <button
            type="button"
            className="text-accent"
            onClick={() => row.item_id && onOpenItem(row.item_id)}
          >
            <Bidi text={row.title} />
          </button>
          {row.story_size && row.story_size > 1 ? (
            <span className="text-muted"> · {row.story_size} reports in story</span>
          ) : null}{" "}
          <span className="text-muted">arrived {displayTime(row.at, timezone)}</span>
          {row.urls?.[0] && safeLink(row.urls[0]) && (
            <>
              {" "}
              <a
                className="text-accent"
                href={safeLink(row.urls[0])}
                target="_blank"
                rel="noopener noreferrer"
              >
                Source
              </a>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

export function SinceBriefing({
  timezone,
  onOpenItem,
  onOpenCve,
  onBrowseAll,
  briefingAnchor = "",
}: {
  timezone: string;
  onOpenItem: (id: string) => void;
  onOpenCve: (id: string) => void;
  onBrowseAll?: (cutoff: string, asOf: string) => void;
  /** Changes when briefings refresh (e.g. after today's summary is saved). */
  briefingAnchor?: string;
}) {
  const [data, setData] = useState<SincePayload | null>(null);
  const [expanded, setExpanded] = useState<SincePayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [expanding, setExpanding] = useState(false);
  const [expandError, setExpandError] = useState("");
  const [error, setError] = useState("");
  const loadedOnce = useRef(false);

  const load = useCallback(async (showLoading: boolean) => {
    if (showLoading) setLoading(true);
    setError("");
    try {
      setData(await api<SincePayload>("/overview/since-briefing?limit=5"));
      setExpanded(null);
      setExpandError("");
    } catch {
      setData(null);
      setError("Could not load changes since your last briefing.");
    } finally {
      if (showLoading) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(!loadedOnce.current);
    loadedOnce.current = true;
  }, [load, briefingAnchor]);

  const show = expanded || data;

  if (loading) return null;

  if (error) {
    return (
      <p className={cn("failure text-sm")} role="alert">
        {error}{" "}
        <button
          type="button"
          className={cn("text-button")}
          onClick={() => void load(true)}
        >
          Retry
        </button>
      </p>
    );
  }

  if (!show) return null;

  const total =
    show.counts.new_stories + show.counts.updates + show.counts.kev_additions;
  if (!show.has_completed_briefing || !total) return null;
  const freshRows = show.new_stories.filter((r) => r.kind !== "story_coverage");
  const coverageRows = show.new_stories.filter((r) => r.kind === "story_coverage");
  const freshVisible = show.counts.fresh_stories ?? freshRows.length;
  const coverageVisible = show.counts.coverage_stories ?? coverageRows.length;
  const freshTotal = show.counts.fresh_stories_total ?? freshRows.length;
  const coverageTotal = show.counts.coverage_stories_total ?? coverageRows.length;
  const summaryLead = expanded ? "Full list" : "Preview";

  return (
    <section className={cn("surface")} aria-label="Since your last briefing">
      <div className={cn("section-heading")}>
        <div>
          <h2>Since your last briefing</h2>
          <small>
            {show.label} · fixed through {displayTime(show.as_of, timezone)}
            {show.partial
              ? expanded
                ? " · capped at 100"
                : " · capped preview"
              : ""}
          </small>
        </div>
      </div>
      <p className="mb-2 text-sm text-muted">
        {summaryLead}: {freshVisible}
        {freshTotal > freshVisible ? ` of ${freshTotal}` : ""} new stor
        {freshTotal === 1 ? "y" : "ies"}
        {coverageTotal > 0
          ? ` · ${coverageVisible}${coverageTotal > coverageVisible ? ` of ${coverageTotal}` : ""} new coverage in existing stories`
          : ""}
        · {show.counts.updates} revision
        {show.counts.updates_total != null && show.counts.updates_total > show.counts.updates
          ? ` of ${show.counts.updates_total}`
          : ""}
        · {show.counts.kev_additions} KEV
        {show.counts.kev_total != null && show.counts.kev_total > show.counts.kev_additions
          ? ` of ${show.counts.kev_total}`
          : ""}
      </p>
      {freshRows.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm font-medium">New stories</h3>
          <StoryRows rows={freshRows} timezone={timezone} onOpenItem={onOpenItem} />
        </div>
      )}
      {coverageRows.length > 0 && (
        <div className={freshRows.length ? "mt-3" : ""}>
          <h3 className="mb-1 text-sm font-medium">New coverage in existing stories</h3>
          <StoryRows rows={coverageRows} timezone={timezone} onOpenItem={onOpenItem} />
        </div>
      )}
      {show.updates.length > 0 && (
        <div className="mt-3">
          <h3 className="mb-1 text-sm font-medium">Revisions</h3>
          <ul className="grid gap-2 text-sm">
            {show.updates.map((row) => (
              <li key={"u-" + row.item_id}>
                <button
                  type="button"
                  className="text-accent"
                  onClick={() => row.item_id && onOpenItem(row.item_id)}
                >
                  <Bidi text={row.title} />
                </button>{" "}
                <span className="text-muted">revised {displayTime(row.at, timezone)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {show.kev_additions.length > 0 && (
        <div className="mt-3">
          <h3 className="mb-1 text-sm font-medium">KEV additions</h3>
          <ul className="grid gap-2 text-sm">
            {show.kev_additions.map((row) => (
              <li key={row.cve_id}>
                <button
                  type="button"
                  className="font-mono text-accent"
                  onClick={() => row.cve_id && onOpenCve(row.cve_id)}
                >
                  {row.cve_id}
                </button>{" "}
                <span className="text-muted">
                  added to KEV {row.kev_date_added && displayCalendarDate(row.kev_date_added)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {(show.partial || onBrowseAll || expanded) && (
        <div className="mt-2 flex flex-wrap gap-2">
          {show.partial && !expanded && (
            <button
              type="button"
              className={cn("text-button")}
              disabled={expanding}
              onClick={async () => {
                setExpanding(true);
                setExpandError("");
                try {
                  if (!data) return;
                  setExpanded(
                    await api<SincePayload>(
                      sinceQuery(100, data.cutoff, data.as_of),
                    ),
                  );
                } catch {
                  setExpandError("Could not load the full list for this window.");
                } finally {
                  setExpanding(false);
                }
              }}
            >
              {expanding ? "Loading full list…" : "Show full list in this section"}
            </button>
          )}
          {expanded && data && (
            <button
              type="button"
              className={cn("text-button")}
              onClick={() => {
                setExpanded(null);
                setExpandError("");
              }}
            >
              Show preview
            </button>
          )}
          {onBrowseAll && (
            <button
              type="button"
              className={cn("text-button")}
              onClick={() => onBrowseAll(show.cutoff, show.as_of)}
            >
              Browse by collection time in feed
            </button>
          )}
        </div>
      )}
      {expandError && (
        <p className={cn("failure text-sm mt-1")} role="alert">
          {expandError}
        </p>
      )}
    </section>
  );
}