import { describe, expect, it } from "vitest";
import { eventDetail, resultOf, runDetail } from "./activity";

describe("activity log", () => {
  it("describes a search from its counts", () => {
    expect(
      runDetail({ sources: 1, new_articles: 3, cases_created: 0 }, false),
    ).toBe("1 source consulted, 3 new articles, 0 cases created");
    expect(runDetail(undefined, true)).toBe("The search is running.");
  });

  it("marks a search with failures as partial", () => {
    expect(resultOf("succeeded", { screening_failed: 1 })).toBe("Partial");
    expect(resultOf("succeeded", { sources: 2 })).toBe("Success");
    expect(resultOf("interrupted")).toBe("Failed");
  });

  it("says what was decided on a pair", () => {
    expect(
      eventDetail({ action: "duplicate.decided", result: "dismissed" }),
    ).toBe("Marked as not a duplicate");
  });
});
