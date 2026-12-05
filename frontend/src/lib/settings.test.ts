import { expect, it } from "vitest";
import {
  isWebAddress,
  labelOf,
  lastCheck,
  SOURCE_TYPE_LABELS,
  splitNames,
} from "./settings";

it("labels known values and keeps unknown ones", () => {
  expect(labelOf(SOURCE_TYPE_LABELS, "bulletin")).toBe("Bulletin");
  expect(labelOf(SOURCE_TYPE_LABELS, "other")).toBe("other");
  expect(labelOf(SOURCE_TYPE_LABELS, null)).toBe("—");
});

it("says when a source was never checked", () => {
  expect(lastCheck(null)).toBe("Never");
  expect(lastCheck("2026-11-30T10:00:00Z")).toBe("30 Nov 2026");
});

it("splits names by line only", () => {
  expect(splitNames(" Alpha \r\n\n1,2-beta\n  ")).toEqual([
    "Alpha",
    "1,2-beta",
  ]);
  expect(splitNames("")).toEqual([]);
});

it("links only web addresses", () => {
  expect(isWebAddress("https://journal.example.test")).toBe(true);
  expect(isWebAddress("javascript:alert(1)")).toBe(false);
});
