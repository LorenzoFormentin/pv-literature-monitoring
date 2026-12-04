import { RowLink, TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import {
  casePath,
  STATUS_LABELS,
  TYPE_LABELS,
  type CaseRecord,
} from "../../lib/cases";
import { formatDay } from "../../lib/format";
import { PriorityBadge, SeriousBadge, StatusBadge, TypeLabel } from "./badges";
import styles from "./cases.module.css";

const RANK = { High: 0, Medium: 1, Low: 2 };

const COLUMNS: Column<CaseRecord>[] = [
  {
    header: "ID",
    sort: (r) => r.id,
    cell: (r) => <span className={styles.nowrap}>{r.id}</span>,
  },
  {
    header: "Active substance · event",
    sort: (r) => `${r.substance} ${r.event}`,
    cell: (r) => (
      <TwoLine
        to={casePath(r)}
        main={`${r.substance} · ${r.event}`}
        sub={`${r.article.title} · ${r.journal.name}`}
      />
    ),
  },
  {
    header: "Type",
    sort: (r) => TYPE_LABELS[r.type],
    cell: (r) => <TypeLabel type={r.type} />,
  },
  {
    header: "Status",
    sort: (r) => STATUS_LABELS[r.status],
    cell: (r) => <StatusBadge status={r.status} />,
  },
  {
    header: "Priority",
    sort: (r) => (r.priority ? RANK[r.priority] : 3),
    cell: (r) => <PriorityBadge priority={r.priority} />,
  },
  {
    header: "Seriousness",
    sort: (r) => (r.serious ? 0 : 1),
    cell: (r) => <SeriousBadge serious={r.serious} />,
  },
  {
    header: "Found · day zero",
    sort: (r) => r.dayZero,
    cell: (r) => <span className={styles.nowrap}>{formatDay(r.dayZero)}</span>,
  },
  {
    header: "",
    cell: (r) => <RowLink to={casePath(r)} label={`Open ${r.id}`} />,
  },
];

export function EventsTable({
  records,
  summary,
}: {
  records: CaseRecord[];
  summary: string;
}) {
  return (
    <DataTable
      columns={COLUMNS}
      rows={records}
      rowKey={(r) => r.id}
      summary={summary}
      empty="No records match."
    />
  );
}
