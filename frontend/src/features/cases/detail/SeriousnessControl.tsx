import { useState } from "react";
import { api, describe, type ClinicalDraft } from "../../../api/client";
import { Badge } from "../../../components/ui/Badge";
import { Button } from "../../../components/ui/Button";
import { ErrorText } from "../../../components/ui/ErrorText";
import { SelectField } from "../../../components/ui/Field";
import { asText, blocksOf, currentField } from "../../../lib/caseDraft";
import { SERIOUSNESS_LABELS } from "../../../lib/caseList";
import styles from "./detail.module.css";

const label = (value: string) =>
  SERIOUSNESS_LABELS[value as keyof typeof SERIOUSNESS_LABELS] ?? value;

/** Confirming writes the value into the report draft, with an explicit click (ADR 0023). */
export function SeriousnessControl({
  id,
  draft,
  blocked,
  onSaved,
}: {
  id: number;
  draft: ClinicalDraft;
  blocked: boolean;
  onSaved: () => Promise<unknown>;
}) {
  const field = draft.fields.find((f) => f.key === "seriousness");
  const saved = field ? currentField(field) : undefined;
  const [chosen, setChosen] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!field) return null;
  const value = chosen ?? saved?.value ?? "";
  const confirmed = saved?.state === "set" && value === saved.value;

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      await api.saveCaseDraft(String(id), crypto.randomUUID(), {
        expected_version: draft.version,
        fields: {
          seriousness: {
            state: "set",
            value,
            passage_blocks: blocksOf(field?.ai_passage),
          },
        },
      });
      setChosen(undefined);
      await onSaved();
    } catch (failure) {
      setError(describe(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.seriousness}>
      <SelectField
        label="Seriousness"
        value={value}
        disabled={busy || blocked}
        onChange={(event) => setChosen(event.target.value)}
      >
        {!value && <option value="">Not stated</option>}
        {field.definition.values?.map((option) => (
          <option key={option} value={option}>
            {label(option)}
          </option>
        ))}
      </SelectField>
      <p className="muted">
        Proposed by the agent: {label(asText(field.ai_value)) || "no proposal"}
      </p>
      {confirmed ? (
        <Badge tone="success" icon="check-circle">
          Confirmed in the draft
        </Badge>
      ) : (
        <Button
          icon="check"
          disabled={busy || blocked || !value}
          onClick={() => void confirm()}
        >
          Confirm seriousness
        </Button>
      )}
      <ErrorText>{error}</ErrorText>
    </div>
  );
}
