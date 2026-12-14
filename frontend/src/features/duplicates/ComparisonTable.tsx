import { Link } from "react-router";
import type { DuplicateDetail } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { recordName, type ComparisonRow, type Outcome } from "../../lib/pairs";

const TONES = {
  Same: ["danger", "git-compare"],
  Similar: ["warning", "half"],
  Different: ["neutral", "x-circle"],
  "Not compared": ["neutral", "circle"],
} as const satisfies Record<Outcome, readonly [string, string]>;

export function ComparisonTable({
  level,
  mainId,
  matchId,
  rows,
}: {
  level: DuplicateDetail["level"];
  mainId: number;
  matchId: number;
  rows: ComparisonRow[];
}) {
  const head = (label: string, id: number) => (
    <>
      <span className="caption">{label}</span>
      <br />
      {level === "case" ? (
        <Link to={`/adverse-events/${id}`}>{recordName(level, id)}</Link>
      ) : (
        recordName(level, id)
      )}
    </>
  );
  const columns: Column<ComparisonRow>[] = [
    { header: "Field", cell: (row) => <strong>{row.field}</strong> },
    {
      header: `${recordName(level, mainId)} (new)`,
      head: head("New case", mainId),
      cell: (row) => row.main || "Not recorded",
    },
    {
      header: `${recordName(level, matchId)} (match)`,
      head: head("Possible match", matchId),
      cell: (row) => row.match || "Not recorded",
    },
    {
      header: "Outcome",
      cell: (row) => (
        <Badge tone={TONES[row.outcome][0]} icon={TONES[row.outcome][1]}>
          {row.outcome}
        </Badge>
      ),
    },
  ];
  return (
    <DataTable columns={columns} rows={rows} rowKey={(row) => row.field} />
  );
}
