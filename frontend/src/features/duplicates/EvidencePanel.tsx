import { Card } from "../../components/ui/Card";
import { DataTable, type Column } from "../../components/ui/DataTable";
import type { DuplicateEvidence } from "../../api/client";

type Parameter = {
  code: string;
  similarity: string;
  weight: string;
  outcome: string;
  contribution: string;
  states: string;
};
const columns: Column<Parameter>[] = [
  { header: "Parameter", cell: (item) => item.code },
  { header: "Similarity", cell: (item) => item.similarity },
  { header: "Weight", cell: (item) => item.weight },
  { header: "Contribution", cell: (item) => item.contribution },
  { header: "Match", cell: (item) => item.outcome },
  { header: "Input states", cell: (item) => item.states },
];

function label(value: unknown): string {
  if (typeof value === "number") return String(Number(value.toFixed(5)));
  if (typeof value === "string") return value.replaceAll("_", " ");
  return "—";
}

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

export function EvidencePanel({ evidence }: { evidence?: DuplicateEvidence }) {
  if (!evidence)
    return (
      <Card title="Evidence">
        <p>No recorded evidence is available.</p>
      </Card>
    );
  const details = evidence.details;
  const parameters = Object.entries(record(details.parameters)).map(
    ([code, value]) => {
      const row = record(value);
      return {
        code: label(code),
        similarity: label(row.similarity),
        weight: label(row.weight),
        outcome: label(row.outcome),
        contribution: label(row.contribution),
        states: Array.isArray(row.states)
          ? row.states.map(label).join(" / ")
          : "—",
      };
    },
  );
  return (
    <Card title="System explanation and evidence">
      <p>
        Recorded{" "}
        {evidence.recorded_at
          ? `${evidence.recorded_at.slice(0, 10)} UTC`
          : "at an unknown date"}
        . Origin {evidence.origin_id}
        {evidence.search_run_id !== null &&
          ` · Search ${evidence.search_run_id}`}
        .
      </p>
      <p>
        Input compatibility {label(evidence.compatibility)}
        {evidence.compatibility_scope && ` · ${evidence.compatibility_scope}`}.
      </p>
      <p>
        Historical values are shown only when recorded. The comparison above
        shows current records.
      </p>
      {evidence.method === "article_exact" && <p>{label(details.reason)}</p>}
      {evidence.method === "article_semantic" && (
        <p>
          Semantic cosine {label(details.cosine ?? details.score)} · threshold{" "}
          {label(details.threshold)} · mode {label(details.composition)}
        </p>
      )}
      {evidence.method === "case_weighted" && (
        <>
          <p>
            Weighted score {label(details.score)} · threshold{" "}
            {label(details.threshold)} · weighted coverage{" "}
            {label(details.coverage)} · comparable parameters{" "}
            {label(details.comparable_count)}
          </p>
          <DataTable
            columns={columns}
            rows={parameters}
            rowKey={(row) => row.code}
          />
          {evidence.explanations.length === 0 && (
            <p>No explanation has been recorded.</p>
          )}
          {evidence.explanations.map((item) => (
            <p key={item.id}>
              Model explanation ({item.prompt_version}) · {label(item.status)}
              {item.text && ` · ${item.text}`}
              {item.completed_at && ` · ${item.completed_at.slice(0, 10)} UTC`}
            </p>
          ))}
        </>
      )}
      <details>
        <summary>Evidence provenance and references</summary>
        <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
          {JSON.stringify(details, null, 2)}
        </pre>
      </details>
    </Card>
  );
}
