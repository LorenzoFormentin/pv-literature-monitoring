import type { components } from "../api/schema";
import type { Stat } from "../components/ui/StatCard";

type Schemas = components["schemas"];
export type DashboardInfo = Schemas["DashboardInfo"];
export type Notice = Schemas["Notice"];
export type LastSearch = NonNullable<DashboardInfo["last_search"]>;

const plural = (n: number, one: string, many: string) =>
  `${n} ${n === 1 ? one : many}`;
const hour = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "UTC",
});
const day = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** All times of the dashboard are UTC and say so. */
export const timeOf = (iso: string) => hour.format(new Date(iso));
export const dayOf = (iso: string) => day.format(new Date(iso));

/** One line for a notice. The API gives the facts, the words are here. */
export function noticeText(notice: Notice): string {
  const n = notice.count ?? 0;
  const off = notice.enabled === false ? ", which is switched off" : "";
  switch (notice.code) {
    case "search_failed":
      return "The last search failed.";
    case "search_interrupted":
      return "The last search was interrupted before it finished.";
    case "search_in_progress":
      return "A search is in progress.";
    case "sources_failed": {
      const more = n - notice.names.length;
      const names =
        notice.names.join(", ") + (more > 0 ? ` and ${more} more` : "");
      return `${plural(n, "source", "sources")} could not be consulted in the last search: ${names}.`;
    }
    case "awaiting_screening":
      return `${plural(n, "article is", "articles are")} waiting for the screening${off}.`;
    case "awaiting_extraction":
      return `${plural(n, "article is", "articles are")} waiting for the case extraction${off}.`;
    case "screening_failed":
      return `${plural(n, "article", "articles")} could not be screened and will be tried again in the next search.`;
    case "extraction_failed":
      return `${plural(n, "article", "articles")} could not be extracted and will be tried again in the next search.`;
    case "no_active_source":
      return "No source is active. Activate one in Settings.";
    case "no_products":
      return "No monitored product is set. Add one in Settings.";
  }
}

/** "Last crawler run": the most recent search, even if it is running or failed. */
export function lastSearchStat(last: LastSearch | null): Stat {
  const label = "Last crawler run";
  if (!last) return { label, value: "—", helper: "No search yet" };
  if (last.outcome === null)
    return {
      label,
      value: "Running",
      helper: `Started ${timeOf(last.started_at)} UTC · counts when it ends`,
    };
  const parts = [`${dayOf(last.started_at)} UTC`];
  if (last.outcome !== "succeeded")
    parts.unshift(last.outcome === "failed" ? "Failed" : "Interrupted");
  // The articles are the new ones the search registered, not all it read (ADR 0018).
  if (last.new_articles !== null)
    parts.push(plural(last.new_articles, "new article", "new articles"));
  if (last.sources_failed)
    parts.push(`${plural(last.sources_failed, "source", "sources")} failed`);
  return { label, value: timeOf(last.started_at), helper: parts.join(" · ") };
}

const eventsList = "/adverse-events?view=event";

/** The tiles of the design: one per state, each opening its list when there is one. */
export function statusTiles(info: DashboardInfo): Stat[] {
  const tile = (
    label: string,
    value: number,
    icon: Stat["icon"],
    to?: string,
  ): Stat => ({ label, value: String(value), icon, to });
  return [
    {
      ...tile(
        "Duplicates to verify",
        info.duplicates.pending,
        "git-compare",
        "/duplicates",
      ),
      accent: true,
    },
    tile(
      "To be reviewed",
      info.to_be_reviewed,
      "circle",
      `${eventsList}&status=to_be_reviewed`,
    ),
    tile(
      "In progress",
      info.in_progress,
      "half",
      `${eventsList}&status=in_progress`,
    ),
    tile(
      "Approved this week",
      info.approved_this_week,
      "check-circle",
      `${eventsList}&status=approved`,
    ),
    // Excluded cases leave the operational lists (ADR 0023): a number, no list to open.
    tile("Excluded · duplicate", info.cases_excluded_duplicate, "x-circle"),
  ];
}

/** Whole days since day zero, counted on UTC dates. */
export function daysSince(day: string, now = new Date()): number {
  const today = now.toISOString().slice(0, 10);
  return Math.max(0, Math.round((Date.parse(today) - Date.parse(day)) / 864e5));
}

/** The work queue: the open cases, the highest priority first (ADR 0018). */
export const QUEUE_QUERY =
  "status=to_be_reviewed&status=in_progress&sort=priority&dir=asc&page_size=10";
