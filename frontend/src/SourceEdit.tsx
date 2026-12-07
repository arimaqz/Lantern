import { cn } from "./ui";
import { useEffect, useRef, useState } from "react";
import { api, type Source } from "./api";
export function SourceEdit({
  source,
  onClose,
  onSaved,
  onError,
}: {
  source: Source;
  onClose: () => void;
  onSaved: () => Promise<void>;
  onError: (e: unknown) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
    return () => dialog.current?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className={cn("surface modal edit-source")}
      aria-label="Edit source"
      onCancel={onClose}
    >
      <button
        className={cn("icon-button modal-close")}
        onClick={onClose}
        aria-label="Close source editor"
      >
        ×
      </button>
      <h2>Edit source</h2>
      {error && (
        <p role="alert" className={cn("failure")}>
          {error}
        </p>
      )}
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          setBusy(true);
          setError("");
          try {
            await api("/sources/" + source.id, {
              method: "PATCH",
              body: JSON.stringify({
                config_version: source.config_version,
                name: data.get("name"),
                interval_seconds: Number(data.get("interval")),
                archived: data.get("archive") === "on",
              }),
            });
            await onSaved();
            onClose();
          } catch (error) {
            setError(
              error instanceof Error ? error.message : "Could not save source.",
            );
            onError(error);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Source name
          <input
            dir="auto"
            name="name"
            defaultValue={source.name}
            required
            maxLength={100}
          />
        </label>
        <label>
          Refresh interval (seconds)
          <input
            dir="auto"
            type="number"
            name="interval"
            defaultValue={source.interval_seconds}
            min={300}
            max={604800}
            step={60}
            required
          />
          <small>Interval in seconds · 300–604800</small>
        </label>
        <p className={cn("subtle")}>{source.url}</p>
        <p className={cn("subtle")}>
          To remove this source from Sources, use <strong>Remove</strong> on the
          source row (type REMOVE to confirm). Collected reports stay in Lantern.
        </p>
        <button className={cn("button")} disabled={busy}>
          {busy ? "Saving…" : "Save changes"}
        </button>
      </form>
    </dialog>
  );
}
