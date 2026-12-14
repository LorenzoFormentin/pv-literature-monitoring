import { describe, expect, it } from "vitest";
import { orient, outcomeOf, percent, whyMatched } from "./pairs";

describe("pairs", () => {
  it("puts the record the comparison started from first", () => {
    const row = { origin_id: 6, left_id: 3, right_id: 6 };
    const { main, match } = orient(row as Parameters<typeof orient>[0]);
    expect([main.id, match.id]).toEqual([6, 3]);
  });

  it("shows a whole percentage, or nothing", () => {
    expect(percent(0.874)).toBe(87);
    expect(percent(null)).toBeNull();
  });

  it("reads two values as same, similar or different", () => {
    expect(outcomeOf("200 mg, oral", "oral, 200 mg")).toBe("Same");
    expect(outcomeOf("amiodarone 200 mg", "amiodarone 100 mg")).toBe("Similar");
    expect(outcomeOf("acne", "bradycardia")).toBe("Different");
    expect(outcomeOf("", "bradycardia")).toBe("Not compared");
  });

  it("explains a match from the outcomes", () => {
    const row = { main: "", match: "" };
    expect(
      whyMatched([
        { ...row, field: "Onset", outcome: "Same" },
        { ...row, field: "DOI", outcome: "Different" },
      ]),
    ).toBe("Identical: onset. Different: DOI.");
  });
});
