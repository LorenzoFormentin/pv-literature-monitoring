import { Toolbar } from "../../components/ui/Toolbar";
import layout from "../../components/ui/Layout.module.css";
import { useFilters } from "../../components/useFilters";
import { isOpen } from "../../lib/cases";
import { sortRows } from "../../lib/table";
import { CASES } from "../../mocks/cases";
import { EventsTable } from "../cases/EventsTable";
import { RECORD_FILTERS as F, recordText } from "../cases/recordFilters";

const RANK = { High: 0, Medium: 1, Low: 2 };
const QUEUE = sortRows(
  CASES.filter(isOpen),
  (r) => (r.priority ? RANK[r.priority] : 3),
  "asc",
);

export function WorkQueue() {
  const { rows, toolbar } = useFilters(QUEUE, "Search the queue…", recordText, [
    F.type,
    F.status,
    F.priority,
    F.seriousness,
  ]);
  return (
    <section className={layout.stack}>
      <h2>Work queue</h2>
      <Toolbar {...toolbar} />
      <EventsTable
        records={rows}
        summary={`Showing ${rows.length} of ${QUEUE.length} open records · sorted by priority`}
      />
    </section>
  );
}
