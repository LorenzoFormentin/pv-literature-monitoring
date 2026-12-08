export type CaseType = "possible_adverse_case" | "possible_duplicate";
export type CaseStatus =
  | "to_be_reviewed"
  | "in_progress"
  | "approved"
  | "excluded_rejected"
  | "excluded_duplicate";

export const TYPE_LABELS: Record<CaseType, string> = {
  possible_adverse_case: "Possible adverse case",
  possible_duplicate: "Possible duplicate",
};

export const STATUS_LABELS: Record<CaseStatus, string> = {
  to_be_reviewed: "To be reviewed",
  in_progress: "In progress",
  approved: "Approved",
  excluded_rejected: "Excluded · rejected",
  excluded_duplicate: "Excluded · duplicate",
};

export function coverageReasonLabel(reason: string): string {
  switch (reason) {
    case "comparison_catalog_obsolete":
      return "The completed case comparison used an older product catalog.";
    case "comparison_catalog_unknown":
      return "The product catalog used for the completed case comparison was not recorded.";
    default:
      return reason.replaceAll("_", " ");
  }
}

/** A record: always a possible adverse case, found in an article published in a journal. */
export type CaseRecord = {
  id: string;
  substance: string;
  event: string;
  type: CaseType;
  status: CaseStatus;
  priority: "High" | "Medium" | "Low" | null;
  serious: boolean;
  dayZero: string;
  article: { title: string; authors: string; year: number };
  journal: { name: string; kind: string };
};

export const isOpen = (record: CaseRecord) =>
  record.status === "to_be_reviewed" || record.status === "in_progress";

export function casePath(record: CaseRecord): string {
  if (record.status === "approved")
    return `/adverse-events/${record.id}/approved`;
  if (record.type === "possible_duplicate") return `/duplicates/${record.id}`;
  return `/adverse-events/${record.id}`;
}
