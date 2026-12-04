import { describe, expect, it } from "vitest";
import { casePath, groupCases, isOpen, type CaseRecord } from "./cases";

const record = (
  id: string,
  journal: string,
  dayZero: string,
  status: CaseRecord["status"],
) =>
  ({
    id,
    status,
    dayZero,
    type: "possible_adverse_case",
    journal: { name: journal, kind: "Journal" },
  }) as CaseRecord;

const records = [
  record("1", "A", "2026-11-20", "approved"),
  record("2", "B", "2026-11-25", "to_be_reviewed"),
  record("3", "A", "2026-11-30", "in_progress"),
];

describe("groupCases", () => {
  it("counts per status and puts the newest day zero first", () => {
    const [a, b] = groupCases(records, (r) => r.journal.name);
    expect([a.key, a.latestDayZero, a.records.length]).toEqual([
      "A",
      "2026-11-30",
      2,
    ]);
    expect([
      a.count("approved"),
      a.count("in_progress"),
      b.count("approved"),
    ]).toEqual([1, 1, 0]);
  });
});

describe("casePath", () => {
  it("opens the page that fits the record", () => {
    expect(casePath(records[0])).toBe("/adverse-events/1/approved");
    expect(casePath(records[1])).toBe("/adverse-events/2");
    expect(casePath({ ...records[1], type: "possible_duplicate" })).toBe(
      "/duplicates/2",
    );
    expect(records.filter(isOpen)).toHaveLength(2);
  });
});
