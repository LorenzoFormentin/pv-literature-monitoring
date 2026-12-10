import { useCallback, useState } from "react";
import { Link, Navigate, useParams } from "react-router";
import { api } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { ErrorText } from "../../components/ui/ErrorText";
import { SelectField } from "../../components/ui/Field";
import { PageHeader } from "../../components/ui/PageHeader";
import { useResource } from "../../components/useResource";
import { caseNumber, isRealCaseId } from "../../lib/caseList";
import detailStyles from "../cases/detail/detail.module.css";
import { NotFoundPage } from "../NotFoundPage";
import { ComparisonTable } from "./ComparisonTable";
import { DecisionPanel } from "./DecisionPanel";
import { EvidencePanel } from "./EvidencePanel";
import { ScoreCard } from "./ScoreCard";

const back = { to: "/duplicates", label: "Duplicates" };
const responsibilityReason = {
  approved_reference: "The other case is approved.",
  historical_reference:
    "The other case was created in an earlier, completed search.",
  same_creation_run: "Both cases were created in the same search.",
  ambiguous_creation_provenance:
    "Creation provenance is ambiguous, so both open cases await review.",
  both_approved: "Both cases are approved and their approvals are protected.",
  not_pending: "",
};
function ComparisonView({
  level,
  id,
}: {
  level: "article" | "case";
  id: number;
}) {
  const load = useCallback(() => api.duplicateDetail(level, id), [level, id]);
  const historyLoad = useCallback(
    () => api.duplicateHistory(level, id),
    [level, id],
  );
  const { data, error, reload } = useResource(load);
  const history = useResource(historyLoad);
  const [selected, setSelected] = useState("");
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

  const { left, right } = data;
  const record = (item: typeof left) =>
    level === "case" ? caseNumber(item.id) : `Article ${item.id}`;
  const evidence =
    data.evidence.find((item) => item.id === selected) ?? data.evidence[0];
  return (
    <>
      <PageHeader
        title={`Possible duplicate · ${record(left)} and ${record(right)}`}
        back={back}
        badges={<Badge>{data.state.replaceAll("_", " ")}</Badge>}
      />
      <ErrorText>{error}</ErrorText>
      {data.responsibility && data.state === "pending" && (
        <p>
          {data.responsibility.blocked_case_ids.length > 0 &&
            `${data.responsibility.blocked_case_ids.map(caseNumber).join(" and ")} await duplicate review. `}
          {responsibilityReason[data.responsibility.reason]}
        </p>
      )}
      {(data.late || data.has_new_evidence) && (
        <p>
          {data.late && "Detected after the cutoff. "}
          {data.has_new_evidence &&
            "New evidence has been recorded since the decision."}
        </p>
      )}
      {data.state === "unavailable" && (
        <p>
          An endpoint has been excluded. This pair remains in the historical
          record.
        </p>
      )}
      <p>
        {data.comparison
          .map(
            (item) =>
              `${record(item.record_id === left.id ? left : right)}: ${item.status.replaceAll("_", " ")}`,
          )
          .join(" · ")}
      </p>
      {data.evidence.length > 1 && (
        <SelectField
          label="Recorded evidence"
          value={evidence?.id ?? ""}
          onChange={(event) => setSelected(event.target.value)}
        >
          {data.evidence.map((item, index) => (
            <option key={item.id} value={item.id}>
              {index + 1} · {item.method.replaceAll("_", " ")} ·{" "}
              {item.recorded_at ?? "Date unknown"}
            </option>
          ))}
        </SelectField>
      )}
      <div className={detailStyles.grid}>
        <div className={detailStyles.column}>
          <ComparisonTable detail={data} evidence={evidence} />
          <details>
            <summary>System explanation and evidence</summary>
            <EvidencePanel evidence={evidence} />
          </details>
        </div>
        <aside className={detailStyles.column} aria-label="Decision">
          <ScoreCard level={level} evidence={evidence} />
          <DecisionPanel
            detail={data}
            evidenceId={evidence?.id}
            onChanged={async () => {
              await Promise.all([reload(), history.reload()]);
            }}
          />
        </aside>
      </div>
      {history.error && <ErrorText>{history.error}</ErrorText>}
      {!!history.data?.items.length && (
        <Card title="Decision history">
          {history.data.items.map((item) => (
            <p key={item.id}>
              {item.outcome} · {item.actor_role} · {item.created_at} ·{" "}
              {item.justification}
            </p>
          ))}
        </Card>
      )}
      {(data.related_candidate_ids.length > 0 ||
        data.related_other_level_ids.length > 0) && (
        <Card title="Related pairs">
          <ul>
            {data.related_candidate_ids.map((candidate) => (
              <li key={candidate}>
                <Link to={`/duplicates/${level}/${candidate}`}>
                  {" "}
                  {level} pair {candidate}
                </Link>
              </li>
            ))}
            {data.related_other_level_ids.map((candidate) => {
              const other = level === "case" ? "article" : "case";
              return (
                <li key={`${other}:${candidate}`}>
                  <Link to={`/duplicates/${other}/${candidate}`}>
                    {other} pair {candidate}
                  </Link>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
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
