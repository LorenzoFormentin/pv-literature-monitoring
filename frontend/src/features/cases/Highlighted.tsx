import { highlight, type Kind } from "../../lib/caseDetail";
import styles from "./passage.module.css";

export function Highlighted({
  text,
  terms,
}: {
  text: string;
  terms: [string, Kind][];
}) {
  return highlight(text, terms).map((part, index) =>
    part.kind ? (
      <mark key={index} className={`${styles.mark} ${styles[part.kind]}`}>
        {part.text}
      </mark>
    ) : (
      part.text
    ),
  );
}
