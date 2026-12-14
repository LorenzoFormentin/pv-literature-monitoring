import { useRef, useState } from "react";
import { useNavigate } from "react-router";
import {
  ApiError,
  api,
  describe,
  type DuplicateDetail,
} from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorText } from "../../components/ui/ErrorText";
import { SelectField, TextArea } from "../../components/ui/Field";
import { caseNumber } from "../../lib/caseList";

type Props = {
  detail: DuplicateDetail;
  onChanged: () => Promise<void>;
};

export function DecisionPanel({ detail, onChanged }: Props) {
  const [justification, setJustification] = useState("");
  // The new case is the one excluded, as in the design, when the rules allow it.
  const [excluded, setExcluded] = useState<number | undefined>(
    detail.exclusion_options.includes(detail.origin_id)
      ? detail.origin_id
      : detail.exclusion_options[0],
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();
  const attempt = useRef<{ key: string; payload: string } | null>(null);
  const submitting = useRef(false);
  const validExcluded =
    excluded !== undefined && detail.exclusion_options.includes(excluded)
      ? excluded
      : undefined;
  const retained = [detail.left, detail.right].find(
    (item) => item.id !== validExcluded,
  )?.id;
  const isCase = detail.level === "case";
  const evidence = detail.evidence[0];

  async function submit(outcome: "confirmed" | "dismissed") {
    if (submitting.current) return;
    const body = {
      outcome,
      justification,
      excluded_case_id: outcome === "confirmed" ? validExcluded : undefined,
      review_version: detail.review_version,
      selected_evidence_ids: evidence ? [evidence.id] : [],
      presented_explanation_ids:
        evidence?.explanations
          .filter((item) => item.status === "available")
          .map((item) => item.id) ?? [],
    };
    const payload = JSON.stringify(body);
    if (attempt.current?.payload !== payload) {
      attempt.current = { payload, key: crypto.randomUUID() };
    }
    setBusy(true);
    submitting.current = true;
    setError("");
    try {
      await api.decideDuplicate(
        detail.level,
        detail.id,
        attempt.current.key,
        body,
      );
      await navigate(`/duplicates?state=${outcome}`);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) {
        setError(
          failure.code === "case_not_eligible"
            ? "The selected case is no longer eligible for exclusion."
            : "The review changed. Check the refreshed evidence and actions before submitting again.",
        );
        await onChanged();
      } else {
        setError(describe(failure));
      }
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  if (detail.state !== "pending")
    return error ? <ErrorText>{error}</ErrorText> : null;
  return (
    <Card title="Your decision">
      <ErrorText>{error}</ErrorText>
      <TextArea
        label="Justification"
        required
        readOnly={busy}
        maxLength={2000}
        value={justification}
        onChange={(event) => setJustification(event.target.value)}
      />
      <p className="caption">Required for either decision.</p>
      {isCase && detail.exclusion_options.length > 1 && (
        <SelectField
          label="Case to exclude"
          disabled={busy}
          value={validExcluded ?? ""}
          onChange={(event) => setExcluded(Number(event.target.value))}
        >
          {[detail.left, detail.right].map((item) => (
            <option key={item.id} value={item.id}>
              {caseNumber(item.id)}
            </option>
          ))}
        </SelectField>
      )}
      {isCase && validExcluded && retained && (
        <p className="caption">
          As a duplicate, {caseNumber(validExcluded)} leaves the work lists and{" "}
          {caseNumber(retained)} stays.
        </p>
      )}
      {!detail.can_confirm && (
        <p className="caption">Neither case can be excluded.</p>
      )}
      <Button
        variant="primary"
        icon="git-compare"
        disabled={
          busy ||
          !justification.trim() ||
          !detail.can_confirm ||
          (isCase && !validExcluded)
        }
        onClick={() => void submit("confirmed")}
      >
        Mark as duplicate
      </Button>
      <Button
        disabled={busy || !justification.trim() || !detail.can_dismiss}
        onClick={() => void submit("dismissed")}
      >
        Not a duplicate
      </Button>
    </Card>
  );
}
