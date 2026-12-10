import type { DuplicateEvidence } from "../../api/client";
import { Card } from "../../components/ui/Card";
import { percent, whyMatched, type ComparisonRow } from "../../lib/pairs";
import styles from "./Duplicates.module.css";

export function ScoreCard({
  similarity,
  rows,
  evidence,
}: {
  similarity: number | null | undefined;
  rows: ComparisonRow[];
  evidence?: DuplicateEvidence;
}) {
  const value = percent(similarity);
  const explanation = evidence?.explanations?.find(
    (item) => item.status === "available",
  )?.text;
  return (
    <Card title="Similarity">
      <p className={styles.score}>
        {value === null ? "Not computed" : `${value}%`}
      </p>
      <h3>Why the system matched them</h3>
      <p>{whyMatched(rows) || "No field could be compared."}</p>
      {typeof explanation === "string" && (
        <p className="muted">{explanation}</p>
      )}
    </Card>
  );
}
