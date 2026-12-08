import { RowLink, TwoLine } from "../../components/ui/Cells";
import { type Column } from "../../components/ui/DataTable";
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
import { ReportDownload } from "./ReportDownload";
import styles from "./cases.module.css";

const what = (r: EventRow) =>
  [r.substance, r.event].filter(Boolean).join(" · ") || "Not extracted";

/** The columns of an event list: the Adverse events page and the work queue of the dashboard. */
export const EVENT_COLUMNS: Column<EventRow>[] = [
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
    cell: (r) =>
      r.report_id ? (
        <ReportDownload caseId={String(r.id)} reportId={r.report_id} compact />
      ) : (
        <RowLink to={caseLink(r)} label={`Open ${caseNumber(r.id)}`} />
      ),
  },
];
