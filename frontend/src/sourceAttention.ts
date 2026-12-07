import type { Source } from "./api";
import { sourceErrorMessage } from "./sourceErrors";

/** Matches dashboard `failed_sources`: enabled sources that are not healthy or still unverified. */
export function sourceNeedsAttention(source: Source): boolean {
  return (
    source.enabled &&
    source.health !== "healthy" &&
    source.health !== "unverified"
  );
}

function isRsshubInfrastructureCode(code: string | null | undefined): boolean {
  if (!code) return false;
  return (
    code === "dependency_unavailable" ||
    code.startsWith("rsshub_") ||
    code === "invalid_rsshub_endpoint"
  );
}

function issueLabel(source: Source): string {
  if (source.safe_error_code) {
    return sourceErrorMessage(source.safe_error_code, source.adapter_type);
  }
  return source.health.replaceAll("_", " ");
}

/** Short operator hints for a platform section (Telegram, RSS, etc.). */
export function summarizeSectionAttention(sources: Source[]): {
  count: number;
  hints: string[];
} {
  const bad = sources.filter(sourceNeedsAttention);
  if (!bad.length) return { count: 0, hints: [] };

  const hints: string[] = [];
  const social = bad.filter(
    (s) =>
      (s.adapter_type === "telegram" || s.adapter_type === "x") &&
      isRsshubInfrastructureCode(s.safe_error_code),
  );
  if (social.length) {
    const code =
      social.find((s) => s.safe_error_code === "rsshub_unreachable")
        ?.safe_error_code || social[0].safe_error_code;
    const base = sourceErrorMessage(code, social[0].adapter_type);
    hints.push(
      social.length > 1
        ? `${base} (${social.length} sources in this section)`
        : base,
    );
  }

  const remaining = bad.filter((s) => !social.includes(s));
  const byMessage = new Map<string, number>();
  for (const source of remaining) {
    const label = issueLabel(source);
    byMessage.set(label, (byMessage.get(label) || 0) + 1);
  }
  const sorted = [...byMessage.entries()].sort((a, b) => b[1] - a[1]);
  for (const [label, n] of sorted.slice(0, 3)) {
    hints.push(n > 1 ? `${label} (${n} sources)` : label);
  }
  if (sorted.length > 3) {
    hints.push(
      `Plus ${sorted.length - 3} other issue types — review individual sources below.`,
    );
  }

  return { count: bad.length, hints };
}
