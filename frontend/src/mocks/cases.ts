import type { CaseRecord } from "../lib/cases";

const A = { name: "Journal A", kind: "Journal · subscription" };
const B = { name: "Journal B", kind: "Journal · subscription" };
const C = {
  name: "Congress C proceedings",
  kind: "Congress proceedings · open access",
};
const D = { name: "Journal D", kind: "Journal · open access" };

const article = (title: string, authors: string) => ({
  title,
  authors,
  year: 2026,
});

const row = (
  id: string,
  substance: string,
  event: string,
  rest: Omit<CaseRecord, "id" | "substance" | "event">,
): CaseRecord => ({ id, substance, event, ...rest });

const open = {
  type: "possible_adverse_case",
  status: "to_be_reviewed",
} as const;
const duplicate = {
  type: "possible_duplicate",
  status: "to_be_reviewed",
} as const;
const done = {
  type: "possible_adverse_case",
  status: "approved",
  priority: null,
} as const;
const hypotension = article(
  "Hypotension in elderly patients on cardioxetan",
  "S. Marino et al.",
);

export const CASES: CaseRecord[] = [
  row("AE-0029", "cardioxetan", "liver injury", {
    ...duplicate,
    priority: "High",
    serious: true,
    dayZero: "2026-11-30",
    journal: B,
    article: article(
      "Drug-induced liver injury in cardiology outpatients",
      "A. Esposito et al.",
    ),
  }),
  row("AE-0031", "neurovaline", "skin rash", {
    ...open,
    priority: "Low",
    serious: false,
    dayZero: "2026-11-30",
    journal: C,
    article: article(
      "Skin reactions to neurovaline: a regional case series",
      "G. Conti, R. Fontana",
    ),
  }),
  row("AE-0033", "neurovaline", "headache", {
    ...duplicate,
    priority: "Medium",
    serious: false,
    dayZero: "2026-11-29",
    journal: D,
    article: article("Headache after neurovaline initiation", "F. Gallo"),
  }),
  row("AE-0027", "ostevadronate", "femoral fracture", {
    ...open,
    status: "in_progress",
    priority: "Medium",
    serious: true,
    dayZero: "2026-11-27",
    journal: A,
    article: article(
      "Atypical femoral fractures in long-term ostevadronate users",
      "P. Russo, A. Ferri",
    ),
  }),
  row("AE-0026", "cardioxetan", "liver injury", {
    ...open,
    priority: "High",
    serious: true,
    dayZero: "2026-11-26",
    journal: B,
    article: article(
      "Hepatotoxicity during cardioxetan therapy: a case report",
      "M. Rossi, L. Bianchi",
    ),
  }),
  row("AE-0024", "cardioxetan", "severe hypotension", {
    ...open,
    priority: "High",
    serious: true,
    dayZero: "2026-11-25",
    journal: A,
    article: hypotension,
  }),
  row("AE-0022", "cardioxetan", "hypotension", {
    ...done,
    serious: true,
    dayZero: "2026-11-22",
    journal: A,
    article: hypotension,
  }),
  row("AE-0019", "ostevadronate", "fracture", {
    ...done,
    serious: false,
    dayZero: "2026-11-19",
    journal: D,
    article: article(
      "Fracture risk with ostevadronate: a retrospective cohort",
      "L. Greco",
    ),
  }),
];
