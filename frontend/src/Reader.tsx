import { SourceOrigins } from "./Platform";
import { cn } from "./ui";
import { useEffect, useRef, useState } from "react";
import {
  api,
  safeLink,
  displayTime,
  type Detail,
  type FeedItem,
  type AiQueue,
  type Job,
  type Relationship,
} from "./api";
import { Icon, Bidi } from "./visuals";
import { Relationships } from "./Relationships";
import { aiQueueStatus, waitForJob } from "./DailySummary";
import { Dialog } from "./Dialog";
import { CollectionPicker } from "./CollectionPicker";
export function Reader({
  detail,
  posts,
  relations,
  enabled,
  onClose,
  onOpen,
  onChanged,
  onRelations,
  onError,
  onState,
  hideToolClose = false,
  timezone,
  aiQueue = null,
  onOpenJobs,
}: {
  detail: Detail;
  posts: FeedItem[];
  relations: Relationship[];
  enabled: boolean;
  onClose: () => void;
  onOpen: (id: string) => void;
  onChanged: () => Promise<void>;
  onRelations: () => Promise<void>;
  onError: (e: unknown) => void;
  onState: (key: "read" | "saved") => void;
  hideToolClose?: boolean;
  timezone?: string;
  aiQueue?: AiQueue | null;
  onOpenJobs?: () => void;
}) {
  const [tab, setTab] = useState("article"),
    [busy, setBusy] = useState(false),
    [progress, setProgress] = useState(""),
    [coverage, setCoverage] = useState<FeedItem[]>([]),
    [mobile, setMobile] = useState(window.innerWidth < 1024),
    [showCollection, setShowCollection] = useState(false),
    [savedNote, setSavedNote] = useState(() => detail.saved_note || "");
  const root = useRef<HTMLElement>(null);
  useEffect(() => {
    const resize = () => setMobile(window.innerWidth < 1024);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    root.current?.focus();
  }, [detail.id]);
  useEffect(() => {
    setSavedNote(detail.saved_note || "");
    setShowCollection(false);
  }, [detail.id, detail]);
  useEffect(() => {
    if (tab === "coverage")
      api<{
        items: FeedItem[];
      }>("/items?story=" + detail.id + "&limit=100")
        .then((r) => setCoverage(r.items))
        .catch(onError);
  }, [tab, detail.id, relations, onError]);
  async function summarize() {
    setTab("summary");
    setBusy(true);
    try {
      const job = await api<Job>(
        "/items/" +
          detail.id +
          "/summaries" +
          (detail.summary ? "?force=true" : ""),
        { method: "POST" },
      );
      const finished = await waitForJob(job, setProgress);
      await onChanged();
      setProgress(
        finished.result &&
          typeof finished.result === "object" &&
          "cached" in finished.result &&
          (finished.result as { cached?: boolean }).cached
          ? "Showing the saved summary for this article text (no new model run)."
          : "Summary saved.",
      );
    } catch (e) {
      onError(e);
      setProgress("Summary could not complete. You can retry.");
    } finally {
      setBusy(false);
    }
  }
  const summaryJob = aiQueue?.yours.find(
    (job) =>
      job.kind === "summary" &&
      job.item_id === detail.id &&
      ["queued", "running"].includes(job.status),
  );
  const summaryQueued = Boolean(summaryJob) && !busy;
  const showToolClose = !mobile && !hideToolClose;
  const isYoutube = detail.sources.some((s) => s.source_type === "youtube");
  const hasDescription = Boolean(detail.text?.trim());
  const originalUrl = detail.sources
    .map((s) => safeLink(s.original_url || ""))
    .find((url) => url);
  const content = (
    <>
      <div className={cn("reader-tools")}>
        <div>
          <button
            className={cn("icon-button")}
            aria-label={detail.saved ? "Unsave item" : "Save item"}
            aria-pressed={detail.saved}
            onClick={() => onState("saved")}
          >
            <Icon name="saved" />
          </button>
          {showToolClose && (
            <button
              className={cn("icon-button")}
              aria-label="Close reader"
              onClick={onClose}
            >
              <Icon name="close" />
            </button>
          )}
        </div>
      </div>
      <div className={cn("reader-content")}>
        <SourceOrigins
          sources={detail.sources}
          privatePost={detail.visibility === "private"}
        />
        <h2>
          <Bidi text={detail.title} block />
        </h2>
        <p className={cn("reader-meta")}>
          {detail.published_at
            ? "Published " + displayTime(detail.published_at, timezone)
            : "Publication date unavailable"}{" "}
          · Collected {displayTime(detail.first_seen_at, timezone)}
        </p>
        <div className={cn("reader-actions")}>
          {originalUrl ? (
            <a
              className={cn("button")}
              href={originalUrl}
              target="_blank"
              rel="noopener noreferrer"
            >
              <Icon name="external" />
              {isYoutube ? "Watch on YouTube" : "Open original"}
            </a>
          ) : (
            <span className={cn("subtle")}>Original URL unavailable</span>
          )}
          <button
            className={cn("button secondary")}
            onClick={() => onState("read")}
          >
            {detail.read ? "Mark unread" : "Mark read"}
          </button>
        </div>
        {detail.saved && (
          <label className="mt-3 grid gap-1 text-sm">
            <span>Saved note</span>
            <input
              value={savedNote}
              onChange={(e) => setSavedNote(e.target.value)}
              onBlur={async () => {
                const path =
                  detail.visibility === "private"
                    ? `/private-telegram/items/${detail.id}/state`
                    : `/items/${detail.id}/state`;
                try {
                  await api(path, {
                    method: "PATCH",
                    body: JSON.stringify({ note: savedNote }),
                  });
                } catch (e) {
                  onError(e);
                }
              }}
              placeholder="Optional note for this saved report"
              aria-label="Saved note"
            />
          </label>
        )}
        {detail.visibility !== "private" &&
          (showCollection ? (
            <CollectionPicker itemId={detail.id} onError={onError} />
          ) : (
            <button
              type="button"
              className={cn("button secondary mt-3")}
              onClick={() => setShowCollection(true)}
            >
              Add to collection
            </button>
          ))}
        <div
          className={cn("reader-tabs")}
          role="tablist"
          aria-label="Reader views"
        >
          {[
            ["article", "Article"],
            ["summary", "AI summary"],
            ["coverage", "Coverage"],
          ]
            .filter(
              ([id]) => detail.visibility !== "private" || id === "article",
            )
            .map(([id, label]) => (
              <button
                key={id}
                role="tab"
                id={"tab-" + id}
                aria-controls={"panel-" + id}
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                onKeyDown={(e) => {
                  if (["ArrowRight", "ArrowLeft"].includes(e.key)) {
                    const tabs =
                      detail.visibility === "private"
                        ? ["article"]
                        : ["article", "summary", "coverage"];
                    const next =
                      tabs[
                        (tabs.indexOf(tab) +
                          (e.key === "ArrowRight" ? 1 : tabs.length - 1)) %
                          tabs.length
                      ];
                    setTab(next);
                    document.getElementById("tab-" + next)?.focus();
                  }
                }}
              >
                {label}
              </button>
            ))}
        </div>
        <div
          role="tabpanel"
          id={"panel-" + tab}
          aria-labelledby={"tab-" + tab}
          tabIndex={0}
        >
          {tab === "article" && (
            <>
              {isYoutube && hasDescription && (
                <p className="mb-2 text-sm font-medium text-muted">
                  Video description
                </p>
              )}
              {isYoutube && !hasDescription && (
                <p className="mb-2 text-sm text-muted">
                  Only the video title is available from this feed. Open the video
                  on YouTube for full context.
                </p>
              )}
              <Bidi
                text={
                  detail.text ||
                  (isYoutube
                    ? "No description was provided in the feed."
                    : "This source provided no article text. Open the original report to read it.")
                }
                className={"source-text"}
                block
              />
            </>
          )}
          {tab === "summary" && (
            <>
              <div className={cn("reader-actions")}>
                <button
                  className={cn("button secondary")}
                  disabled={!enabled || busy || summaryQueued}
                  onClick={summarize}
                >
                  <Icon name="ai" />
                  {busy
                    ? "Summarizing…"
                    : summaryQueued
                      ? "Generating…"
                      : detail.summary
                        ? "Regenerate summary"
                        : "Summarize locally"}
                </button>
              </div>
              {summaryQueued && summaryJob && (
                <p role="status" aria-live="polite">
                  {aiQueueStatus(summaryJob, aiQueue?.depth ?? summaryJob.position)}
                  {onOpenJobs ? (
                    <>
                      {" "}
                      <button
                        type="button"
                        className={cn("text-button")}
                        onClick={onOpenJobs}
                      >
                        Open jobs
                      </button>
                    </>
                  ) : null}
                </p>
              )}
              {!enabled && (
                <p className={cn("subtle")}>
                  Select a local AI model in Settings to generate an article
                  summary.
                </p>
              )}
              {progress && <p role="status">{progress}</p>}
              {detail.summary && (
                <section className={cn("summary")}>
                  <div className={cn("eyebrow")}>
                    AI GENERATED{detail.summary.stale ? " · STALE" : ""}
                    {detail.summary.body.partial ? " · EXCERPTS" : ""}
                    {isYoutube && hasDescription
                      ? " · Based on the video description"
                      : isYoutube
                        ? " · Title only"
                        : ""}
                  </div>
                  <Bidi text={detail.summary.body.overview} block />
                  <ul>
                    {detail.summary.body.key_points.map((p, i) => (
                      <li key={i}>
                        <Bidi text={p} block />
                      </li>
                    ))}
                  </ul>
                  {detail.summary.body.uncertainties.map((p, i) => (
                    <p key={i}>
                      <Bidi text={"Uncertainty: " + p} block />
                    </p>
                  ))}
                  <small>
                    {detail.summary.model_id &&
                    detail.summary.model_id !== "none"
                      ? detail.summary.model_id + " · "
                      : ""}
                    {displayTime(detail.summary.generated_at, timezone)}
                  </small>
                  <details>
                    <summary>Original sources</summary>
                    {detail.summary.original_urls.map((url) => (
                      <a
                        key={url}
                        href={safeLink(url)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className={cn("source-link")}
                      >
                        <bdi dir="ltr">{url}</bdi>
                      </a>
                    ))}
                  </details>
                </section>
              )}
            </>
          )}
          {tab === "coverage" && (
            <>
              <h3>Reports in this story</h3>
              <p className={cn("subtle")}>
                Story membership is shared across pages. Up to 100 reports are
                shown here.
              </p>
              {coverage.map((item) => (
                <button
                  className={cn("coverage-report")}
                  key={item.id}
                  onClick={() => onOpen(item.id)}
                >
                  <Bidi text={item.title} block />
                  <small>
                    <Bidi text={item.sources.map((s) => s.name).join(" · ")} />
                  </small>
                </button>
              ))}
              <Relationships
                detail={detail}
                posts={posts}
                relations={relations}
                enabled={enabled}
                onChanged={onRelations}
                onOpen={onOpen}
                onError={onError}
              />
            </>
          )}
        </div>
        <footer className={cn("source-footer")}>
          <strong>Original sources</strong>
          {detail.sources.map((s) => (
            <a
              key={s.original_url}
              href={safeLink(s.original_url)}
              target="_blank"
              rel="noopener noreferrer"
            >
              <Bidi text={s.name} />
              <small>
                <bdi dir="ltr">{s.original_url}</bdi>
              </small>
            </a>
          ))}
        </footer>
      </div>
    </>
  );
  return mobile ? (
    <Dialog title="Item reader" className={"reader-mobile"} onClose={onClose}>
      <button type="button" className={cn("text-button")} onClick={onClose}>
        <Icon name="back" />
        Back to stream
      </button>
      {content}
    </Dialog>
  ) : (
    <aside
      ref={root}
      tabIndex={-1}
      className={cn("reader")}
      aria-label="Item reader"
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
      }}
    >
      {content}
    </aside>
  );
}
