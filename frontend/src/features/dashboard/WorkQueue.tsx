import { useCallback } from "react";
import { api } from "../../api/client";
import { ButtonLink } from "../../components/ui/Button";
import { RowLink, TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import layout from "../../components/ui/Layout.module.css";
import { useResource } from "../../components/useResource";
import { caseLink, caseNumber, type EventRow } from "../../lib/caseList";
import { daysSince, QUEUE_QUERY } from "../../lib/dashboard";
import { formatDay } from "../../lib/format";
import { ListPriority, ListSeriousness, StatusBadge } from "../cases/badges";
import { ListStatus } from "../cases/ListStatus";

const COLUMNS: Column<EventRow>[] = [
  {
    header: "Case and status",
    cell: (r) => (
      <>
        <TwoLine to={caseLink(r)} main={caseNumber(r.id)} sub="" />
        <StatusBadge status={r.status} />
      </>
    ),
  },
  {
    header: "Substance and event",
    cell: (r) => (
      <TwoLine
        main={r.substance ?? "Not extracted"}
        sub={[r.event, r.type === "possible_duplicate" && "possible duplicate"]
          .filter(Boolean)
          .join(" · ")}
      />
    ),
  },
  { header: "Priority", cell: (r) => <ListPriority value={r.priority} /> },
  {
    header: "Seriousness",
    cell: (r) => <ListSeriousness value={r.seriousness} />,
  },
  {
    header: "Day zero",
    cell: (r) => (
      <TwoLine
        main={formatDay(r.day_zero)}
        sub={`${daysSince(r.day_zero)} d ago`}
      />
    ),
  },
  {
    header: "",
    cell: (r) => (
      <RowLink to={caseLink(r)} label={`Open ${caseNumber(r.id)}`} />
    ),
  },
];

/** The first open cases, highest priority first (ADR 0018). Filters live in Adverse events. */
export function WorkQueue() {
  const load = useCallback(() => api.caseEvents(QUEUE_QUERY), []);
  const { data, error, reload } = useResource(load);
  return (
    <section className={layout.stack}>
      <div className={layout.actions}>
        <h2 style={{ marginInlineEnd: "auto" }}>Work queue</h2>
        <ButtonLink to="/adverse-events?view=event">All open cases</ButtonLink>
      </div>
      <ListStatus
        loaded={Boolean(data)}
        error={error}
        onRetry={() => void reload()}
      />
      {data && (
        <DataTable
          columns={COLUMNS}
          rows={data.items}
          rowKey={(r) => String(r.id)}
          summary={`Showing ${data.items.length} of ${data.total} open cases`}
          empty="The queue is clear: no case is waiting for a decision."
        />
      )}
    </section>
  );
}
