import {
  currentField,
  typed,
  type DraftField,
  type FieldEdit,
} from "../../../lib/caseDraft";
import { SERIOUSNESS_LABELS } from "../../../lib/caseList";

const EMPTY = {
  cleared: "Removed",
  unknown: "Unknown",
  not_applicable: "Not applicable",
};

/** The input of one field, pre-filled by the agent. */
export function FieldControl({
  field,
  edit,
  blocks,
  invalid,
  onEdit,
}: {
  field: DraftField;
  edit?: FieldEdit;
  blocks: number[];
  invalid: boolean;
  onEdit: (edit: FieldEdit) => void;
}) {
  const { state, value } = currentField(field, edit);
  const props = {
    id: `field-${field.key}`,
    value,
    "aria-invalid": invalid || undefined,
    disabled: state === "unknown" || state === "not_applicable",
    placeholder:
      state === "inherit" || state === "set" ? undefined : EMPTY[state],
    onChange: (event: { target: { value: string } }) =>
      onEdit(typed(field, event.target.value, blocks)),
  };
  if (field.definition.values?.length)
    return (
      <select {...props}>
        <option value="">
          {state === "inherit" || state === "set" ? "Not stated" : EMPTY[state]}
        </option>
        {field.definition.values.map((option) => (
          <option key={option} value={option}>
            {SERIOUSNESS_LABELS[option as keyof typeof SERIOUSNESS_LABELS] ??
              option}
          </option>
        ))}
      </select>
    );
  if (Array.isArray(field.ai_value) && field.ai_value.length > 1)
    return <textarea rows={3} {...props} />;
  return <input {...props} />;
}
