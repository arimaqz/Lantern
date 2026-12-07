import { cn } from "./ui";
import { useEffect, useState } from "react";
import { api, displayTime } from "./api";
import { TimezoneSelect } from "./TimezoneSelect";
interface Schedule {
  id: string;
  frequency: string;
  timezone: string;
  hour: number;
  minute: number;
  enabled: boolean;
  next_due_at: string;
}
export function Schedules({
  onError,
  defaultTimezone,
}: {
  onError: (error: unknown) => void;
  defaultTimezone?: string;
}) {
  const [schedules, setSchedules] = useState<Schedule[]>([]),
    [busy, setBusy] = useState(false),
    [timezone, setTimezone] = useState(
      () =>
        defaultTimezone ||
        Intl.DateTimeFormat().resolvedOptions().timeZone,
    );
  const load = () => api<Schedule[]>("/briefing-schedules").then(setSchedules);
  useEffect(() => {
    load().catch(onError);
  }, []);
  return (
    <section className={cn("surface source-form")}>
      <h2>Scheduled digests</h2>
      <p className={cn("subtle")}>
        Daily, or weekly on Monday. Skipped local times move to the next valid
        minute; repeated times run once.
      </p>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const values = new FormData(e.currentTarget),
            [hour, minute] = String(values.get("time")).split(":").map(Number);
          setBusy(true);
          try {
            await api("/briefing-schedules", {
              method: "POST",
              body: JSON.stringify({
                frequency: values.get("frequency"),
                timezone: values.get("timezone"),
                hour,
                minute,
              }),
            });
            await load();
          } catch (error) {
            onError(error);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Frequency
          <select name="frequency">
            <option value="daily">Daily</option>
            <option value="weekly">Weekly · Monday</option>
          </select>
        </label>
        <label>
          Local time
          <input type="time" name="time" defaultValue="09:00" required />
        </label>
        <label>
          IANA timezone
          <TimezoneSelect
            name="timezone"
            required
            aria-label="Schedule timezone"
            value={timezone}
            onChange={setTimezone}
          />
        </label>
        <button className={cn("button")} disabled={busy}>
          ＋ Add schedule
        </button>
      </form>
      {schedules.map((s) => (
        <div className={cn("setting-row")} key={s.id}>
          <div>
            <strong>
              {s.frequency} at {String(s.hour).padStart(2, "0")}:
              {String(s.minute).padStart(2, "0")} · {s.timezone}
            </strong>
            <p>
              {s.enabled
                ? "Next run " + displayTime(s.next_due_at, s.timezone)
                : "Paused"}
            </p>
          </div>
          <button
            className={cn("button secondary")}
            onClick={async () => {
              try {
                await api("/briefing-schedules/" + s.id, {
                  method: "PATCH",
                  body: JSON.stringify({ enabled: !s.enabled }),
                });
                await load();
              } catch (error) {
                onError(error);
              }
            }}
          >
            {s.enabled ? "Pause schedule" : "Resume schedule"}
          </button>
        </div>
      ))}
    </section>
  );
}
