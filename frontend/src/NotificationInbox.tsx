import { displayTime } from "./api";
import { cn } from "./ui";
import type { AppNotification } from "./notifications";

export function NotificationInbox({
  items,
  timezone,
  onDismiss,
  onClearAll,
}: {
  items: AppNotification[];
  timezone: string;
  onDismiss: (id: string) => void;
  onClearAll: () => void;
}) {
  return (
    <div className="grid gap-4">
      {items.length === 0 ? (
        <p className="text-sm text-muted" role="status">
          No recent activity in the last 24 hours.
        </p>
      ) : (
        <div>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium">Recent (24h)</h3>
            <button type="button" className={cn("text-button")} onClick={onClearAll}>
              Clear all
            </button>
          </div>
          <ul className="grid gap-2 text-sm">
            {items.map((row) => (
              <li
                key={row.id}
                className="flex flex-wrap items-start justify-between gap-2 rounded border border-line px-3 py-2"
              >
                <div>
                  <span>{row.message}</span>
                  <span className="mt-1 block text-xs text-muted sm:mt-0 sm:inline sm:ms-2">
                    {displayTime(row.created_at, timezone)}
                  </span>
                </div>
                <button
                  type="button"
                  className={cn("button secondary")}
                  onClick={() => onDismiss(row.id)}
                >
                  Clear
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}