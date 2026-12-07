import { expect, test } from "vitest";
import { recentJobDismissible } from "./jobsUi";

test("finished jobs can be cleared unless the API marks them permanent", () => {
  expect(recentJobDismissible(undefined)).toBe(true);
  expect(recentJobDismissible(true)).toBe(true);
  expect(recentJobDismissible(false)).toBe(false);
});