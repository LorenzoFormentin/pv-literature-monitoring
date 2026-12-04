import { useState } from "react";
import { Badge, type Tone } from "../../components/ui/Badge";
import { ButtonLink, PendingButton } from "../../components/ui/Button";
import { TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { PageHeader } from "../../components/ui/PageHeader";
import { Tabs } from "../../components/ui/Tabs";
import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import type { CaseRecord } from "../../lib/cases";
import { formatDay } from "../../lib/format";
import { CASES } from "../../mocks/cases";
import { DUPLICATES, type Duplicate } from "../../mocks/duplicates";
import { PriorityBadge, SeriousBadge } from "../cases/badges";

type Row = Duplicate & { record: CaseRecord };
const ROWS: Row[] = DUPLICATES.map((d) => ({
  ...d,
  record: CASES.find((c) => c.id === d.id)!,
}));
const TONES: Record<Duplicate["similarity"], Tone> = {
  High: "info",
  Medium: "neutral",
  Low: "neutral",
};

const COLUMNS: Column<Row>[] = [
  { header: "ID", sort: (r) => r.id, cell: (r) => r.id },
  {
    header: "Active substance · event",
    sort: (r) => r.record.substance,
    cell: (r) => `${r.record.substance} · ${r.record.event}`,
  },
  {
    header: "Possible match",
    sort: (r) => r.match,
    cell: (r) => <TwoLine main={r.match} sub={r.matchNote} />,
  },
  {
    header: "Similarity",
    sort: (r) => r.similarity,
    cell: (r) => <Badge tone={TONES[r.similarity]}>{r.similarity}</Badge>,
  },
  {
    header: "Priority",
    cell: (r) => <PriorityBadge priority={r.record.priority} />,
  },
  {
    header: "Seriousness",
    cell: (r) => <SeriousBadge serious={r.record.serious} />,
  },
  {
    header: "Day zero",
    sort: (r) => r.record.dayZero,
    cell: (r) => formatDay(r.record.dayZero),
  },
  {
    header: "",
    cell: (r) => (
      <ButtonLink variant="ghost" icon="git-compare" to={`/duplicates/${r.id}`}>
        Compare
      </ButtonLink>
    ),
  },
];

export function DuplicatesPage() {
  const [tab, setTab] = useState("review");
  const inTab = tab === "review" ? ROWS : [];
  const { rows, toolbar } = useFilters(
    inTab,
    "Search by ID, substance, event or match…",
    (r) => `${r.id} ${r.match} ${r.record.substance} ${r.record.event}`,
    [{ label: "Similarity", of: (r) => r.similarity }],
  );
  const tabs = [
    { value: "review", label: `To be reviewed · ${ROWS.length}` },
    { value: "confirmed", label: "Confirmed duplicates · 0" },
    { value: "rejected", label: "Not duplicates · 0" },
  ];
  return (
    <>
      <PageHeader
        title="Duplicates"
        description="Records that may match a case already in the system. You decide whether they are the same case."
        actions={<PendingButton icon="download">Export</PendingButton>}
      />
      <Tabs options={tabs} value={tab} onChange={setTab} />
      <Toolbar {...toolbar} />
      <DataTable
        columns={COLUMNS}
        rows={rows}
        rowKey={(r) => r.id}
        summary={`Showing ${rows.length} of ${inTab.length} records`}
      />
      <p className="caption">
        Similarity combines rules on key fields, semantic similarity and a model
        explanation. The final decision is always yours and is saved in the
        activity log.
      </p>
    </>
  );
}
