import type { PassageInfo } from "../../../lib/caseDetail";
import { pagesLabel } from "../../../lib/caseDetail";
import styles from "./draft.module.css";

/** Which of the cited passages the operator used for a corrected value. */
export function OperatorSources({
  passages,
  selected,
  onChange,
}: {
  passages: PassageInfo[];
  selected: number[];
  onChange: (blocks: number[]) => void;
}) {
  if (passages.length === 0) return null;
  return (
    <details className={styles.quote}>
      <summary>Operator source · {selected.length || "none selected"}</summary>
      {passages.map((item) => (
        <label key={item.block_index}>
          <input
            type="checkbox"
            checked={selected.includes(item.block_index)}
            onChange={(event) =>
              onChange(
                event.target.checked
                  ? [...selected, item.block_index]
                  : selected.filter((index) => index !== item.block_index),
              )
            }
          />
          {pagesLabel(item.pages, item.block_index)}: {item.text}
        </label>
      ))}
    </details>
  );
}
