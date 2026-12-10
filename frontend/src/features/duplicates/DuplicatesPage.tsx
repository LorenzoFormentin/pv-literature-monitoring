import { useCallback } from "react";
import { useSearchParams } from "react-router";
import { api, type DuplicateRow } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { Button, ButtonLink } from "../../components/ui/Button";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { ErrorText } from "../../components/ui/ErrorText";
import { PageHeader } from "../../components/ui/PageHeader";
import { useResource } from "../../components/useResource";
import { caseNumber } from "../../lib/caseList";
import { similarityText } from "../../lib/duplicateSimilarity";
import { DuplicateFilters } from "./DuplicateFilters";

function recordName(level: DuplicateRow["level"], id: number) {
  return level === "case" ? caseNumber(id) : `Article ${id}`;
}

const columns: Column<DuplicateRow>[] = [
  {
    header: "Level",
    cell: (row) => (
      <Badge dot={false}>{row.level === "case" ? "Case" : "Article"}</Badge>
    ),
  },
  {
    header: "Record",
    cell: (row) => (
      <>
        {recordName(row.level, row.left_id)} · {row.left_title}
      </>
    ),
  },
  {
    header: "Possible match",
    cell: (row) => (
      <>
        {recordName(row.level, row.right_id)} · {row.right_title}
      </>
    ),
  },
  {
    header: "Evidence",
    cell: (row) => {
      if (row.level === "case")
        return row.case_weighted_score == null
          ? "Weighted score unavailable"
          : `Weighted ${row.case_weighted_score.toFixed(3)}`;
      const exact = row.article_exact_criteria?.filter(Boolean).join(", ");
      const cosine = row.article_semantic_cosine;
      return (
        [
          exact && `Exact (${exact})`,
          cosine != null && `Cosine ${cosine.toFixed(3)}`,
        ]
          .filter(Boolean)
          .join(" · ") || "Evidence unavailable"
      );
    },
  },
  {
    header: "Similarity",
    cell: similarityText,
  },
  {
    header: "Detected",
    cell: (row) => (
      <>
        {row.detected_at ? `${row.detected_at.slice(0, 10)} UTC` : "Unknown"}
        {row.late && <> · Late</>}
      </>
    ),
  },
  {
    header: "",
    cell: (row) => (
      <ButtonLink
        variant="ghost"
        icon="git-compare"
        to={`/duplicates/${row.level}/${row.id}`}
      >
        Compare
      </ButtonLink>
    ),
  },
];

export function DuplicatesPage() {
  const [params, setParams] = useSearchParams();
  const query = params.toString();
  const counts = useResource(api.duplicateCounts).data;
  const setFilter = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page") next.delete("page");
    setParams(next, { replace: true });
  };

  return (
    <>
      <PageHeader
        title="Duplicates"
        description="Review possible matches between publications and between cases."
      />
      <p>
        To be reviewed{counts && ` · ${counts.pending}`}
        {counts &&
          ` (${counts.article} article pairs, ${counts.case} case pairs)`}
      </p>
      {!!counts?.reviewed_with_new_evidence && (
        <p role="status">
          {counts.reviewed_with_new_evidence} reviewed pairs have new evidence.
        </p>
      )}
      <DuplicateFilters
        params={params}
        setFilter={setFilter}
        reset={() => setParams({})}
      />
      <CandidateResults
        key={query}
        query={query}
        onPage={(page) => setFilter("page", String(page))}
      />
    </>
  );
}

function CandidateResults({
  query,
  onPage,
}: {
  query: string;
  onPage: (page: number) => void;
}) {
  const load = useCallback(() => api.duplicates(query), [query]);
  const { data, error, reload } = useResource(load);
  return (
    <>
      <ErrorText>{error}</ErrorText>
      {error && <Button onClick={() => void reload()}>Retry</Button>}
      {!data && !error && <p role="status">Loading candidates…</p>}
      {data && (
        <DataTable
          columns={columns}
          rows={data.items}
          rowKey={(row) => `${row.level}:${row.id}`}
          summary={`Showing ${data.items.length} of ${data.total} pending pairs`}
          empty="No pending candidates match these filters."
          server={{
            sort: "detected_at",
            direction: "desc",
            onSort: () => undefined,
            page: data.page,
            pages: Math.ceil(data.total / data.page_size),
            onPage,
          }}
        />
      )}
    </>
  );
}
