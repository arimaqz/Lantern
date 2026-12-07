export const themes = {
  dark: {
    label: "Graphite & Cobalt",
    mode: "dark",
    color: "#111318",
    pair: "light",
  },
  light: {
    label: "Glacier Light",
    mode: "light",
    color: "#eff4f8",
    pair: "dark",
  },
  obsidian: {
    label: "Obsidian & Amber",
    mode: "dark",
    color: "#141414",
    pair: "parchment",
  },
  parchment: {
    label: "Parchment & Amber",
    mode: "light",
    color: "#f4efe4",
    pair: "obsidian",
  },
  carbon: {
    label: "Carbon & Ice",
    mode: "dark",
    color: "#121416",
    pair: "snow",
  },
  snow: {
    label: "Snow & Ice",
    mode: "light",
    color: "#f3f6f6",
    pair: "carbon",
  },
  pine: {
    label: "Pine & Copper",
    mode: "dark",
    color: "#121614",
    pair: "sage",
  },
  sage: {
    label: "Sage & Copper",
    mode: "light",
    color: "#eef2ec",
    pair: "pine",
  },
  slate: {
    label: "Slate & Jade",
    mode: "dark",
    color: "#14171c",
    pair: "fog",
  },
  fog: {
    label: "Fog & Jade",
    mode: "light",
    color: "#f2f4f1",
    pair: "slate",
  },
  dusk: {
    label: "Dusk & Rose",
    mode: "dark",
    color: "#16141c",
    pair: "mist",
  },
  mist: {
    label: "Mist & Rose",
    mode: "light",
    color: "#f6f3f5",
    pair: "dusk",
  },
} as const;

export type ThemeId = keyof typeof themes;

export const themeGroups: { label: string; options: ThemeId[] }[] = [
  { label: "Default", options: ["dark", "light"] },
  { label: "Obsidian", options: ["obsidian", "parchment"] },
  { label: "Carbon", options: ["carbon", "snow"] },
  { label: "Pine", options: ["pine", "sage"] },
  { label: "Slate", options: ["slate", "fog"] },
  { label: "Dusk", options: ["dusk", "mist"] },
];

export function isTheme(value: string | null | undefined): value is ThemeId {
  return typeof value === "string" && Object.hasOwn(themes, value);
}
