import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import type { CaseRecord } from "../../lib/cases";
import { EventsTable } from "./EventsTable";
import { RECORD_FILTERS as F, recordText } from "./recordFilters";

export function EventsView({ records }: { records: CaseRecord[] }) {
  const { rows, toolbar } = useFilters(
    records,
    "Search by ID, substance, event or title…",
    recordText,
    [F.type, F.priority, F.seriousness, F.journal],
  );
  return (
    <>
      <Toolbar {...toolbar} />
      <EventsTable
        records={rows}
        summary={`Showing ${rows.length} of ${records.length} events`}
      />
    </>
  );
}
