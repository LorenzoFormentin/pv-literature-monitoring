import { formatDay } from "./format";

// Provisional values, from the Figma sample data (ADR 0010).
export const SOURCE_TYPE_LABELS = {
  journal: "Journal",
  bulletin: "Bulletin",
  press_release: "Press release",
  news: "News",
  congress_proceedings: "Congress proceedings",
} as const;

export const ACCESS_TYPE_LABELS = {
  open_access: "Open access",
  subscription: "Subscription",
} as const;

/** The label of a stored value; the value itself if it is not one we know. */
export function labelOf(
  labels: Record<string, string>,
  value: string | null,
): string {
  return value ? (labels[value] ?? value) : "—";
}

export function lastCheck(checkedAt: string | null): string {
  return checkedAt ? formatDay(checkedAt) : "Never";
}

/** One name per line (a comma can be part of a chemical name); blank lines are dropped. */
export function splitNames(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

/** Only addresses a browser can safely open as a link. */
export function isWebAddress(url: string): boolean {
  return /^https?:\/\//i.test(url);
}
