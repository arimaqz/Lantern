import { isTheme, themeGroups, themes, type ThemeId } from "./themes";

export function ThemeSelect({
  value,
  onChange,
  label,
}: {
  value: string;
  onChange: (theme: ThemeId) => void;
  label: string;
}) {
  return (
    <select
      aria-label={label}
      value={isTheme(value) ? value : "dark"}
      onChange={(event) => {
        if (isTheme(event.target.value)) onChange(event.target.value);
      }}
    >
      {themeGroups.map((group) => (
        <optgroup key={group.label} label={group.label}>
          {group.options.map((id) => (
            <option key={id} value={id}>
              {themes[id].label}
            </option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}
