import { useMemo } from "react";
import { listTimezones, timezoneGroups } from "./timezones";

export function TimezoneSelect({
  value,
  onChange,
  name,
  id,
  required,
  "aria-label": ariaLabel,
}: {
  value: string;
  onChange: (timezone: string) => void;
  name?: string;
  id?: string;
  required?: boolean;
  "aria-label"?: string;
}) {
  const known = useMemo(() => new Set(listTimezones()), []);
  const groups = useMemo(() => timezoneGroups(), []);
  const custom = value && !known.has(value);

  return (
    <select
      id={id}
      name={name}
      required={required}
      aria-label={ariaLabel}
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      {custom && <option value={value}>{value}</option>}
      {groups.map(([group, zones]) => (
        <optgroup key={group} label={group}>
          {zones.map((zone) => (
            <option key={zone} value={zone}>
              {(zone.includes("/") ? zone.slice(zone.indexOf("/") + 1) : zone).replaceAll(
                "_",
                " ",
              )}
            </option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}
