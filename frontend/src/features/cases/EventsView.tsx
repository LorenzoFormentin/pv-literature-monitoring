import { api } from "../../api/client";
import { RowLink, TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import {
  caseLink,
  caseNumber,
  journalName,
  type EventRow,
} from "../../lib/caseList";
import { formatDay } from "../../lib/format";
import {
  ListPriority,
  ListSeriousness,
  StatusBadge,
  TypeLabel,
} from "./badges";
import styles from "./cases.module.css";
import { ListStatus } from "./ListStatus";
import { ListToolbar } from "./ListToolbar";
import { Scope } from "./Scope";
import { useCaseList } from "./useCaseList";

const what = (r: EventRow) =>
  [r.substance, r.event].filter(Boolean).join(" · ") || "Not extracted";

const COLUMNS: Column<EventRow>[] = [
  {
    header: "ID",
    sortKey: "id",
    cell: (r) => <span className={styles.nowrap}>{caseNumber(r.id)}</span>,
  },
  {
    header: "Active substance · event",
    sortKey: "event",
    cell: (r) => (
      <TwoLine
        to={caseLink(r)}
        main={what(r)}
        sub={`${r.article_title} · ${journalName(r.journal_name)}`}
      />
    ),
  },
  {
    header: "Type",
    sortKey: "type",
    cell: (r) => <TypeLabel type={r.type} />,
  },
  {
    header: "Status",
    sortKey: "status",
    cell: (r) => <StatusBadge status={r.status} />,
  },
  {
    header: "Priority",
    sortKey: "priority",
    cell: (r) => <ListPriority value={r.priority} />,
  },
  {
    header: "Seriousness",
    sortKey: "seriousness",
    cell: (r) => <ListSeriousness value={r.seriousness} />,
  },
  {
    header: "Found · day zero",
    sortKey: "day_zero",
    cell: (r) => <span className={styles.nowrap}>{formatDay(r.day_zero)}</span>,
  },
  {
    header: "",
    cell: (r) => (
      <RowLink to={caseLink(r)} label={`Open ${caseNumber(r.id)}`} />
    ),
  },
];

export function EventsView() {
  const { params, data, error, server } = useCaseList("event", api.caseEvents);
  const first = data?.items[0];
  return (
    <>
      <Scope
        params={params}
        view="event"
        journal={first?.journal_name}
        article={first?.article_title}
      />
      <ListToolbar placeholder="Search by ID, substance, event or title…" />
      <ListStatus loaded={Boolean(data)} error={error} />
      {data && (
        <DataTable
          columns={COLUMNS}
          rows={data.items}
          rowKey={(r) => String(r.id)}
          summary={`Showing ${data.items.length} of ${data.total} events`}
          empty="No events match."
          server={server}
        />
      )}
    </>
  );
}
