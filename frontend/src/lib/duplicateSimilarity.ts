import type { components } from "../api/schema";

type PairRow = components["schemas"]["PairRow"];
export type SimilarityRow = Pick<
  PairRow,
  | "level"
  | "case_field_similarity"
  | "case_fields_compared"
  | "case_fields_total"
>;

/**
 * The "Similarity" cell of the Duplicates list (T32, ADR 0032): equal-weight field similarity of a
 * case pair, computed once when the pair was detected. Information only: it decides nothing.
 */
export function similarityText(row: SimilarityRow): string {
  const {
    case_field_similarity: value,
    case_fields_compared: compared,
    case_fields_total: total,
  } = row;
  // Articles, and case pairs detected before T32: nothing was computed for them.
  if (row.level !== "case" || (compared == null && total == null)) return "—";
  // The embeddings service failed: not computed, never 0.
  if (compared == null || total == null) return "Not computed";
  if (compared === 0) return "No fields to compare";
  if (value == null) return "Not computed";
  return `${value.toFixed(3)} · ${compared}/${total} fields`;
}
