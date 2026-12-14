import type { components } from "../api/schema";

type Row = components["schemas"]["ActivityRow"];
export type Counts = Record<string, number>;

const plural = (n: number, one: string, many: string) =>
  `${n} ${n === 1 ? one : many}`;

/** One line on what a search did, from the counts recorded when it closed. */
export function runDetail(counts: Counts | undefined, running: boolean) {
  if (running) return "The search is running.";
  if (!counts || !Object.keys(counts).length)
    return "No counts were recorded for this search.";
  const part = (key: string, one: string, many: string, always = false) =>
    counts[key] || always ? plural(counts[key] ?? 0, one, many) : "";
  return [
    part("sources", "source consulted", "sources consulted", true),
    part("new_articles", "new article", "new articles", true),
    part("selected", "selected by keywords", "selected by keywords"),
    part("screened_in", "kept by the screening", "kept by the screening"),
    part("cases_created", "case created", "cases created", true),
    part("sources_failed", "source failed", "sources failed"),
    part("screening_failed", "article not screened", "articles not screened"),
    part("extraction_failed", "extraction failed", "extractions failed"),
  ]
    .filter(Boolean)
    .join(", ");
}

export type Result = "Success" | "Partial" | "Failed" | "Running";

export function resultOf(result: string | null, counts?: Counts): Result {
  if (result === "running") return "Running";
  if (result === "failed" || result === "interrupted") return "Failed";
  const failures = [
    "sources_failed",
    "screening_failed",
    "extraction_failed",
  ].some((key) => counts?.[key]);
  return failures ? "Partial" : "Success";
}

/** The operator actions of the list, in words (the backend list is OPERATOR_ACTIONS). */
export const ACTION_LABELS: Record<string, string> = {
  "case.draft_saved": "Draft saved",
  "case.clinically_approved": "Case approved",
  "case.approved": "Case approved",
  "case.clinically_rejected": "Case rejected",
  "case.rejected": "Case rejected",
  "duplicate.decided": "Duplicate decision",
  "article.duplicate_confirmed": "Marked as duplicate",
  "article.duplicate_dismissed": "Marked as not duplicate",
  "case.duplicate_confirmed": "Marked as duplicate",
  "case.duplicate_dismissed": "Marked as not duplicate",
  "source.created": "Source added",
  "source.updated": "Source changed",
  "product.created": "Substance added",
  "product.updated": "Substance changed",
  "product.deleted": "Substance removed",
  "settings.updated": "Settings changed",
};

const DETAILS: Record<string, string> = {
  "case.draft_saved": "Report draft updated",
  "case.clinically_approved": "Approved with a justification",
  "case.clinically_rejected": "Rejected with a reason",
};

export function actionLabel(value: string) {
  return (
    ACTION_LABELS[value] ??
    value.replace(/[._]/g, " ").replace(/^./, (letter) => letter.toUpperCase())
  );
}

export function eventDetail(row: Pick<Row, "action" | "result">) {
  if (row.action === "duplicate.decided")
    return row.result === "dismissed"
      ? "Marked as not a duplicate"
      : row.result === "confirmed"
        ? "Marked as duplicate"
        : "Decision recorded";
  return DETAILS[row.action] ?? "";
}

export function userName(
  row: Pick<Row, "kind" | "actor_type" | "actor_role">,
): string {
  if (row.kind === "run" || row.actor_type === "agent") return "Search agent";
  if (row.actor_type === "system") return "System";
  return row.actor_role === "superadmin" ? "Super admin" : "User";
}
