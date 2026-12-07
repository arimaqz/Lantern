import type { components } from "./generated/api";
import type { ThemeId } from "./themes";
export type Source = components["schemas"]["SourceResult"];
export type Provenance = components["schemas"]["Provenance"];
export type FeedItem = components["schemas"]["FeedItem"];
export type Detail = components["schemas"]["ItemDetail"];
export type Stats = components["schemas"]["Dashboard"];
export interface Briefing {
  id: string;
  title: string;
  window_start: string;
  window_end: string;
  created_at: string;
  body: {
    kind: string;
    partial: boolean;
    coverage: string;
    points?: {
      text: string;
      citation_ids?: string[];
      evidence_ids?: string[];
      source?: "title" | "model" | "catalog";
    }[];
    model_id?: string;
    provider?: string;
    timezone?: string;
    items: {
      citation: string;
      evidence_id?: string;
      kind?: "report" | "cve";
      item_id?: string;
      cve_id?: string;
      title: string;
      excerpt: string;
      urls: string[];
      publisher_names?: string[];
    }[];
  };
}
export interface AiQueueJob {
  id: string;
  kind: string;
  label: string;
  status: string;
  position: number;
  ahead: number;
  item_id?: string;
}
export interface AiQueue {
  depth: number;
  yours: AiQueueJob[];
}
export interface Job {
  id: string;
  status: string;
  safe_error_code: string | null;
  result?: {
    comparisons?: number;
    briefing_id?: string;
    count?: number;
    sample_count?: number;
    verified?: boolean;
    items?: { title: string; original_url: string }[];
  } | null;
}
export interface Relationship {
  id: string;
  left_id: string;
  right_id: string;
  left_title: string;
  right_title: string;
  relationship: "same_event" | "related" | "different" | "uncertain";
  confidence: number;
  method: string;
  model_id: string;
  manual: boolean;
}
export interface PromptSetting {
  key: "summary" | "daily" | "relationship";
  label: string;
  description: string;
  body: string;
  default_body: string;
  customized: boolean;
}
export interface StoryConfig {
  mode: "llm" | "decision";
  decision_model: "multilingual";
  automatic: boolean;
}
export interface Profile {
  display_name: string;
  timezone: string;
  window_timezone: string;
  theme: ThemeId;
  density: "comfortable" | "compact";
  columns: number;
  group_stories: boolean;
}
export interface User {
  id: string;
  username: string;
  role: string;
  disabled?: boolean;
  local_only?: boolean;
  profile?: Profile;
}
export interface AI {
  enabled: boolean;
  provider: string;
  model: string;
  verification: string;
  connection?: string;
  generation_status?: string | null;
}

export function csrf(): string {
  return (
    document.cookie
      .split("; ")
      .find(
        (v) => v.startsWith("lantern_csrf="),
      )
      ?.split("=")
      .slice(1)
      .join("=") ?? ""
  );
}
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch("/api/v1" + path, {
    ...options,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrf(),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const value = await response
      .json()
      .catch(() => ({ message: "Service unavailable" }));
    throw new ApiError(value.message ?? "Request failed", response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
export async function downloadExport(
  path: string,
  body: unknown,
  filenameFallback: string,
): Promise<void> {
  const response = await fetch("/api/v1" + path, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrf(),
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const value = await response
      .json()
      .catch(() => ({ message: "Export failed" }));
    throw new Error(value.message ?? "Export failed");
  }
  const blob = await response.blob();
  const match =
    response.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/);
  const filename = match?.[1] ?? filenameFallback;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
export async function uploadImport<T>(
  path: string,
  form: FormData,
): Promise<T> {
  const response = await fetch("/api/v1" + path, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "X-CSRF-Token": csrf(),
    },
    body: form,
  });
  if (!response.ok) {
    const value = await response
      .json()
      .catch(() => ({ message: "Import failed" }));
    throw new Error(value.message ?? "Import failed");
  }
  return response.json() as Promise<T>;
}
export function safeLink(value: string): string | undefined {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) &&
      !url.username &&
      !url.password
      ? url.href
      : undefined;
  } catch {
    return undefined;
  }
}
/** UTC Zulu form for API query params (avoids '+' turning into space in URLs). */
export function utcQueryInstant(value: string): string {
  const ms = Date.parse(value);
  if (Number.isNaN(ms)) return value;
  return new Date(ms).toISOString();
}

export function displayCalendarDate(value: string | null): string {
  if (!value) return "Unknown date";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (match) {
    const parts = match.slice(1).map(Number) as [number, number, number];
    const parsed = new Date(parts[0], parts[1] - 1, parts[2]);
    return new Intl.DateTimeFormat(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    }).format(parsed);
  }
  return displayTime(value);
}

export function displayTime(
  value: string | null,
  timeZone?: string,
): string {
  if (!value) return "Unknown date";
  const options: Intl.DateTimeFormatOptions = {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  };
  if (timeZone) {
    try {
      new Intl.DateTimeFormat("en", { timeZone }).format();
      options.timeZone = timeZone;
    } catch {
      /* use browser zone */
    }
  }
  return new Intl.DateTimeFormat(undefined, options).format(new Date(value));
}
