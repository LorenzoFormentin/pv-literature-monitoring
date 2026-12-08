import { useLayoutEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { api, ApiError, describe, type DraftEdit } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorText } from "../../components/ui/ErrorText";
import { TextArea } from "../../components/ui/Field";
import { coverageReasonLabel } from "../../lib/cases";

type Disclosure = { coverage_token: string; coverage: { reasons: string[] } };

function isDisclosure(value: unknown): value is Disclosure {
  const found = value as Partial<Disclosure> | undefined;
  return (
    typeof found?.coverage_token === "string" &&
    Array.isArray(found.coverage?.reasons)
  );
}

export function ClinicalApproval({
  id,
  draft,
  disabled,
}: {
  id: string;
  draft: DraftEdit;
  disabled: boolean;
}) {
  const navigate = useNavigate();
  const [reason, setReason] = useState("");
  const [attested, setAttested] = useState(false);
  const [approval, setApproval] = useState<{
    fingerprint: string;
    disclosure: Disclosure;
  }>();
  const [acknowledged, setAcknowledged] = useState(false);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const key = useRef<{ payload: string; id: string } | null>(null);
  const lock = useRef(false);
  const active = useRef(false);
  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  const fingerprint = JSON.stringify([draft, reason, attested]);
  const disclosure =
    approval?.fingerprint === fingerprint ? approval.disclosure : undefined;

  async function submit() {
    if (
      disabled ||
      lock.current ||
      !attested ||
      !reason.trim() ||
      (disclosure && !acknowledged)
    )
      return;
    const body = {
      ...draft,
      justification: reason,
      attested: true as const,
      coverage_token: disclosure?.coverage_token,
    };
    const payload = JSON.stringify(body);
    if (key.current?.payload !== payload)
      key.current = { payload, id: crypto.randomUUID() };
    lock.current = true;
    setWorking(true);
    setError("");
    try {
      await api.approveCase(id, key.current.id, body);
      if (active.current)
        navigate(`/adverse-events/${id}/approved`, { replace: true });
    } catch (failure) {
      if (
        failure instanceof ApiError &&
        failure.code === "coverage_changed" &&
        isDisclosure(failure.data)
      ) {
        setApproval({ fingerprint, disclosure: failure.data });
        setAcknowledged(false);
      } else {
        setError(describe(failure));
      }
    } finally {
      lock.current = false;
      setWorking(false);
    }
  }

  return (
    <Card title="Approval">
      <TextArea
        label="Justification"
        value={reason}
        maxLength={2000}
        onChange={(event) => setReason(event.target.value)}
      />
      <label>
        <input
          type="checkbox"
          checked={attested}
          onChange={(event) => setAttested(event.target.checked)}
        />
        I have reviewed every field of the draft report
      </label>
      {disclosure && (
        <div>
          <ul>
            {disclosure.coverage.reasons.map((item) => (
              <li key={item}>{coverageReasonLabel(item)}</li>
            ))}
          </ul>
          <label>
            <input
              type="checkbox"
              checked={acknowledged}
              onChange={(event) => setAcknowledged(event.target.checked)}
            />
            I acknowledge the deduplication coverage shown above
          </label>
        </div>
      )}
      {error && <ErrorText>{error}</ErrorText>}
      <Button
        variant="primary"
        icon="check"
        disabled={
          disabled ||
          working ||
          !attested ||
          !reason.trim() ||
          (!!disclosure && !acknowledged)
        }
        onClick={() => void submit()}
      >
        {disclosure ? "Confirm" : "Check coverage"}
      </Button>
    </Card>
  );
}
