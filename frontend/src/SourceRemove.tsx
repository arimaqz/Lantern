import { cn } from "./ui";
import { useEffect, useRef, useState } from "react";
import { api, type Source } from "./api";

export function SourceRemove({
  source,
  onClose,
  onRemoved,
  onError,
}: {
  source: Source;
  onClose: () => void;
  onRemoved: () => Promise<void>;
  onError: (e: unknown) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null),
    [busy, setBusy] = useState(false),
    [confirm, setConfirm] = useState(""),
    [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
    return () => dialog.current?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className={cn("surface modal edit-source")}
      aria-label="Remove source"
      onCancel={onClose}
    >
      <button
        className={cn("icon-button modal-close")}
        onClick={onClose}
        aria-label="Close remove source dialog"
      >
        ×
      </button>
      <h2>Remove source</h2>
      <p className={cn("subtle")}>
        <strong>{source.name}</strong> will disappear from Sources and stop
        refreshing. Collected reports and provenance stay in Lantern.
      </p>
      {error && (
        <p role="alert" className={cn("failure")}>
          {error}
        </p>
      )}
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (confirm !== "REMOVE") {
            setError('Type REMOVE to confirm.');
            return;
          }
          setBusy(true);
          setError("");
          try {
            await api("/sources/" + source.id + "/remove", {
              method: "POST",
              body: JSON.stringify({
                config_version: source.config_version,
                confirm: "REMOVE",
              }),
            });
            await onRemoved();
            onClose();
          } catch (err) {
            setError(
              err instanceof Error ? err.message : "Could not remove source.",
            );
            onError(err);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Type REMOVE to confirm
          <input
            dir="auto"
            name="confirm"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            autoComplete="off"
            spellCheck={false}
            required
          />
        </label>
        <div className={cn("row-actions")}>
          <button
            type="button"
            className={cn("button secondary")}
            disabled={busy}
            onClick={onClose}
          >
            Cancel
          </button>
          <button className={cn("button")} disabled={busy || confirm !== "REMOVE"}>
            {busy ? "Removing…" : "Remove source"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
