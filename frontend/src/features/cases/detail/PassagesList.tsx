import {
  citedBy,
  pagesLabel,
  passageId,
  type CaseDetail,
} from "../../../lib/caseDetail";
import styles from "../cases.module.css";

/** The passages of the article the fields come from; a reference in "Case data" leads here. */
export function PassagesList({ detail }: { detail: CaseDetail }) {
  return (
    <>
      <h3>Relevant passages</h3>
      {detail.passages.length === 0 && (
        <p className="muted">No passage is cited: no field has a value.</p>
      )}
      {detail.passages.map((passage) => (
        <figure
          key={passage.number}
          id={passageId(passage.number)}
          className={styles.passage}
        >
          <figcaption className={styles.passageLabel}>
            [{passage.number}] {pagesLabel(passage.pages, passage.block_index)}{" "}
            · {citedBy(passage, detail.fields)}
          </figcaption>
          <blockquote>“{passage.text}”</blockquote>
        </figure>
      ))}
    </>
  );
}
