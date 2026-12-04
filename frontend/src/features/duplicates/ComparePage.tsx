import { useParams } from "react-router";
import { Badge, type Tone } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { DataTable, type Column } from "../../components/ui/DataTable";
import layout from "../../components/ui/Layout.module.css";
import { PageHeader } from "../../components/ui/PageHeader";
import {
  COMPARISONS,
  DUPLICATES,
  type Comparison,
} from "../../mocks/duplicates";
import { NotFoundPage } from "../NotFoundPage";
import { StatusBadge } from "../cases/badges";
import { DecisionPanel } from "./DecisionPanel";

type Field = Comparison["fields"][number];
const TONES: Record<Field["match"], Tone> = {
  Same: "success",
  Similar: "warning",
  Different: "neutral",
};

const columns = (left: string, right: string): Column<Field>[] => [
  { header: "Field", cell: (f) => <strong>{f.field}</strong> },
  { header: `${left} · new`, cell: (f) => f.left },
  { header: right, cell: (f) => f.right },
  { header: "Weight", cell: (f) => f.weight },
  {
    header: "Match",
    cell: (f) => (
      <Badge tone={TONES[f.match]} dot={f.match !== "Different"}>
        {f.match}
      </Badge>
    ),
  },
];

export function ComparePage() {
  const { id = "" } = useParams();
  const duplicate = DUPLICATES.find((d) => d.id === id);
  if (!duplicate) return <NotFoundPage what="This possible duplicate" />;
  const comparison = COMPARISONS[id];
  const back = { to: "/duplicates", label: "Duplicates" };
  const title = `Possible duplicate: ${id} and ${duplicate.match}`;
  if (!comparison)
    return (
      <PageHeader
        back={back}
        title={title}
        description="The sample data compares AE-0029 only."
      />
    );
  return (
    <>
      <PageHeader
        back={back}
        title={title}
        badges={
          <>
            <StatusBadge status="to_be_reviewed" />
            <Badge dot={false}>
              Similarity: {duplicate.similarity.toLowerCase()}
            </Badge>
          </>
        }
      />
      <DataTable
        columns={columns(
          id,
          `${duplicate.match} · ${duplicate.matchNote.split(" · ")[0].toLowerCase()}`,
        )}
        rows={comparison.fields}
        rowKey={(f) => f.field}
      />
      <div className={layout.split}>
        <Card title="System explanation">
          <p className="muted">{comparison.explanation}</p>
          <p className="caption">{comparison.method}</p>
        </Card>
        <DecisionPanel key={id} />
      </div>
    </>
  );
}
