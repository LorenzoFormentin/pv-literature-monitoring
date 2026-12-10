import { Badge } from "../../../components/ui/Badge";
import type { PassageInfo } from "../../../lib/caseDetail";
import {
  blocksOf,
  currentField,
  isMissing,
  REQUIRED_FIELDS,
  type DraftField,
  type FieldEdit,
} from "../../../lib/caseDraft";
import styles from "./draft.module.css";
import { FieldControl } from "./FieldControl";
import { FieldSource } from "./FieldSource";
import { OperatorSources } from "./OperatorSources";

export function FormField({
  field,
  edit,
  passages,
  onEdit,
}: {
  field: DraftField;
  edit?: FieldEdit;
  passages: PassageInfo[];
  onEdit: (edit: FieldEdit) => void;
}) {
  const { state } = currentField(field, edit);
  const label = field.definition.label;
  const blocks = edit
    ? (edit.passage_blocks ?? [])
    : blocksOf(field.operator_passage);
  return (
    <div className={styles.field}>
      <label className={styles.label} htmlFor={`field-${field.key}`}>
        {label}
        {REQUIRED_FIELDS.includes(field.key) && (
          <span className={styles.required}> *</span>
        )}
      </label>
      <FieldControl
        field={field}
        edit={edit}
        blocks={blocks}
        invalid={isMissing(field, edit)}
        onEdit={onEdit}
      />
      <div className={styles.foot}>
        <FieldSource field={field} passages={passages} />
        {state !== "inherit" && (
          <>
            <Badge tone="warning" icon="info">
              Edited
            </Badge>
            <button
              type="button"
              className={styles.link}
              onClick={() => onEdit({ state: "inherit" })}
            >
              Restore AI value
            </button>
          </>
        )}
        <select
          aria-label={`${label}: mark as`}
          value={state === "unknown" || state === "not_applicable" ? state : ""}
          onChange={(event) =>
            onEdit({
              state: (event.target.value || "inherit") as FieldEdit["state"],
            })
          }
        >
          <option value="">Mark as…</option>
          <option value="unknown">Unknown</option>
          <option value="not_applicable">Not applicable</option>
        </select>
        {state === "set" && (
          <OperatorSources
            passages={passages}
            selected={blocks}
            onChange={(selected) =>
              onEdit({
                state: "set",
                value: edit ? edit.value : field.value,
                passage_blocks: selected,
              })
            }
          />
        )}
      </div>
    </div>
  );
}
