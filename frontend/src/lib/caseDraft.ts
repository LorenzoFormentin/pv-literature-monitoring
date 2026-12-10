import type { components } from "../api/schema";

type Schemas = components["schemas"];
export type DraftField = Schemas["DraftField"];
export type FieldEdit = NonNullable<Schemas["DraftEdit"]["fields"]>[string];
export type Edits = Record<string, FieldEdit>;

/**
 * The fields the design marks as required before an approval. A rule of the interface only.
 * TODO(info-mancante): confirm them with the definitive case form (ADR 0015).
 */
export const REQUIRED_FIELDS = [
  "active_substance",
  "reported_term",
  "meddra_preferred_term",
];

export function asText(value: unknown): string {
  if (value == null) return "";
  if (Array.isArray(value)) return value.join("\n");
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** What the form shows for a field: the unsaved edit, else the saved correction, else the AI value. */
export function currentField(field: DraftField, edit?: FieldEdit) {
  const state = edit?.state ?? field.correction ?? "inherit";
  const value =
    state === "set"
      ? asText(edit ? edit.value : field.value)
      : state === "inherit"
        ? asText(field.ai_value)
        : "";
  return { state, value };
}

/** The block numbers of the passages the model cited for a field. */
export function blocksOf(passage: unknown): number[] {
  if (!Array.isArray(passage)) return [];
  return passage
    .map((item) => (item as { block_index?: unknown })?.block_index)
    .filter((index): index is number => Number.isInteger(index));
}

/** The edit that stands for what was typed: the AI value again is no correction at all. */
export function typed(
  field: DraftField,
  text: string,
  blocks: number[],
): FieldEdit {
  if (text === asText(field.ai_value)) return { state: "inherit" };
  if (!text.trim()) return { state: "cleared" };
  const list = field.key === "active_substance" && text.includes("\n");
  return {
    state: "set",
    value: list ? text.split("\n") : text,
    passage_blocks: blocks,
  };
}

/** The edits as the API accepts them: no blank line inside a list of substances. */
export function toPayload(edits: Edits): Edits {
  return Object.fromEntries(
    Object.entries(edits).map(([key, edit]) => [
      key,
      Array.isArray(edit.value)
        ? { ...edit, value: edit.value.filter((v) => String(v).trim()) }
        : edit,
    ]),
  );
}

/** A required field is missing when it is empty; "Unknown" and "Not applicable" are answers. */
export function isMissing(field: DraftField, edit?: FieldEdit) {
  if (!REQUIRED_FIELDS.includes(field.key)) return false;
  const { state, value } = currentField(field, edit);
  return (
    state === "cleared" ||
    (state !== "unknown" && state !== "not_applicable" && !value.trim())
  );
}
