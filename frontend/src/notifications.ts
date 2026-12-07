/** Client-side activity messages (completions and status), similar to the jobs panel. */

import { useCallback, useEffect, useState } from "react";

export type AppNotification = {
  id: string;
  message: string;
  created_at: string;
};

const STORAGE_KEY = "lantern.notifications";
export const NOTIFICATION_WINDOW_MS = 24 * 60 * 60 * 1000;
const MAX_ITEMS = 100;

function parseStored(raw: string | null): AppNotification[] {
  if (!raw) return [];
  try {
    const value = JSON.parse(raw) as unknown;
    if (!Array.isArray(value)) return [];
    return value
      .filter(
        (row): row is AppNotification =>
          typeof row === "object" &&
          row !== null &&
          typeof (row as AppNotification).id === "string" &&
          typeof (row as AppNotification).message === "string" &&
          typeof (row as AppNotification).created_at === "string",
      )
      .map((row) => ({
        id: row.id,
        message: row.message,
        created_at: row.created_at,
      }));
  } catch {
    return [];
  }
}

export function pruneNotifications(
  items: AppNotification[],
  now = Date.now(),
): AppNotification[] {
  const cutoff = now - NOTIFICATION_WINDOW_MS;
  return items
    .filter((row) => Date.parse(row.created_at) >= cutoff)
    .slice(0, MAX_ITEMS);
}

export function loadNotifications(): AppNotification[] {
  return pruneNotifications(parseStored(sessionStorage.getItem(STORAGE_KEY)));
}

function saveNotifications(items: AppNotification[]) {
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(items));
}

function newId(): string {
  return crypto.randomUUID();
}

export function appendNotification(
  items: AppNotification[],
  message: string,
): AppNotification[] {
  const trimmed = message.trim();
  if (!trimmed) return items;
  const row: AppNotification = {
    id: newId(),
    message: trimmed,
    created_at: new Date().toISOString(),
  };
  return pruneNotifications([row, ...items]);
}

export function useNotifications() {
  const [items, setItems] = useState<AppNotification[]>(() => loadNotifications());

  useEffect(() => {
    saveNotifications(items);
  }, [items]);

  const push = useCallback((message: string) => {
    setItems((prev) => appendNotification(prev, message));
  }, []);

  const dismiss = useCallback((id: string) => {
    setItems((prev) => prev.filter((row) => row.id !== id));
  }, []);

  const clearAll = useCallback(() => {
    setItems([]);
  }, []);

  return { items, push, dismiss, clearAll };
}