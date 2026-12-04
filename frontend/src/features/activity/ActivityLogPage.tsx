import { Badge } from "../../components/ui/Badge";
import { PendingButton } from "../../components/ui/Button";
import { TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import layout from "../../components/ui/Layout.module.css";
import { PageHeader } from "../../components/ui/PageHeader";
import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import { ACTIVITY, type Activity } from "../../mocks/activity";

const COLUMNS: Column<Activity>[] = [
  { header: "Time", sort: (a) => a.at, cell: (a) => a.time },
  { header: "User", sort: (a) => a.user, cell: (a) => a.user },
  {
    header: "Action",
    sort: (a) => a.action,
    cell: (a) => <TwoLine main={a.action} sub={a.detail} />,
  },
  { header: "Record", sort: (a) => a.record, cell: (a) => a.record },
  {
    header: "Result",
    cell: (a) =>
      a.result ? <Badge tone={a.result.tone}>{a.result.label}</Badge> : "—",
  },
  {
    header: "Run report",
    cell: (a) =>
      a.isRun && (
        <span className={layout.actions}>
          <PendingButton icon="download">Word</PendingButton>
          <PendingButton icon="download">JSON</PendingButton>
        </span>
      ),
  },
];

export function ActivityLogPage() {
  const { rows, toolbar } = useFilters(
    ACTIVITY,
    "Search actions, records or users…",
    (a) => `${a.action} ${a.detail} ${a.record} ${a.user}`,
    [
      { label: "User", of: (a) => a.user },
      { label: "Record", of: (a) => a.record },
      { label: "Result", of: (a) => a.result?.label ?? "—" },
    ],
  );
  return (
    <>
      <PageHeader
        title="Activity log"
        description="Every action is recorded with the user who performed it. Each crawler run is one row."
        actions={<PendingButton icon="download">Export log</PendingButton>}
      />
      <Toolbar {...toolbar} />
      <DataTable
        columns={COLUMNS}
        rows={rows}
        rowKey={(a) => a.at}
        summary={`Showing ${rows.length} of ${ACTIVITY.length} entries · newest first`}
      />
    </>
  );
}
