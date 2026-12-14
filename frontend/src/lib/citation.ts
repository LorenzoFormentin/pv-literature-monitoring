import type { components } from "../api/schema";

export const CITATION_LABELS = {
  title: "Title",
  authors: "Authors (one per line)",
  journal: "Journal",
  year: "Year",
  volume: "Volume",
  pages: "Pages",
  doi: "DOI",
  citation_url: "Source link",
} as const;
export type CitationKey = keyof typeof CITATION_LABELS;
export type CitationEdits = Partial<Record<CitationKey, string>>;

export const citationText = (value: string | number | string[] | null) =>
  Array.isArray(value) ? value.join("\n") : String(value ?? "");

/** The typed citation as the API accepts it: empty is null, authors a list, year a number. */
export function citationPayload(
  edits: CitationEdits,
): components["schemas"]["CitationEdit"] {
  return Object.fromEntries(
    Object.entries(edits).map(([key, value]) => [
      key,
      !value.trim()
        ? null
        : key === "authors"
          ? value
              .split("\n")
              .map((name) => name.trim())
              .filter(Boolean)
          : key === "year"
            ? Number(value)
            : value,
    ]),
  );
}
