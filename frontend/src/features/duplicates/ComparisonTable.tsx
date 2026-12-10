import { Link } from "react-router";
import type { DuplicateDetail, DuplicateEvidence } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { caseNumber, SERIOUSNESS_LABELS } from "../../lib/caseList";
import { OUTCOMES, parametersOf, type Parameter } from "../../lib/comparison";

type Row = {
  field: string;
  left: string | null;
  right: string | null;
  evidence?: Parameter;
};

function rows(detail: DuplicateDetail, parameters: Parameter[]): Row[] {
  const { left, right } = detail;
  const head: Row[] = [
    { field: "Publication", left: left.title, right: right.title },
    {
      field: "Authors",
      left: left.authors.join(", "),
      right: right.authors.join(", "),
    },
    { field: "DOI", left: left.doi, right: right.doi },
    { field: "Source", left: left.source, right: right.source },
  ];
  const labels = new Map(
    [...left.fields, ...right.fields].map((item) => [item.key, item.label]),
  );
  const value = (side: typeof left, key: string) => {
    const text = side.fields.find((item) => item.key === key)?.value ?? null;
    return key === "seriousness" && text
      ? (SERIOUSNESS_LABELS[text as keyof typeof SERIOUSNESS_LABELS] ?? text)
      : text;
  };
  return [
    ...head,
    ...[...labels].map(([key, label]) => ({
      field: label,
      left: value(left, key),
      right: value(right, key),
      evidence: parameters.find((p) => p.code === key),
    })),
  ];
}

export function ComparisonTable({
  detail,
  evidence,
}: {
  detail: DuplicateDetail;
  evidence?: DuplicateEvidence;
}) {
  const parameters = parametersOf(evidence?.details);
  const side = (item: DuplicateDetail["left"]) =>
    detail.level === "case" ? (
      <Link to={`/adverse-events/${item.id}`}>{caseNumber(item.id)}</Link>
    ) : (
      `Article ${item.id}`
    );
  const name = (item: DuplicateDetail["left"]) =>
    detail.level === "case" ? caseNumber(item.id) : `Article ${item.id}`;
  const columns: Column<Row>[] = [
    { header: "Field", cell: (row) => row.field },
    {
      header: name(detail.left),
      cell: (row) => row.left || "Not recorded",
    },
    {
      header: name(detail.right),
      cell: (row) => row.right || "Not recorded",
    },
    {
      header: "Weight",
      cell: (row) =>
        typeof row.evidence?.weight === "number" ? row.evidence.weight : "—",
    },
    {
      header: "Outcome",
      cell: (row) => {
        const outcome = row.evidence && OUTCOMES[row.evidence.outcome];
        return outcome ? (
          <Badge tone={outcome.tone}>{outcome.label}</Badge>
        ) : (
          "—"
        );
      },
    },
  ];
  return (
    <>
      <p>
        {side(detail.left)} compared with {side(detail.right)}
      </p>
      <DataTable
        columns={columns}
        rows={rows(detail, parameters)}
        rowKey={(row) => row.field}
      />
    </>
  );
}
