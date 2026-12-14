import { useState } from "react";
import styles from "./cases.module.css";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import { TextArea } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import { Modal } from "../../components/ui/Modal";

// Shortcuts of the design that fill the reason; the operator can change the text.
// They are not screening criteria.
const PRESETS = [
  "No identifiable patient",
  "No suspect substance",
  "Event not related to treatment",
];

type Props = {
  id: string;
  onCancel: () => void;
  onReject: (reason: string) => void;
  busy?: boolean;
  error?: string;
};

export function RejectDialog({ id, onCancel, onReject, busy, error }: Props) {
  const [reason, setReason] = useState("");
  return (
    <Modal
      title={`Reject case ${id}`}
      dismissible={!busy}
      onClose={() => {
        if (!busy) onCancel();
      }}
    >
      <p className="muted">
        The record leaves the work lists. It is shown in the activity log as
        “Excluded · rejected”, with your reason, role and time.
      </p>
      <TextArea
        label="Reason (required)"
        value={reason}
        maxLength={2000}
        disabled={busy}
        onChange={(e) => setReason(e.target.value)}
      />
      <div className={styles.presets}>
        {PRESETS.map((preset) => (
          <button
            key={preset}
            type="button"
            className={styles.preset}
            disabled={busy}
            onClick={() => setReason(preset)}
          >
            {preset}
          </button>
        ))}
      </div>
      <p className="caption">Reject stays disabled until you write a reason.</p>
      <div className={layout.actions}>
        <Button onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button
          variant="dangerSolid"
          icon="x"
          disabled={busy || !reason.trim()}
          onClick={() => onReject(reason)}
        >
          Reject case
        </Button>
      </div>
      {error && <ErrorText>{error}</ErrorText>}
    </Modal>
  );
}
