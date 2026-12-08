import { describe, expect, it } from "vitest";
import {
  casePath,
  coverageReasonLabel,
  isOpen,
  type CaseRecord,
} from "./cases";

it("distinguishes an obsolete comparison catalog from missing history", () => {
  expect(coverageReasonLabel("comparison_catalog_obsolete")).toContain(
    "older product catalog",
  );
  expect(coverageReasonLabel("comparison_catalog_unknown")).toContain(
    "was not recorded",
  );
  expect(coverageReasonLabel("pending_case_candidates")).toBe(
    "pending case candidates",
  );
});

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
