import type { CaseDetail } from "../../mocks/caseDetail";
import styles from "./cases.module.css";

export function Passages({ passages }: { passages: CaseDetail["passages"] }) {
  return (
    <>
      <h3>Relevant passages</h3>
      {passages.map((passage) => (
        <figure key={passage.label} className={styles.passage}>
          <figcaption className={styles.passageLabel}>
            {passage.label}
          </figcaption>
          <blockquote>“{passage.text}”</blockquote>
        </figure>
      ))}
    </>
  );
}
