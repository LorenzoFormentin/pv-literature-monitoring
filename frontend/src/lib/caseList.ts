import type { components } from "../api/schema";

type Schemas = components["schemas"];
export type EventRow = Schemas["EventRow"];
export type JournalRow = Schemas["JournalRow"];
export type ArticleRow = Schemas["ArticleRow"];
export type Direction = "asc" | "desc";
export type View = "journal" | "article" | "event";

export const PAGE_SIZE = 25;
/** The filters the API accepts besides the search text (ADR 0016). */
export const FILTER_KEYS = [
  "type",
  "status",
  "priority",
  "seriousness",
  "journal_id",
  "article_id",
  "day_zero_from",
  "day_zero_to",
] as const;

/** The columns the API can sort each view by, and the order it starts with. */
export const SORTS: Record<
  View,
  { first: { sort: string; dir: Direction }; keys: string[] }
> = {
  journal: {
    first: { sort: "latest_day_zero", dir: "desc" },
    keys: [
      "name",
      "articles",
      "events",
      "latest_day_zero",
      "to_be_reviewed",
      "in_progress",
      "approved",
    ],
  },
  article: {
    first: { sort: "latest_day_zero", dir: "desc" },
    keys: ["title", "journal", "year", "events", "latest_day_zero"],
  },
  event: {
    first: { sort: "day_zero", dir: "desc" },
    keys: [
      "id",
      "event",
      "type",
      "status",
      "priority",
      "seriousness",
      "day_zero",
    ],
  },
};

/** What a list starts with when the address says nothing (the work queue: open cases, by priority). */
export type ListDefaults = {
  status?: readonly string[];
  order?: { sort: string; dir: Direction };
};

export function readOrder(
  params: URLSearchParams,
  view: View,
  defaults?: ListDefaults,
) {
  const { keys } = SORTS[view];
  const first = defaults?.order ?? SORTS[view].first;
  const sort = params.get("sort") ?? "";
  if (!keys.includes(sort)) return first;
  return { sort, dir: params.get("dir") === "asc" ? "asc" : "desc" } as const;
}

export function readPage(params: URLSearchParams): number {
  const page = Number(params.get("page"));
  return Number.isInteger(page) && page >= 1 ? page : 1;
}

/** The search text and the filters, as the API takes them (no order, no page). */
export function filterQuery(params: URLSearchParams, withStatus = true) {
  const query = new URLSearchParams();
  const q = params.get("q")?.trim();
  if (q) query.set("q", q);
  for (const key of FILTER_KEYS) {
    const value = params.get(key)?.trim();
    if (value && (withStatus || key !== "status")) query.set(key, value);
  }
  return query;
}

/** The whole query of a list: filters, order and page. */
export function listQuery(
  params: URLSearchParams,
  view: View,
  defaults?: ListDefaults,
): string {
  const query = filterQuery(params);
  if (!query.has("status"))
    for (const status of defaults?.status ?? []) query.append("status", status);
  const { sort, dir } = readOrder(params, view, defaults);
  query.set("sort", sort);
  query.set("dir", dir);
  query.set("page", String(readPage(params)));
  query.set("page_size", String(PAGE_SIZE));
  return query.toString();
}

export const pageCount = (total: number, size = PAGE_SIZE) =>
  Math.ceil(total / size);

/** Case 29 is shown as AE-0029. */
export const caseNumber = (id: number) => `AE-${String(id).padStart(4, "0")}`;

/** A real case is addressed by its number; the sample records of other pages keep their "AE-…" ids. */
export const isRealCaseId = (id: string | undefined) => /^\d+$/.test(id ?? "");

export function caseLink(row: Pick<EventRow, "id" | "status" | "type">) {
  if (row.status === "approved") return `/adverse-events/${row.id}/approved`;
  return `/adverse-events/${row.id}`;
}

export const SERIOUSNESS_LABELS = {
  fatal_life_threatening: "Fatal/Life Threatening",
  other_serious: "Other Seriousness",
  not_serious: "Not Serious",
  not_stated: "Not stated",
};
export const PRIORITY_LABELS = {
  high: "High",
  medium: "Medium",
  low: "Low",
  not_stated: "No priority",
};

const SOURCE_TYPES: Record<string, string> = {
  journal: "Journal",
  bulletin: "Bulletin",
  press_release: "Press release",
  news: "News",
  congress_proceedings: "Congress proceedings",
};
const ACCESS_TYPES: Record<string, string> = {
  open_access: "open access",
  subscription: "subscription",
};

/** "Journal · subscription"; "Mixed" when the articles of a journal come from different sources. */
export function kindLabel(
  sourceType: string | null,
  accessType: string | null,
  mixed = false,
): string {
  if (mixed) return "Mixed";
  const kind = sourceType ? (SOURCE_TYPES[sourceType] ?? sourceType) : "";
  const access = accessType ? (ACCESS_TYPES[accessType] ?? accessType) : "";
  return [kind, access].filter(Boolean).join(" · ") || "Not stated";
}

/** "M. Rossi et al. · 2026". */
export function authorLine(authors: string[], year: number | null): string {
  const names =
    authors.length > 1
      ? `${authors[0]} et al.`
      : (authors[0] ?? "Authors not stated");
  return year ? `${names} · ${year}` : names;
}

export const journalName = (name: string | null) =>
  name ?? "Journal not stated";
export const noJournal = "none";
