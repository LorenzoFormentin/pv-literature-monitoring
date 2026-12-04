import { Badge } from "../../components/ui/Badge";
import { PendingButton } from "../../components/ui/Button";
import { ExternalLink } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import layout from "../../components/ui/Layout.module.css";
import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import { SOURCES } from "../../mocks/settings";

type Source = (typeof SOURCES)[number];

const COLUMNS: Column<Source>[] = [
  {
    header: "Source",
    sort: (s) => s.name,
    cell: (s) => <strong>{s.name}</strong>,
  },
  { header: "Type", sort: (s) => s.type, cell: (s) => s.type },
  {
    header: "Access link",
    cell: (s) => (
      <ExternalLink href={`https://${s.link}`}>{s.link}</ExternalLink>
    ),
  },
  {
    header: "Access",
    sort: (s) => s.access,
    cell: (s) => <Badge dot={false}>{s.access}</Badge>,
  },
  {
    header: "Last check",
    cell: (s) => (
      <Badge
        tone={s.ok ? "success" : "danger"}
      >{`${s.ok ? "OK" : "Failed"} · ${s.day}`}</Badge>
    ),
  },
];

export function SourcesPage() {
  const { rows, toolbar } = useFilters(
    SOURCES,
    "Search sources…",
    (s) => `${s.name} ${s.link}`,
    [
      { label: "Type", of: (s) => s.type },
      { label: "Access", of: (s) => s.access },
    ],
  );
  return (
    <>
      <div className={layout.actions}>
        <PendingButton variant="primary" icon="plus">
          Add source
        </PendingButton>
      </div>
      <Toolbar {...toolbar} />
      <DataTable
        columns={COLUMNS}
        rows={rows}
        rowKey={(s) => s.name}
        summary={`Showing ${rows.length} of ${SOURCES.length} sources`}
      />
      <p className="caption">
        Each source is checked at every crawler run. Licence terms are recorded
        per source.
      </p>
    </>
  );
}
