import type { Provenance } from "./api";
import { Bidi, Icon } from "./visuals";
import { safeLink } from "./api";

export const platforms = [
  ["telegram", "Telegram"],
  ["x", "X"],
  ["rss", "RSS / Atom"],
  ["youtube", "YouTube"],
  ["other", "Other"],
] as const;

const coreAdapterTypes = new Set(["telegram", "x", "rss", "youtube"]);

export function sourcePlatformKind(adapterType: string): string {
  if (adapterType === "nvd") return "nvd";
  return coreAdapterTypes.has(adapterType) ? adapterType : "other";
}
const colors: Record<string, string> = {
  telegram: "bg-telegram-soft text-telegram ring-telegram/25",
  x: "bg-x-soft text-x ring-x/25",
  rss: "bg-rss-soft text-rss ring-rss/25",
  youtube: "bg-raised text-failure ring-failure/25",
  cve: "bg-raised text-accent ring-accent/30",
  kev: "bg-raised text-accent ring-accent/30",
  other: "bg-raised text-muted ring-line",
};
export function PlatformIcon({ kind }: { kind: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className="size-4 shrink-0"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {kind === "telegram" ? (
        <>
          <path d="m3 10 18-7-5 18-5-7-8-4Z" />
          <path d="m11 14 5-6" />
        </>
      ) : kind === "x" ? (
        <>
          <path d="M4 3h4l12 18h-4L4 3ZM20 3 4 21" />
        </>
      ) : kind === "rss" ? (
        <>
          <circle cx="5" cy="19" r="1" fill="currentColor" />
          <path d="M4 11a9 9 0 0 1 9 9M4 4a16 16 0 0 1 16 16" />
        </>
      ) : kind === "youtube" ? (
        <>
          <rect
            x="2"
            y="5"
            width="20"
            height="14"
            rx="3.5"
            ry="3.5"
          />
          <path
            d="M10 9.2v5.6l5.8-2.8L10 9.2z"
            fill="currentColor"
            stroke="none"
          />
        </>
      ) : kind === "cve" || kind === "nvd" || kind === "kev" ? (
        <>
          <path d="M12 3 4 7v6c0 5 3.5 7.5 8 9 4.5-1.5 8-4 8-9V7l-8-4Z" />
          <path d="m9 12 2 2 4-4" />
        </>
      ) : (
        <>
          <circle cx="12" cy="12" r="8" />
          <path d="M4 12h16M12 4c5 5 5 11 0 16-5-5-5-11 0-16Z" />
        </>
      )}
    </svg>
  );
}
export function PlatformBadge({ kind }: { kind: string }) {
  const label =
    kind === "kev"
      ? "CISA KEV"
      : kind === "youtube"
        ? "YouTube"
      : kind === "cve" || kind === "nvd"
        ? "CVE catalog"
        : platforms.find((p) => p[0] === kind)?.[1] || "Other";
  return (
    <span
      className={
        "platform-badge inline-flex min-h-7 items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium ring-1 ring-inset " +
        (colors[kind] || colors.other)
      }
      data-platform={kind}
    >
      <PlatformIcon kind={kind} />
      {label}
    </span>
  );
}
export function SourceOrigins({
  sources,
  privatePost = false,
}: {
  sources: Provenance[];
  privatePost?: boolean;
}) {
  return (
    <div className="source-origins flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1">
      {sources.map((source, i) => (
        <div
          className="flex min-w-0 max-w-full items-center gap-2"
          key={source.original_url + ":" + i}
        >
          <PlatformBadge kind={source.source_type} />
          <div className="min-w-0">
            <a
              className="block max-w-full text-[13px] font-semibold text-ink underline-offset-4 hover:text-accent hover:underline"
              href={safeLink(source.original_url)}
              target="_blank"
              rel="noopener noreferrer"
            >
              <Bidi text={source.name} />
              <span className="sr-only"> · Open original source</span>
            </a>
          </div>
        </div>
      ))}
      {privatePost && (
        <span className="private-badge ms-auto inline-flex items-center gap-1.5 rounded-md border border-line bg-raised px-2 py-1 text-xs font-semibold text-ink">
          <Icon name="private" />
          Private · Only you
        </span>
      )}
    </div>
  );
}
export function PlatformFilters({
  value,
  onChange,
  showOther = true,
}: {
  value: string;
  onChange: (value: string) => void;
  showOther?: boolean;
}) {
  const choices = [
    ["", "All platforms"] as const,
    ...platforms.filter(
      ([kind]) => kind !== "other" || showOther || value === "other",
    ),
  ];
  return (
    <div
      role="group"
      aria-label="Platform filters"
      className="mb-3 flex flex-wrap gap-1.5 border-b border-line pb-3"
    >
      {choices.map(([kind, label]) => (
        <button
          key={kind}
          aria-pressed={value === kind}
          onClick={() => onChange(kind)}
          className={
            "inline-flex min-h-8 items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs pointer-coarse:min-h-11 font-semibold " +
            (value === kind
              ? "border-accent bg-nav-active text-accent"
              : "border-line text-muted hover:bg-raised hover:text-ink")
          }
        >
          {kind && <PlatformIcon kind={kind} />} {label}
        </button>
      ))}
    </div>
  );
}
