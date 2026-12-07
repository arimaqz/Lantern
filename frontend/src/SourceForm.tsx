import { cn } from "./ui";
import { useState, useRef, useEffect } from "react";
import { api, type Job } from "./api";
import { sourceErrorMessage } from "./sourceErrors";
interface PreviewJob extends Job {
  result: null | {
    count: number;
    channel_title?: string;
    items: {
      title: string;
      original_url: string;
    }[];
  };
}
export function SourceForm({
  onAdded,
  onError,
  disabled,
  initialType = "rss",
}: {
  onAdded: () => Promise<void>;
  onError: (e: unknown) => void;
  disabled: boolean;
  initialType?: string;
}) {
  const [busy, setBusy] = useState(false),
    [preview, setPreview] = useState<string[]>([]),
    [status, setStatus] = useState("");
  const [sourceType, setSourceType] = useState(initialType);
  const operation = useRef<{
    cancelled: boolean;
    id?: string;
    preview: boolean;
  } | null>(null);
  useEffect(
    () => () => {
      const op = operation.current;
      if (op?.preview) {
        op.cancelled = true;
        if (op.id)
          void api("/jobs/" + op.id + "/cancel", { method: "POST" }).catch(
            () => {},
          );
      }
    },
    [],
  );
  async function cancel() {
    const op = operation.current;
    if (!op?.preview) return;
    op.cancelled = true;
    setStatus("Cancelling test…");
    if (!op.id) return; // The create response will cancel the newly created job.
    try {
      await api("/jobs/" + op.id + "/cancel", { method: "POST" });
      if (operation.current === op) {
        setStatus("Test cancelled. Source was not saved.");
        setBusy(false);
      }
    } catch (e) {
      onError(e);
      setStatus("Could not confirm cancellation. Try again.");
    }
  }
  return (
    <section className={cn("surface source-form")}>
      <div>
        <h2>Add an intelligence source</h2>
        <p className={cn("subtle")}>
          RSS and Atom feeds, YouTube channels, public Telegram channels, or X accounts.
          Credentials stay on the server.
        </p>
      </div>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget,
            data = new FormData(form),
            isPreview =
              ((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement)
                ?.value === "preview";
          setBusy(true);
          const op = {
            cancelled: false,
            preview: isPreview,
            id: undefined as string | undefined,
          };
          operation.current = op;
          setPreview([]);
          setStatus("");
          const body = JSON.stringify({
            adapter_type: sourceType,
            name: data.get("name"),
            url: data.get("url"),
            interval_seconds: Number(data.get("interval")),
          });
          try {
            if (isPreview) {
              const job = await api<PreviewJob>("/source-previews", {
                method: "POST",
                body,
              });
              op.id = job.id;
              if (op.cancelled) {
                await cancel();
                return;
              }
              setStatus("Testing source…");
              let completed = false;
              for (let attempt = 0; attempt < 45; attempt++) {
                await new Promise((r) => setTimeout(r, 1000));
                if (op.cancelled || operation.current !== op) return;
                const result = await api<PreviewJob>("/jobs/" + job.id);
                if (op.cancelled || operation.current !== op) return;
                if (result.status === "succeeded") {
                  setPreview(result.result?.items.map((i) => i.title) || []);
                  setStatus(
                    (result.result?.channel_title
                      ? `Channel: ${result.result.channel_title}. `
                      : "") +
                      `${result.result?.count || 0} entries found. Preview did not save articles.`,
                  );
                  completed = true;
                  break;
                }
                if (
                  result.status === "failed" ||
                  result.status === "cancelled"
                ) {
                  setStatus(
                    "Preview failed: " +
                      sourceErrorMessage(result.safe_error_code),
                  );
                  completed = true;
                  break;
                }
              }
              if (!completed)
                setStatus(
                  "Preview is still queued or retrying. Check worker availability.",
                );
            } else {
              await api("/sources", { method: "POST", body });
              form.reset();
              await onAdded();
            }
          } catch (error) {
            if (!op.cancelled) onError(error);
          } finally {
            if (operation.current === op) setBusy(false);
          }
        }}
      >
        <label>
          Source type
          <select
            aria-label="Source type"
            value={sourceType}
            disabled={busy || disabled}
            onChange={(e) => setSourceType(e.target.value)}
          >
            <option value="rss">RSS / Atom</option>
            <option value="youtube">YouTube channel</option>
            <option value="telegram">Telegram · public channel</option>
            <option value="x">X / Twitter</option>
          </select>
        </label>
        <label>
          Source name
          <input
            dir="auto"
            name="name"
            placeholder="e.g. Security advisories"
            required
            maxLength={100}
            disabled={busy || disabled}
          />
        </label>
        <label className={cn("url-field")}>
          {sourceType === "rss"
            ? "Feed URL"
            : sourceType === "youtube"
              ? "YouTube channel"
              : sourceType === "telegram"
                ? "Public Telegram channel"
                : "X account"}
          <input
            dir="auto"
            name="url"
            placeholder={
              sourceType === "rss"
                ? "https://example.org/feed.xml"
                : sourceType === "youtube"
                  ? "https://www.youtube.com/channel/UC…"
                  : sourceType === "telegram"
                    ? "@onhex_ir"
                    : "@BleepinComputer"
            }
            type={sourceType === "rss" || sourceType === "youtube" ? "url" : "text"}
            required
            maxLength={2048}
            disabled={busy || disabled}
          />
        </label>
        <label>
          Refresh interval
          <select name="interval" defaultValue="900" disabled={busy || disabled}>
            <option value="300">5 minutes</option>
            <option value="900">15 minutes</option>
            <option value="3600">1 hour</option>
            <option value="86400">1 day</option>
          </select>
        </label>
        <button
          className={cn("button secondary")}
          name="action"
          value="preview"
          disabled={busy || disabled}
        >
          Test source
        </button>
        {busy && operation.current?.preview && (
          <button
            type="button"
            className={cn("button secondary cancel-test")}
            onClick={cancel}
          >
            Cancel test
          </button>
        )}
        <button
          className={cn("button")}
          name="action"
          value="add"
          disabled={busy || disabled}
        >
          {busy ? "Working…" : "＋ Add source"}
        </button>
      </form>
      {sourceType === "youtube" && (
        <p className={cn("subtle")}>
          Paste a channel URL (youtube.com/channel/UC…) or the videos.xml feed URL.
          @handle links are not supported in this release. Lantern imports
          recent uploads from the public feed (title and description when available).
          Playback uses YouTube in your browser.
        </p>
      )}
      {sourceType !== "rss" && sourceType !== "youtube" && (
        <p className={cn("subtle")}>
          {sourceType === "telegram"
            ? "Public channel text only. Use Private Telegram for private channels. Media downloads are not supported."
            : "Configure X authentication in Sources → X. You can enter auth_token in Lantern; browser sign-in remains manual."}
        </p>
      )}
      {status && (
        <div role="status" className={cn("preview-result")}>
          <p>{status}</p>
          <ul>
            {preview.map((title, i) => (
              <li key={i} dir="auto">
                {title}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
