import type { ClinicalDraft, DraftEdit } from "../../api/client";
import { Card } from "../../components/ui/Card";
import { SelectField, TextArea, TextField } from "../../components/ui/Field";
import styles from "./cases.module.css";

type FieldEdit = NonNullable<DraftEdit["fields"]>[string];
type Source = { block_index: number; text?: string };

function sourcesOf(value: unknown): Source[] {
  if (!Array.isArray(value)) return [];
  return value.filter(
    (item): item is Source =>
      item !== null &&
      typeof item === "object" &&
      Number.isInteger(item.block_index),
  );
}

const states = {
  inherit: "Use AI value",
  set: "Reviewed value",
  cleared: "Removed",
  unknown: "Unknown",
  not_applicable: "Not applicable",
} as const;

const display = (value: unknown) =>
  value == null
    ? ""
    : typeof value === "string"
      ? value
      : JSON.stringify(value);

export function ClinicalDraftFields({
  draft,
  edits,
  onEdit,
}: {
  draft: ClinicalDraft;
  edits: NonNullable<DraftEdit["fields"]>;
  onEdit: (key: string, operation: FieldEdit) => void;
}) {
  const sections = [
    ...new Set(draft.fields.map((field) => field.definition.section)),
  ];
  const sources = [
    ...new Map(
      draft.fields
        .flatMap((field) => sourcesOf(field.ai_passage))
        .map((item) => [item.block_index, item]),
    ).values(),
  ];
  return (
    <Card title="Draft report">
      {sections.map((section) => (
        <fieldset key={section} className={styles.section}>
          <legend className={styles.legend}>{section}</legend>
          {draft.fields
            .filter((field) => field.definition.section === section)
            .map((field) => {
              const label = field.definition.label;
              const edit = edits[field.key];
              const state = edit?.state ?? field.correction;
              const effective = edit ? edit.value : field.value;
              const selectedSources = edit
                ? (edit.passage_blocks ?? [])
                : sourcesOf(field.operator_passage).map(
                    (item) => item.block_index,
                  );
              const changeValue = (value: FieldEdit["value"]) =>
                onEdit(field.key, {
                  state,
                  value,
                  passage_blocks: selectedSources,
                });
              const value = display(effective);
              return (
                <div key={field.key}>
                  <SelectField
                    label={`${label} status`}
                    value={state}
                    onChange={(event) => {
                      const selected = event.target.value as FieldEdit["state"];
                      onEdit(field.key, {
                        state: selected,
                        ...(selected === "set"
                          ? { value: field.value ?? "" }
                          : {}),
                      });
                    }}
                  >
                    {Object.entries(states).map(([key, text]) => (
                      <option key={key} value={key}>
                        {text}
                      </option>
                    ))}
                  </SelectField>
                  {state === "set" &&
                    (field.definition.values?.length ? (
                      <SelectField
                        label={label}
                        value={value}
                        onChange={(event) => changeValue(event.target.value)}
                      >
                        <option value="">Select a value</option>
                        {field.definition.values.map((option) => (
                          <option key={option}>{option}</option>
                        ))}
                      </SelectField>
                    ) : field.key === "active_substance" &&
                      Array.isArray(effective) ? (
                      <TextArea
                        label={label}
                        value={effective.join("\n")}
                        onChange={(event) =>
                          changeValue(event.target.value.split("\n"))
                        }
                      />
                    ) : (
                      <TextField
                        label={label}
                        value={value}
                        onChange={(event) => changeValue(event.target.value)}
                      />
                    ))}
                  <p className="caption">
                    AI value: {display(field.ai_value) || "Not reported"}
                  </p>
                  {state === "set" && sources.length > 0 && (
                    <details>
                      <summary>
                        Operator source ·{" "}
                        {selectedSources.length || "No source selected"}
                      </summary>
                      {sources.map((source) => (
                        <label key={source.block_index}>
                          <input
                            type="checkbox"
                            checked={selectedSources.includes(
                              source.block_index,
                            )}
                            onChange={(event) =>
                              onEdit(field.key, {
                                state,
                                value: effective,
                                passage_blocks: event.target.checked
                                  ? [...selectedSources, source.block_index]
                                  : selectedSources.filter(
                                      (index) => index !== source.block_index,
                                    ),
                              })
                            }
                          />
                          {source.text ??
                            `Article text block ${source.block_index}`}
                        </label>
                      ))}
                    </details>
                  )}
                  {Array.isArray(field.ai_passage) &&
                    field.ai_passage.length > 0 && (
                      <details>
                        <summary>AI source passages</summary>
                        {field.ai_passage.map((block, index) => {
                          const source = block as {
                            text?: string;
                            block_index?: number;
                          };
                          return (
                            <p key={source.block_index ?? index}>
                              {source.text}
                            </p>
                          );
                        })}
                      </details>
                    )}
                </div>
              );
            })}
        </fieldset>
      ))}
    </Card>
  );
}
