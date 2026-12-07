import { expect, test } from "vitest";
import { groupFeed, sourceLabel } from "./stories";
import type { FeedItem, Relationship } from "./api";
const items = ["a", "b", "c"].map((id) => ({
  id,
  visibility: "public",
  title: id,
  sources: [],
  excerpt: "",
  first_seen_at: "",
  published_at: null,
  story_size: 1,
  story_source_count: 1,
  read: false,
  saved: false,
})) as FeedItem[];
function relation(
  a: string,
  b: string,
  relationship: Relationship["relationship"],
): Relationship {
  return {
    id: a + b,
    left_id: a,
    right_id: b,
    left_title: a,
    right_title: b,
    relationship,
    confidence: 0.98,
    method: "fixture",
    model_id: "fixture",
    manual: false,
  };
}
test("groups matching reports while keeping every original item", () => {
  const groups = groupFeed(items, [relation("a", "b", "same_event")]);
  expect(groups.map((g) => g.map((i) => i.id))).toEqual([["a", "b"], ["c"]]);
  expect(groups.flat()).toHaveLength(3);
});
test("related subjects and transitive matches do not bridge different events", () => {
  expect(
    groupFeed(items, [
      relation("a", "b", "same_event"),
      relation("b", "c", "same_event"),
      relation("a", "c", "different"),
    ]).map((g) => g.length),
  ).toEqual([2, 1]);
  expect(groupFeed(items, [relation("a", "b", "related")])).toHaveLength(3);
});
test("source badges use readable platform names", () => {
  expect(["rss", "telegram", "x", "unknown"].map(sourceLabel)).toEqual([
    "RSS",
    "Telegram",
    "X",
    "Other",
  ]);
});
