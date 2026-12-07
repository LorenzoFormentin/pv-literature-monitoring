import { useRef, useState } from "react";
import {
  ApiError,
  api,
  describe,
  type DuplicateDecision,
  type DuplicateDetail,
} from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorText } from "../../components/ui/ErrorText";
import { SelectField, TextArea } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import { caseNumber } from "../../lib/caseList";

type Props = {
  detail: DuplicateDetail;
  evidenceId?: string;
  onChanged: () => Promise<void>;
};

export function DecisionPanel({ detail, evidenceId, onChanged }: Props) {
  const [justification, setJustification] = useState("");
  const [excluded, setExcluded] = useState<number>();
  const [saved, setSaved] = useState<DuplicateDecision>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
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
  const evidence = detail.evidence.find((item) => item.id === evidenceId);

  async function submit(outcome: "confirmed" | "dismissed") {
    if (submitting.current) return;
    const body = {
      outcome,
      justification,
      excluded_case_id: outcome === "confirmed" ? validExcluded : undefined,
      review_version: detail.review_version,
      selected_evidence_ids: evidenceId ? [evidenceId] : [],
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
      const result = await api.decideDuplicate(
        detail.level,
        detail.id,
        attempt.current.key,
        body,
      );
      setSaved(result);
      await onChanged();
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

  return (
    <Card title="Your decision">
      {saved && (
        <p role="status">
          {saved.outcome === "dismissed"
            ? "Candidate dismissed."
            : "Duplicate confirmed."}
          {saved.excluded_case_id &&
            ` ${caseNumber(saved.excluded_case_id)} was excluded from operational lists.`}
        </p>
      )}
      <ErrorText>{error}</ErrorText>
      {error && detail.state !== "pending" && justification && (
        <TextArea
          label="Your unsaved justification"
          value={justification}
          readOnly
        />
      )}
      {detail.state === "pending" && !saved && (
        <>
          <TextArea
            label="Justification"
            required
            readOnly={busy}
            maxLength={2000}
            value={justification}
            onChange={(event) => setJustification(event.target.value)}
          />
          {isCase && (
            <>
              <SelectField
                label="Case to exclude"
                disabled={busy}
                value={validExcluded ?? ""}
                onChange={(event) =>
                  setExcluded(
                    event.target.value ? Number(event.target.value) : undefined,
                  )
                }
              >
                <option value="">Select a case</option>
                {[detail.left, detail.right].map((item) => (
                  <option
                    key={item.id}
                    value={item.id}
                    disabled={!detail.exclusion_options.includes(item.id)}
                  >
                    {caseNumber(item.id)}
                    {item.case?.status === "approved"
                      ? " · Approved (protected)"
                      : ""}
                  </option>
                ))}
              </SelectField>
              {validExcluded && retained && (
                <p>
                  {caseNumber(validExcluded)} will be excluded from operational
                  lists. {caseNumber(retained)} will be retained.
                </p>
              )}
              {!detail.can_confirm && (
                <p>
                  Neither case is eligible for exclusion. The candidate remains
                  available for review.
                </p>
              )}
            </>
          )}
          <div className={layout.actions}>
            <Button
              disabled={busy || !justification.trim() || !detail.can_dismiss}
              onClick={() => void submit("dismissed")}
            >
              Not a duplicate
            </Button>
            <Button
              variant="danger"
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
          </div>
        </>
      )}
    </Card>
  );
}
