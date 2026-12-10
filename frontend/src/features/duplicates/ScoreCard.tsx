import type { DuplicateDetail, DuplicateEvidence } from "../../api/client";
import { Card } from "../../components/ui/Card";
import { parametersOf, whyMatched } from "../../lib/comparison";
import styles from "./Duplicates.module.css";

export function ScoreCard({
  level,
  evidence,
}: {
  level: DuplicateDetail["level"];
  evidence?: DuplicateEvidence;
}) {
  const details = (evidence?.details ?? {}) as Record<string, unknown>;
  const score =
    level === "case" ? details.score : (details.cosine ?? details.score);
  const why =
    evidence?.method === "article_exact"
      ? String(details.reason ?? "").replaceAll("_", " ")
      : whyMatched(parametersOf(details));
  return (
    <Card title="Weighted similarity">
      <p className={styles.score}>
        {typeof score === "number"
          ? `${Math.round(score * 100)}%`
          : "Not available"}
      </p>
      {typeof score !== "number" && (
        <p className="muted">No weighted score was recorded for this pair.</p>
      )}
      <h3>Why the system matched them</h3>
      <p>{why || "No explanation was recorded."}</p>
    </Card>
  );
}
