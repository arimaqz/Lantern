import type { Source } from "./api";
import { cn } from "./ui";
import { summarizeSectionAttention } from "./sourceAttention";

export function SourceSectionAttention({
  sources,
  compact = false,
  className,
}: {
  sources: Source[];
  /** When true, only the summary line (for collapsed section headers). */
  compact?: boolean;
  className?: string;
}) {
  const { count, hints } = summarizeSectionAttention(sources);
  if (!count) return null;

  if (compact) {
    return (
      <span
        className={
          "inline-flex items-center rounded-md border border-failure/35 bg-failure/10 px-2 py-0.5 text-xs font-semibold text-failure " +
          (className || "")
        }
      >
        {count} need attention
      </span>
    );
  }

  return (
    <div
      className={
        cn("mb-2 rounded-lg border border-failure/35 bg-raised px-3 py-2") +
        " " +
        (className || "")
      }
      role="status"
      aria-label={`${count} sources in this section need attention`}
    >
      <p className="m-0 text-xs font-semibold text-failure">
        {count} {count === 1 ? "source needs" : "sources need"} attention
      </p>
      <ul className="m-0 mt-1.5 list-disc space-y-1 ps-4 text-xs leading-snug text-muted">
        {hints.map((hint) => (
          <li key={hint}>{hint}</li>
        ))}
      </ul>
    </div>
  );
}
