import { describe, expect, it } from "vitest";
import {
  currentField,
  isMissing,
  toPayload,
  typed,
  type DraftField,
} from "./caseDraft";

const field = (over: Partial<DraftField> = {}): DraftField => ({
  key: "reported_term",
  definition: {
    label: "Reported term",
    section: "Adverse event",
    order: 1,
    type: "text",
    active: true,
  },
  ai_value: "acne",
  value: "acne",
  correction: "inherit",
  ...over,
});

describe("draft fields", () => {
  it("shows the AI value until the operator changes it", () => {
    expect(currentField(field())).toEqual({ state: "inherit", value: "acne" });
    expect(currentField(field(), { state: "cleared" }).value).toBe("");
  });

  it("turns typing into a correction, and back", () => {
    expect(typed(field(), "rash", [2])).toEqual({
      state: "set",
      value: "rash",
      passage_blocks: [2],
    });
    expect(typed(field(), "acne", [2])).toEqual({ state: "inherit" });
    expect(typed(field(), "  ", [2])).toEqual({ state: "cleared" });
  });

  it("drops blank lines from a list before sending it", () => {
    expect(
      toPayload({ active_substance: { state: "set", value: ["a", ""] } })
        .active_substance.value,
    ).toEqual(["a"]);
  });

  it("asks for the required fields only when they are empty", () => {
    expect(isMissing(field())).toBe(false);
    expect(isMissing(field(), { state: "cleared" })).toBe(true);
    expect(isMissing(field(), { state: "unknown" })).toBe(false);
    expect(isMissing(field({ key: "dose", ai_value: null }))).toBe(false);
  });
});
