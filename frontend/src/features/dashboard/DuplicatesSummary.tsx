import { useCallback } from "react";
import { Link } from "react-router";
import { api } from "../../api/client";
import { ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorText } from "../../components/ui/ErrorText";
import { useResource } from "../../components/useResource";
import { caseNumber } from "../../lib/caseList";
import type { DashboardInfo } from "../../lib/dashboard";
import { percent } from "../../lib/pairs";
import styles from "./dashboard.module.css";

export function DuplicatesSummary({ data }: { data: DashboardInfo }) {
  const load = useCallback(() => api.duplicates("page_size=5"), []);
  const pairs = useResource(load);
  const { duplicates } = data;
  return (
    <Card
      title="Duplicates to verify"
      aside={<Link to="/duplicates">View all</Link>}
    >
      <p className="muted">
        {duplicates.article} article pairs · {duplicates.case} case pairs ·{" "}
        {data.cases_awaiting_duplicate_review} cases awaiting review
        {duplicates.late > 0 && (
          <>
            {" · "}
            <Link to="/duplicates?late=true">{duplicates.late} late</Link>
          </>
        )}
      </p>
      <ErrorText>{pairs.error}</ErrorText>
      {pairs.data?.items.length === 0 && (
        <p className="muted">All possible duplicates have a decision.</p>
      )}
      {pairs.data?.items.map((pair) => {
        const name = (id: number) =>
          pair.level === "case" ? caseNumber(id) : `Article ${id}`;
        return (
          <div key={`${pair.level}:${pair.id}`} className={styles.row}>
            <span>
              <span className={styles.title}>
                {name(pair.left_id)} · {name(pair.right_id)}
              </span>
              <span className="muted">
                {pair.level === "case" ? "Case pair" : "Article pair"}
                {percent(pair.similarity) !== null &&
                  ` · ${percent(pair.similarity)}% similar`}
              </span>
            </span>
            <ButtonLink to={`/duplicates/${pair.level}/${pair.id}`}>
              Compare
            </ButtonLink>
          </div>
        );
      })}
    </Card>
  );
}
