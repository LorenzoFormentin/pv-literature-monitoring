import { STATUS_LABELS, TYPE_LABELS, type CaseRecord } from "../../lib/cases";

export const recordText = (r: CaseRecord) =>
  `${r.id} ${r.substance} ${r.event} ${r.article.title} ${r.article.authors} ${r.journal.name}`;

export const RECORD_FILTERS = {
  type: { label: "Type", of: (r: CaseRecord) => TYPE_LABELS[r.type] },
  status: { label: "Status", of: (r: CaseRecord) => STATUS_LABELS[r.status] },
  priority: { label: "Priority", of: (r: CaseRecord) => r.priority ?? "—" },
  seriousness: {
    label: "Seriousness",
    of: (r: CaseRecord) => (r.serious ? "Serious" : "Non-serious"),
  },
  journal: { label: "Journal", of: (r: CaseRecord) => r.journal.name },
  year: { label: "Year", of: (r: CaseRecord) => String(r.article.year) },
};
