/** Browser preference keys for Lantern. */

export const PREF_THEME = "lantern-theme";
export const PREF_COLUMNS = "lantern-columns";
export const PREF_GROUP_STORIES = "lantern-group-stories";

export function readPref(key: string): string | null {
  return localStorage.getItem(key);
}

export function writePref(key: string, value: string): void {
  localStorage.setItem(key, value);
}