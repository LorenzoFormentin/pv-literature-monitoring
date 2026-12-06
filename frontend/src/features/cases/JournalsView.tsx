import { Link } from "react-router";
import { api } from "../../api/client";
import { Badge, type Tone } from "../../components/ui/Badge";
import { RowLink, TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import {
  journalName,
  kindLabel,
  noJournal,
  type JournalRow,
} from "../../lib/caseList";
import { formatDay } from "../../lib/format";
import { ListStatus } from "./ListStatus";
import { ListToolbar } from "./ListToolbar";
import { useCaseList } from "./useCaseList";

const openJournal = (j: JournalRow) =>
  `/adverse-events?view=article&journal_id=${j.journal_id ?? noJournal}`;
const counted = (value: number, tone: Tone) =>
  value ? (
    <Badge tone={tone} dot={false}>
      {value}
    </Badge>
  ) : (
    <span className="muted">0</span>
  );

const COLUMNS: Column<JournalRow>[] = [
  {
    header: "Journal",
    sortKey: "name",
    cell: (j) => (
      <TwoLine
        to={openJournal(j)}
        main={journalName(j.name)}
        sub={kindLabel(j.source_type, j.access_type, j.mixed_kinds)}
      />
    ),
  },
  { header: "Articles", sortKey: "articles", cell: (j) => j.articles },
  {
    header: "Events",
    sortKey: "events",
    cell: (j) => <Link to={openJournal(j)}>{j.events}</Link>,
  },
  {
    header: "To be reviewed",
    sortKey: "to_be_reviewed",
    cell: (j) => counted(j.statuses.to_be_reviewed, "accent"),
  },
  {
    header: "In progress",
    sortKey: "in_progress",
    cell: (j) => counted(j.statuses.in_progress, "info"),
  },
  {
    header: "Approved",
    sortKey: "approved",
    cell: (j) => j.statuses.approved,
  },
  {
    header: "Latest day zero",
    sortKey: "latest_day_zero",
    cell: (j) => formatDay(j.latest_day_zero),
  },
  {
    header: "",
    cell: (j) => (
      <RowLink to={openJournal(j)} label={`Open ${journalName(j.name)}`} />
    ),
  },
];

export function JournalsView() {
  const { data, error, server, reload } = useCaseList(
    "journal",
    api.caseJournals,
  );
  return (
    <>
      <ListToolbar placeholder="Search journals…" />
      <ListStatus
        loaded={Boolean(data)}
        error={error}
        onRetry={() => void reload()}
      />
      {data && (
        <DataTable
          columns={COLUMNS}
          rows={data.items}
          rowKey={(j) => String(j.journal_id ?? noJournal)}
          summary={`Showing ${data.items.length} of ${data.total} journals`}
          empty="No journals match."
          server={server}
        />
      )}
    </>
  );
}
