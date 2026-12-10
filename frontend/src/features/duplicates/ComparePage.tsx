import { useCallback } from "react";
import { Navigate, useParams } from "react-router";
import { api } from "../../api/client";
import { ErrorText } from "../../components/ui/ErrorText";
import { PageHeader } from "../../components/ui/PageHeader";
import { useResource } from "../../components/useResource";
import { isRealCaseId } from "../../lib/caseList";
import { comparisonRows, recordName } from "../../lib/pairs";
import { ListPriority, ListSeriousness, StatusBadge } from "../cases/badges";
import detailStyles from "../cases/detail/detail.module.css";
import { NotFoundPage } from "../NotFoundPage";
import { ComparisonTable } from "./ComparisonTable";
import { DecisionBanner } from "./DecisionBanner";
import { DecisionPanel } from "./DecisionPanel";
import { ScoreCard } from "./ScoreCard";

const back = { to: "/duplicates", label: "Duplicates" };

function ComparisonView({
  level,
  id,
}: {
  level: "article" | "case";
  id: number;
}) {
  const load = useCallback(() => api.duplicateDetail(level, id), [level, id]);
  const { data, error, reload } = useResource(load);
  if (!data)
    return (
      <>
        <PageHeader title="Possible duplicate" back={back} />
        {error ? (
          <ErrorText>{error}</ErrorText>
        ) : (
          <p role="status">Loading comparison…</p>
        )}
      </>
    );

  const first = data.origin_id !== data.right.id;
  const main = first ? data.left : data.right;
  const match = first ? data.right : data.left;
  const rows = comparisonRows(level, main, match);
  const record = main.case;
  return (
    <>
      <PageHeader
        back={back}
        title={`Compare ${recordName(level, main.id)} with ${recordName(level, match.id)}`}
        badges={
          record && (
            <>
              <StatusBadge status={record.status} />
              {record.priority && (
                <ListPriority value={record.priority} suffix=" priority" />
              )}
              <ListSeriousness value={record.seriousness} />
            </>
          )
        }
      />
      <ErrorText>{error}</ErrorText>
      <DecisionBanner detail={data} />
      <div className={detailStyles.grid}>
        <div className={detailStyles.column}>
          <ComparisonTable
            level={level}
            mainId={main.id}
            matchId={match.id}
            rows={rows}
          />
        </div>
        <aside className={detailStyles.column} aria-label="Decision">
          <ScoreCard
            similarity={data.similarity}
            rows={rows}
            evidence={data.evidence[0]}
          />
          <DecisionPanel detail={data} onChanged={reload} />
        </aside>
      </div>
    </>
  );
}

export function ComparePage() {
  const { id, level } = useParams();
  if (!isRealCaseId(id)) return <NotFoundPage what="This possible duplicate" />;
  if (!level) return <Navigate replace to={`/duplicates?case_id=${id}`} />;
  if (level !== "article" && level !== "case")
    return <NotFoundPage what="This possible duplicate" />;
  return (
    <ComparisonView key={`${level}:${id}`} level={level} id={Number(id)} />
  );
}
