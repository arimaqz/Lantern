import { cn } from "./ui";

export function SourceVerifyingNote({ active }: { active: boolean }) {
  if (!active) return null;
  return (
    <small className="text-muted" role="status" aria-live="polite">
      Verifying…
    </small>
  );
}

export function SourceVerifyButton({
  active,
  enabled,
  onClick,
}: {
  active: boolean;
  enabled: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className={cn(active ? "text-button text-muted" : "text-button quiet")}
      disabled={!enabled || active}
      aria-busy={active}
      onClick={onClick}
    >
      {active ? "Verifying" : "Verify"}
    </button>
  );
}