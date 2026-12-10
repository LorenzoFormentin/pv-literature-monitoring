import { useState } from "react";
import { Icon } from "../../../components/ui/Icon";
import { kindOf, pagesLabel, type PassageInfo } from "../../../lib/caseDetail";
import { asText, type DraftField } from "../../../lib/caseDraft";
import { Highlighted } from "../Highlighted";
import passage from "../passage.module.css";
import styles from "./draft.module.css";

/** The chip under a field: where the value comes from, with the sentence one click away. */
export function FieldSource({
  field,
  passages,
}: {
  field: DraftField;
  passages: PassageInfo[];
}) {
  const [open, setOpen] = useState(false);
  const cited = passages.filter((p) => p.used_by.includes(field.key));
  if (cited.length === 0)
    return <span className="muted">No source passage</span>;
  const quoteId = `quote-${field.key}`;
  const kind = kindOf(field.definition.section);
  return (
    <>
      <button
        type="button"
        className={passage.chip}
        aria-expanded={open}
        aria-controls={quoteId}
        onClick={() => setOpen(!open)}
      >
        <Icon name="link" />
        {pagesLabel(cited[0].pages, cited[0].block_index)} ·{" "}
        {field.definition.derived_from ? "inferred from passage" : "passage"}
        <Icon name="chevron-down" />
      </button>
      <blockquote id={quoteId} className={styles.quote} hidden={!open}>
        {cited.map((item) => (
          <p key={item.number}>
            “
            <Highlighted
              text={item.text}
              terms={[[asText(field.ai_value), kind]]}
            />
            ”
          </p>
        ))}
      </blockquote>
    </>
  );
}
