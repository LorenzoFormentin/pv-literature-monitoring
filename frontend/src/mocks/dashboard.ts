import { CASES } from "./cases";
import type { Stat } from "../components/ui/StatCard";
import { isOpen } from "../lib/cases";

const count = (status: string) =>
  String(CASES.filter((c) => c.status === status).length);
const duplicates = CASES.filter(
  (c) => isOpen(c) && c.type === "possible_duplicate",
).length;

/** Add an entry to add a card: the grid wraps by itself. More statistics will come. */
export const DASHBOARD_STATS: Stat[] = [
  {
    label: "To be reviewed",
    value: count("to_be_reviewed"),
    helper: `Including ${duplicates} possible duplicates`,
  },
  {
    label: "In progress",
    value: count("in_progress"),
    helper: "Draft reports saved, not yet confirmed",
  },
  {
    label: "Approved this week",
    value: "5",
    helper: "Word reports ready to download",
  },
  {
    label: "Last crawler run",
    value: "07:00",
    helper: "17 articles read · 1 source failed",
  },
];
