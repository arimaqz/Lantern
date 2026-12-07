import type { FeedItem, Relationship } from "./api";

export function groupFeed(
  items: FeedItem[],
  relationships: Relationship[],
): FeedItem[][] {
  const matches = new Set(
    relationships
      .filter((r) => r.relationship === "same_event")
      .map((r) => [r.left_id, r.right_id].sort().join(":")),
  );
  const groups: FeedItem[][] = [];
  for (const item of items) {
    // Require agreement with every visible member, so a chain of loose matches
    // cannot bridge separate events or override an explicit keep-separate decision.
    const group = groups.find((g) =>
      g.every((member) => matches.has([member.id, item.id].sort().join(":"))),
    );
    if (group) group.push(item);
    else groups.push([item]);
  }
  return groups;
}

export function sourceLabel(kind: string): string {
  return (
    (
      {
        rss: "RSS",
        telegram: "Telegram",
        x: "X",
        youtube: "YouTube",
        nvd: "NVD catalog",
        kev: "CISA KEV",
        other: "Other",
      } as Record<
        string,
        string
      >
    )[kind] || "Other"
  );
}
