/** IANA timezone ids for workspace and schedule selectors. */

const FALLBACK_TIMEZONES = [
  "UTC",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "America/Toronto",
  "America/Sao_Paulo",
  "Europe/London",
  "Europe/Berlin",
  "Europe/Paris",
  "Europe/Moscow",
  "Asia/Dubai",
  "Asia/Tehran",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
] as const;

export function listTimezones(): string[] {
  try {
    return [...Intl.supportedValuesOf("timeZone")].sort((a, b) =>
      a.localeCompare(b),
    );
  } catch {
    return [...FALLBACK_TIMEZONES];
  }
}

export function timezoneGroups(): [string, string[]][] {
  const map = new Map<string, string[]>();
  for (const zone of listTimezones()) {
    const group = zone.includes("/") ? zone.split("/")[0] : "Other";
    const bucket = map.get(group) ?? [];
    bucket.push(zone);
    map.set(group, bucket);
  }
  return [...map.entries()].sort(([a], [b]) => a.localeCompare(b));
}

export function isValidTimezone(value: string): boolean {
  if (!value.trim()) return false;
  try {
    new Intl.DateTimeFormat("en", { timeZone: value }).format();
    return true;
  } catch {
    return false;
  }
}
