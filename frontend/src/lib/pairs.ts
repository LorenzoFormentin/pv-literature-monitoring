import type { components } from "../api/schema";
import { caseNumber, SERIOUSNESS_LABELS } from "./caseList";

type Schemas = components["schemas"];
type Row = Schemas["PairRow"];
type Detail = Schemas["PairDetail"];
type Endpoint = Detail["left"];

export const recordName = (level: Row["level"], id: number) =>
  level === "case" ? caseNumber(id) : `Article ${id}`;

export const percent = (similarity: number | null | undefined) =>
  similarity == null ? null : Math.round(similarity * 100);

/** The new record first: the one the comparison started from, then its possible match. */
export function orient(row: Row) {
  const side = (left: boolean) => ({
    id: left ? row.left_id : row.right_id,
    title: left ? row.left_title : row.right_title,
    substance: left ? row.left_substance : row.right_substance,
    event: left ? row.left_event : row.right_event,
  });
  const first = row.origin_id !== row.right_id;
  return { main: side(first), match: side(!first) };
}

export type Outcome = "Same" | "Similar" | "Different" | "Not compared";

const words = (text: string) =>
  new Set(text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []);

/** A reading aid on the two texts shown. It decides nothing: the operator does. */
export function outcomeOf(a: string, b: string): Outcome {
  if (!a || !b) return "Not compared";
  const [x, y] = [words(a), words(b)];
  const shared = [...x].filter((word) => y.has(word)).length;
  if (shared === x.size && shared === y.size) return "Same";
  return shared / Math.min(x.size, y.size) >= 0.5 ? "Similar" : "Different";
}

function value(side: Endpoint, key: string): string {
  const found = side.fields?.find((field) => field.key === key)?.value;
  const text = Array.isArray(found) ? found.join(", ") : String(found ?? "");
  return key === "seriousness"
    ? (SERIOUSNESS_LABELS[text as keyof typeof SERIOUSNESS_LABELS] ?? text)
    : text;
}

const joined = (...parts: string[]) => parts.filter(Boolean).join(", ");

function caseRows(side: Endpoint): [string, string][] {
  const term = value(side, "reported_term");
  const preferred = value(side, "meddra_preferred_term");
  const age = value(side, "patient_age");
  return [
    [
      "Patient",
      joined(age, value(side, "patient_sex"), value(side, "indication")),
    ],
    [
      "Suspect substance",
      joined(
        ...["active_substance", "dose", "route", "frequency"].map((key) =>
          value(side, key),
        ),
      ),
    ],
    [
      "Event",
      preferred && term
        ? `${preferred} (reported: ${term})`
        : preferred || term,
    ],
    ["Onset", value(side, "event_onset")],
    ["Seriousness", value(side, "seriousness")],
  ];
}

export type ComparisonRow = {
  field: string;
  main: string;
  match: string;
  outcome: Outcome;
};

export function comparisonRows(
  level: Detail["level"],
  main: Endpoint,
  match: Endpoint,
): ComparisonRow[] {
  const rows = (side: Endpoint): [string, string][] => [
    ...(level === "case"
      ? caseRows(side)
      : ([["Title", side.title]] as [string, string][])),
    ["Authors", side.authors.join(", ")],
    ["Source", side.source ?? ""],
    ["DOI", side.doi ?? ""],
  ];
  const other = rows(match);
  return rows(main).map(([field, text], index) => ({
    field,
    main: text,
    match: other[index][1],
    outcome:
      field === "DOI" && text && other[index][1]
        ? text.toLowerCase() === other[index][1].toLowerCase()
          ? "Same"
          : "Different"
        : outcomeOf(text, other[index][1]),
  }));
}

/** "Identical: onset. Close: patient. Different: DOI." */
export function whyMatched(rows: ComparisonRow[]): string {
  return [
    ["Identical", "Same"],
    ["Close", "Similar"],
    ["Different", "Different"],
  ]
    .map(([title, outcome]) => {
      const names = rows
        .filter((row) => row.outcome === outcome)
        .map((row) =>
          row.field === "DOI" ? row.field : row.field.toLowerCase(),
        );
      return names.length ? `${title}: ${names.join(", ")}.` : "";
    })
    .filter(Boolean)
    .join(" ");
}
