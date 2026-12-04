import { Badge } from "../../components/ui/Badge";
import { RowLink, TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import {
  casePath,
  groupCases,
  STATUS_LABELS,
  type CaseRecord,
  type CaseStatus,
  type Group,
} from "../../lib/cases";
import { formatDay } from "../../lib/format";
import styles from "./cases.module.css";
import { RECORD_FILTERS as F } from "./recordFilters";

const SHOWN: [CaseStatus, "accent" | "info" | "success"][] = [
  ["to_be_reviewed", "accent"],
  ["in_progress", "info"],
  ["approved", "success"],
];
const openArticle = (g: Group) =>
  g.records.length === 1
    ? casePath(g.first)
    : `/adverse-events?view=event&article=${encodeURIComponent(g.key)}`;

function Statuses({ group }: { group: Group }) {
  return (
    <span className={styles.badges}>
      {SHOWN.filter(([status]) => group.count(status)).map(([status, tone]) => (
        <Badge key={status} tone={tone}>
          {group.count(status)} {STATUS_LABELS[status].toLowerCase()}
        </Badge>
      ))}
    </span>
  );
}

const COLUMNS: Column<Group>[] = [
  {
    header: "Article",
    sort: (g) => g.key,
    cell: (g) => (
      <TwoLine
        to={openArticle(g)}
        main={g.key}
        sub={`${g.first.article.authors} · ${g.first.article.year}`}
      />
    ),
  },
  {
    header: "Journal",
    sort: (g) => g.first.journal.name,
    cell: (g) => g.first.journal.name,
  },
  {
    header: "Events",
    sort: (g) => g.records.length,
    cell: (g) => g.records.length,
  },
  { header: "Status of events", cell: (g) => <Statuses group={g} /> },
  {
    header: "Latest day zero",
    sort: (g) => g.latestDayZero,
    cell: (g) => (
      <span className={styles.nowrap}>{formatDay(g.latestDayZero)}</span>
    ),
  },
  {
    header: "",
    cell: (g) => <RowLink to={openArticle(g)} label={`Open ${g.key}`} />,
  },
];

export function ArticlesView({ records }: { records: CaseRecord[] }) {
  const groups = groupCases(records, (r) => r.article.title);
  const { rows, toolbar } = useFilters(
    groups,
    "Search by title, author or journal…",
    (g) => `${g.key} ${g.first.article.authors} ${g.first.journal.name}`,
    [{ label: F.year.label, of: (g) => F.year.of(g.first) }],
  );
  return (
    <>
      <Toolbar {...toolbar} />
      <DataTable
        columns={COLUMNS}
        rows={rows}
        rowKey={(g) => g.key}
        summary={`Showing ${rows.length} of ${groups.length} articles`}
      />
    </>
  );
}
