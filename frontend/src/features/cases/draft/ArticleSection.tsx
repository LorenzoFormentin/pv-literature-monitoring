import type { ClinicalDraft } from "../../../api/client";
import { Badge } from "../../../components/ui/Badge";
import { Card } from "../../../components/ui/Card";
import {
  CITATION_LABELS,
  citationText,
  type CitationEdits,
  type CitationKey,
} from "../../../lib/citation";
import styles from "./draft.module.css";

export function ArticleSection({
  draft,
  edits,
  onEdit,
}: {
  draft: ClinicalDraft;
  edits: CitationEdits;
  onEdit: (key: CitationKey, value: string) => void;
}) {
  return (
    <Card title="Article">
      <div className={styles.formGrid}>
        {(Object.keys(CITATION_LABELS) as CitationKey[]).map((key) => {
          const original = citationText(draft.citation_original[key]);
          const value = edits[key] ?? citationText(draft.citation[key]);
          const Control = key === "authors" ? "textarea" : "input";
          return (
            <div key={key} className={styles.field}>
              <label className={styles.label} htmlFor={`citation-${key}`}>
                {CITATION_LABELS[key]}
              </label>
              <Control
                id={`citation-${key}`}
                value={value}
                onChange={(event) => onEdit(key, event.target.value)}
              />
              {value !== original && (
                <div className={styles.foot}>
                  <Badge tone="warning" icon="info">
                    Edited
                  </Badge>
                  <button
                    type="button"
                    className={styles.link}
                    onClick={() => onEdit(key, original)}
                  >
                    Restore original
                  </button>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </Card>
  );
}
