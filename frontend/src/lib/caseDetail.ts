import type { components } from "../api/schema";

type Schemas = components["schemas"];
export type CaseDetail = Schemas["CaseDetail"];
export type FieldInfo = Schemas["FieldInfo"];
export type PassageInfo = Schemas["PassageInfo"];

export const NOT_STATED = "Not stated";

/** An address that is safe to open: http or https only (never `javascript:`). The API checks too. */
export function safeLink(url: string | null): string | null {
  if (!url) return null;
  return /^https?:\/\/\S+$/i.test(url.trim()) ? url.trim() : null;
}

/** "journal.example/articles/1": the address without the scheme, as the Figma shows it. */
export const shortLink = (url: string) => url.replace(/^https?:\/\//i, "");

/** "Page 3", "Pages 3–4", "Pages 3, 5"; an HTML source has no pages, so its position is given. */
export function pagesLabel(pages: number[], block: number): string {
  if (pages.length === 0) return `Position ${block}`;
  if (pages.length === 1) return `Page ${pages[0]}`;
  const consecutive = pages.every((p, i) => i === 0 || p === pages[i - 1] + 1);
  return consecutive
    ? `Pages ${pages[0]}–${pages[pages.length - 1]}`
    : `Pages ${pages.join(", ")}`;
}

/** The fields grouped by the sections of the case form, in the order of the form. */
export function sectionsOf(fields: FieldInfo[]) {
  const sections = new Map<string, FieldInfo[]>();
  for (const field of fields) {
    sections.set(field.section, [
      ...(sections.get(field.section) ?? []),
      field,
    ]);
  }
  return [...sections].map(([title, list]) => ({ title, fields: list }));
}

const moment = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "UTC",
});

/** "26 Nov 2026, 07:00 UTC · by the crawler" (the agent finds every article). */
export const retrievedLabel = (iso: string) =>
  `${moment.format(new Date(iso)).replace(" at ", ", ")} UTC · by the crawler`;

/** The labels of the fields that cite a passage: "Active substance, Reported term". */
export function citedBy(passage: PassageInfo, fields: FieldInfo[]): string {
  const labels = new Map(fields.map((f) => [f.key, f.label]));
  return passage.used_by.map((key) => labels.get(key) ?? key).join(", ");
}

export const passageId = (number: number) => `passage-${number}`;
