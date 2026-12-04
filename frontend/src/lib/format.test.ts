import { expect, it } from "vitest";
import { formatDay } from "./format";

it("formats a day without shifting it", () => {
  expect(formatDay("2026-11-30")).toBe("30 Nov 2026");
});
