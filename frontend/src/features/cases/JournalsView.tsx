import { Link } from "react-router";
import { Badge, type Tone } from "../../components/ui/Badge";
import { RowLink, TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import { groupCases, type CaseRecord, type Group } from "../../lib/cases";
import { formatDay } from "../../lib/format";

const articlesOf = (g: Group) =>
  new Set(g.records.map((r) => r.article.title)).size;
const openJournal = (g: Group) =>
  `/adverse-events?view=article&journal=${encodeURIComponent(g.key)}`;
const counted = (value: number, tone: Tone) =>
  value ? (
    <Badge tone={tone} dot={false}>
      {value}
    </Badge>
  ) : (
    <span className="muted">0</span>
  );

const COLUMNS: Column<Group>[] = [
  {
    header: "Journal",
    sort: (g) => g.key,
    cell: (g) => (
      <TwoLine to={openJournal(g)} main={g.key} sub={g.first.journal.kind} />
    ),
  },
  { header: "Articles", sort: articlesOf, cell: articlesOf },
  {
    header: "Events",
    sort: (g) => g.records.length,
    cell: (g) => <Link to={openJournal(g)}>{g.records.length}</Link>,
  },
  {
    header: "To be reviewed",
    sort: (g) => g.count("to_be_reviewed"),
    cell: (g) => counted(g.count("to_be_reviewed"), "accent"),
  },
  {
    header: "In progress",
    sort: (g) => g.count("in_progress"),
    cell: (g) => counted(g.count("in_progress"), "info"),
  },
  {
    header: "Approved",
    sort: (g) => g.count("approved"),
    cell: (g) => g.count("approved"),
  },
  {
    header: "Latest day zero",
    sort: (g) => g.latestDayZero,
    cell: (g) => formatDay(g.latestDayZero),
  },
  {
    header: "",
    cell: (g) => <RowLink to={openJournal(g)} label={`Open ${g.key}`} />,
  },
];

export function JournalsView({ records }: { records: CaseRecord[] }) {
  const groups = groupCases(records, (r) => r.journal.name);
  const { rows, toolbar } = useFilters(
    groups,
    "Search journals…",
    (g) => g.key,
  );
  return (
    <>
      <Toolbar {...toolbar} />
      <DataTable
        columns={COLUMNS}
        rows={rows}
        rowKey={(g) => g.key}
        summary={`Showing ${rows.length} of ${groups.length} journals`}
      />
    </>
  );
}
