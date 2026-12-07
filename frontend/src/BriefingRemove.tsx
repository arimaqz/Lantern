import { Dialog } from "./Dialog";
import { cn } from "./ui";
import { useState } from "react";
import { api, type Briefing } from "./api";
import { Bidi } from "./visuals";

export function BriefingRemove({
  briefing,
  onClose,
  onRemoved,
  onError,
}: {
  briefing: Briefing;
  onClose: () => void;
  onRemoved: () => Promise<void>;
  onError: (e: unknown) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function remove() {
    setBusy(true);
    setError("");
    try {
      await api(`/briefings/${briefing.id}`, { method: "DELETE" });
      await onRemoved();
      onClose();
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Could not remove briefing.";
      setError(message);
      onError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog title="Remove briefing" onClose={onClose} error={error}>
      <p className={cn("subtle")}>
        <strong>
          <Bidi text={briefing.title} block />
        </strong>{" "}
        will be deleted from Lantern. Reports and sources it referenced stay
        intact. This cannot be undone.
      </p>
      <div className={cn("row-actions")}>
        <button
          type="button"
          className={cn("button secondary")}
          disabled={busy}
          onClick={onClose}
        >
          Cancel
        </button>
        <button
          type="button"
          className={cn("button")}
          disabled={busy}
          onClick={() => void remove()}
        >
          {busy ? "Removing…" : "Remove briefing"}
        </button>
      </div>
    </Dialog>
  );
}