import { describe, expect, it } from "vitest";
import { similarityText, type SimilarityRow } from "./duplicateSimilarity";

const row = (
  similarity: number | null,
  compared: number | null,
  total: number | null,
  level: SimilarityRow["level"] = "case",
): SimilarityRow => ({
  level,
  case_field_similarity: similarity,
  case_fields_compared: compared,
  case_fields_total: total,
});

describe("similarityText", () => {
  it("shows the value and how many fields were compared", () => {
    expect(similarityText(row(0.87351, 9, 16))).toBe("0.874 · 9/16 fields");
  });

  it("says when the two cases have no field in common", () => {
    expect(similarityText(row(null, 0, 16))).toBe("No fields to compare");
  });

  it("says not computed when the service failed, never 0", () => {
    expect(similarityText(row(null, null, 16))).toBe("Not computed");
  });

  it("shows a dash for pairs detected before the column existed", () => {
    expect(similarityText(row(null, null, null))).toBe("—");
  });

  it("shows a dash for article pairs", () => {
    expect(similarityText(row(null, null, null, "article"))).toBe("—");
  });
});
