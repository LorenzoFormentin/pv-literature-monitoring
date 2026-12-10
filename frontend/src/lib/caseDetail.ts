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

/** "prednisone – acne": the design names a case by substance and term, else by its article. */
export function caseTitle(
  substance: unknown,
  term: unknown,
  fallback: string,
): string {
  const text = (value: unknown) =>
    Array.isArray(value) ? value.join(", ") : value ? String(value) : "";
  const parts = [text(substance), text(term)].filter(Boolean);
  return parts.length ? parts.join(" – ") : fallback;
}

export type Kind = "patient" | "substance" | "event" | "source";

/** The colour family of a section of the case form, as the design groups the passages. */
export function kindOf(section: string): Kind {
  if (section === "Patient") return "patient";
  if (section === "Suspect active substance") return "substance";
  if (section === "Adverse event" || section === "Seriousness") return "event";
  return "source";
}

const wordChar = /[\p{L}\p{N}]/u;

/**
 * Splits a passage so that the extracted values written in it can be marked. Only literal,
 * whole-word matches: a value the article words differently is simply not marked.
 */
export function highlight(text: string, terms: [string, Kind][]) {
  const lower = text.toLowerCase();
  const marks: { start: number; end: number; kind: Kind }[] = [];
  for (const [term, kind] of [...terms].sort(
    (a, b) => b[0].length - a[0].length,
  )) {
    if (term.trim().length < 3) continue;
    const free = (start: number, end: number) =>
      !wordChar.test(text[start - 1] ?? "") &&
      !wordChar.test(text[end] ?? "") &&
      !marks.some((m) => start < m.end && end > m.start);
    let start = lower.indexOf(term.toLowerCase());
    while (start >= 0 && !free(start, start + term.length))
      start = lower.indexOf(term.toLowerCase(), start + 1);
    if (start < 0) continue;
    const end = start + term.length;
    marks.push({ start, end, kind });
  }
  const parts: { text: string; kind?: Kind }[] = [];
  let at = 0;
  for (const mark of marks.sort((a, b) => a.start - b.start)) {
    if (mark.start > at) parts.push({ text: text.slice(at, mark.start) });
    parts.push({ text: text.slice(mark.start, mark.end), kind: mark.kind });
    at = mark.end;
  }
  if (at < text.length) parts.push({ text: text.slice(at) });
  return parts;
}

/** "v1#69967551" is shown as "v1": the hash stays in the activity log. */
export const shortVersion = (version: string) => version.split("#")[0];

export const passageId = (number: number) => `passage-${number}`;
