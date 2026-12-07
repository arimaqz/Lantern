import { cn } from "./ui";
import type { ReactNode } from "react";
export function LanternMark() {
  return (
    <svg viewBox="0 0 32 36" fill="none" aria-hidden="true">
      <circle cx="16" cy="4" r="2.5" stroke="currentColor" strokeWidth="2" />
      <path d="M6 13 16 6l10 7H6Z" fill="currentColor" />
      <path
        d="M8 16v14m16-14v14M6 33h20M2 19l3 2m-3 7 3-2m25-7-3 2m3 7-3-2"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <path
        d="m16 17 2.2 5.5L22 25l-3.8 2.5L16 32l-2.2-4.5L10 25l3.8-2.5L16 17Z"
        fill="currentColor"
      />
    </svg>
  );
}
const paths: Record<string, ReactNode> = {
  overview: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" />
      <rect x="14" y="14" width="7" height="7" rx="1" />
    </>
  ),
  feed: (
    <>
      <path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h5" />
    </>
  ),
  saved: <path d="M6 3h12v18l-6-4-6 4V3Z" />,
  cves: (
    <>
      <path d="M12 3 4 7v6c0 5 3.5 7.5 8 9 4.5-1.5 8-4 8-9V7l-8-4Z" />
      <path d="m9 12 2 2 4-4" />
    </>
  ),
  briefings: (
    <>
      <path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h7M9 16h7" />
    </>
  ),
  sources: (
    <>
      <circle cx="6" cy="6" r="3" />
      <circle cx="18" cy="12" r="3" />
      <circle cx="6" cy="18" r="3" />
      <path d="m9 7 6 4m-6 6 6-4" />
    </>
  ),
  settings: (
    <>
      <path d="m12 3 2 3 4-1 1 4 3 3-3 3-1 4-4-1-2 3-2-3-4 1-1-4-3-3 3-3 1-4 4 1 2-3Z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  private: (
    <>
      <rect x="5" y="10" width="14" height="11" rx="2" />
      <path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2" />
    </>
  ),
  search: (
    <>
      <circle cx="10" cy="10" r="6" />
      <path d="m15 15 6 6" />
    </>
  ),
  close: <path d="m6 6 12 12M18 6 6 18" />,
  external: (
    <>
      <path d="M14 3h7v7m0-7L10 14M10 5H4v15h15v-6" />
    </>
  ),
  refresh: (
    <>
      <path d="M20 7V3l-3 3a8 8 0 1 0 3 10M20 3h-5" />
    </>
  ),
  plus: <path d="M12 4v16M4 12h16" />,
  back: <path d="m13 4-8 8 8 8M5 12h16" />,
  chevron: <path d="m7 10 5 5 5-5" />,
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2" />
    </>
  ),
  moon: <path d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z" />,
  ai: (
    <>
      <path d="m12 2 3 7 7 3-7 3-3 7-3-7-7-3 7-3 3-7Z" />
    </>
  ),
  user: (
    <>
      <circle cx="12" cy="8" r="4" />
      <path d="M4 22v-3a8 8 0 0 1 16 0v3" />
    </>
  ),
  people: (
    <>
      <circle cx="8" cy="8" r="3" />
      <circle cx="16" cy="8" r="3" />
      <path d="M2 20v-2a5 5 0 0 1 5-5h2m3 0h2a5 5 0 0 1 5 5v2" />
    </>
  ),
};
export function Icon({ name }: { name: string }) {
  return (
    <svg
      className={cn("icon")}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name] || paths.feed}
    </svg>
  );
}
function span(start: number, end: number): string {
  return String.fromCharCode(start) + "-" + String.fromCharCode(end);
}

const hidden = new RegExp(
  "[" +
    span(0x00, 0x08) +
    span(0x0b, 0x0c) +
    span(0x0e, 0x1f) +
    span(0x7f, 0x9f) +
    String.fromCharCode(0x200b) +
    span(0x202a, 0x202e) +
    String.fromCharCode(0x2060) +
    span(0x2066, 0x2069) +
    String.fromCharCode(0xfeff) +
    "]",
  "g",
);

/** Drop controls that can hide or reorder text. Persian ZWNJ and ZWJ stay. */
export function visibleCopy(text: string): string {
  hidden.lastIndex = 0;
  return text.replace(hidden, "");
}

export function direction(text: string): "rtl" | "ltr" {
  text = visibleCopy(text);
  const prose = text.replace(/https?:\/\/[^\s]+|CVE-\d{4}-\d{4,}|`[^`]+`/g, "");
  const arabic = (prose.match(/[\u0600-\u06ff]/g) || []).length;
  const latin = (prose.match(/[A-Za-z]/g) || []).length;
  const first = prose.match(/[A-Za-z\u0600-\u06ff]/)?.[0] || "";
  return arabic >= 2 && (/^[\u0600-\u06ff]/.test(first) || arabic * 4 >= latin)
    ? "rtl"
    : "ltr";
}
export function Bidi({
  text,
  className = "",
  block = false,
}: {
  text: string;
  className?: string;
  block?: boolean;
}) {
  text = visibleCopy(text);
  const children = text
    .split(
      /(https?:\/\/[^\s]+|CVE-\d{4}-\d{4,}|`[^`]+`|[a-fA-F0-9]{32,64}|[A-Za-z][A-Za-z0-9]*(?:[ ._-][A-Za-z0-9]+)*|\d+(?:[/:.,-]\d+)*)/g,
    )
    .map((part, i) =>
      /^(https?:\/\/|CVE-|`|[A-Za-z0-9])/.test(part) ? (
        <bdi
          dir="ltr"
          key={i}
          className={
            /^(CVE-|`)|^[a-fA-F0-9]{32,64}$/.test(part) ? "font-mono" : undefined
          }
        >
          {part}
        </bdi>
      ) : (
        part
      ),
    );
  return block ? (
    <div className={cn("bidi " + className)} dir={direction(text)}>
      {children}
    </div>
  ) : (
    <span className={cn("bidi " + className)} dir={direction(text)}>
      {children}
    </span>
  );
}
