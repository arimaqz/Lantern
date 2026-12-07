import { cn } from "./ui";
import { Bidi } from "./visuals";
import { useState } from "react";
import {
  api,
  type Detail,
  type Job,
  type Relationship,
  type FeedItem,
} from "./api";
import { waitForJob } from "./DailySummary";
export function Relationships({
  detail,
  relations,
  enabled,
  posts,
  onChanged,
  onOpen,
  onError,
}: {
  detail: Detail;
  relations: Relationship[];
  enabled: boolean;
  posts: FeedItem[];
  onChanged: () => Promise<void>;
  onOpen: (id: string) => void;
  onError: (e: unknown) => void;
}) {
  const [busy, setBusy] = useState(false),
    [status, setStatus] = useState("");
  const [target, setTarget] = useState("");
  const relevant = relations.filter(
    (r) => r.left_id === detail.id || r.right_id === detail.id,
  );
  async function correct(
    r: Relationship,
    relationship: Relationship["relationship"],
  ) {
    try {
      await api("/relationships", {
        method: "POST",
        body: JSON.stringify({
          left_id: r.left_id,
          right_id: r.right_id,
          relationship,
        }),
      });
      await onChanged();
    } catch (e) {
      onError(e);
    }
  }
  const groupable = posts.filter((p) => p.id !== detail.id);
  return (
    <section className={cn("relationship-list")}>
      <h3>Story relationships</h3>
      {groupable.length > 0 && (
        <>
          <p className={cn("subtle text-sm")}>
            Only reports loaded in this list. Other reports in the current story stay
            where they are.
          </p>
          <label>
            Move into a loaded report’s story
            <select
              aria-label="Move into loaded report story"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
            >
              <option value="">Choose a report</option>
              {groupable.map((p) => (
                <option key={p.id} value={p.id} dir="auto">
                  {p.title}
                </option>
              ))}
            </select>
          </label>
          <button
            className={cn("text-button")}
            disabled={!target}
            onClick={async () => {
              try {
                await api("/story-corrections/merge", {
                  method: "POST",
                  body: JSON.stringify({
                    item_id: detail.id,
                    anchor_item_id: target,
                  }),
                });
                await onChanged();
                const dest = groupable.find((p) => p.id === target);
                setStatus(
                  dest
                    ? `Moved into story with “${dest.title.slice(0, 60)}”.`
                    : "Story grouping updated for you.",
                );
                setTarget("");
              } catch (e) {
                onError(e);
              }
            }}
          >
            Move this report into the selected story
          </button>
        </>
      )}
      <button
        type="button"
        className={cn("text-button")}
        onClick={async () => {
          try {
            await api("/story-corrections/solo", {
              method: "POST",
              body: JSON.stringify({ item_id: detail.id }),
            });
            await onChanged();
            setStatus("Removed from grouped story for you.");
          } catch (e) {
            onError(e);
          }
        }}
      >
        Remove from this story
      </button>
      <button
        type="button"
        className={cn("text-button")}
        onClick={async () => {
          try {
            await api("/story-corrections/" + detail.id, { method: "DELETE" });
            await onChanged();
            setStatus("Automatic grouping restored for this report.");
          } catch (e) {
            onError(e);
          }
        }}
      >
        Undo this report’s move
      </button>
      <button
        className={cn("button secondary")}
        disabled={!enabled || busy}
        onClick={async () => {
          setBusy(true);
          try {
            const job = await api<Job>(
              "/items/" + detail.id + "/relationships",
              { method: "POST" },
            );
            await waitForJob(job, setStatus);
            await onChanged();
            setStatus("Candidate reports checked.");
          } catch (e) {
            onError(e);
            setStatus("Classification did not complete.");
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "Classifying…" : "Check related reports"}
      </button>
      {status && (
        <p role="status" className={cn("subtle")}>
          {status}
        </p>
      )}
      {!relevant.length && (
        <p className={cn("subtle")}>
          No classifications yet. Checks up to three reports collected within
          seven days.
        </p>
      )}
      {relevant.map((r) => (
        <div className={cn("relationship-card")} key={r.id}>
          <span className={cn("tag")}>
            {r.relationship.replaceAll("_", " ")} ·{" "}
            {r.manual ? "your correction" : "model suggestion"}
          </span>
          <button
            onClick={() =>
              onOpen(r.left_id === detail.id ? r.right_id : r.left_id)
            }
          >
            <Bidi
              text={r.left_id === detail.id ? r.right_title : r.left_title}
            />{" "}
            ↗
          </button>
          {!r.manual && (
            <small>
              {r.method} · {r.model_id} · reported score{" "}
              {Math.round(r.confidence * 100)}%
            </small>
          )}
          <div className={cn("row-actions")}>
            <button
              className={cn("text-button")}
              onClick={() => correct(r, "same_event")}
            >
              Group together
            </button>
            <button
              className={cn("text-button")}
              onClick={() => correct(r, "related")}
            >
              Related only
            </button>
            <button
              className={cn("text-button")}
              onClick={() => correct(r, "different")}
            >
              Keep separate
            </button>
          </div>
        </div>
      ))}
    </section>
  );
}
