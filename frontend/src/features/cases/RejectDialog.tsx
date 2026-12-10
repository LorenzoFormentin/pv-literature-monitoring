import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import { TextArea } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import { Modal } from "../../components/ui/Modal";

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
      title={`Reject ${id}`}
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
          Reject record
        </Button>
      </div>
      {error && <ErrorText>{error}</ErrorText>}
    </Modal>
  );
}
