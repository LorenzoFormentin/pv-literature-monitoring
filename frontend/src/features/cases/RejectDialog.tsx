import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { TextArea } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import { Modal } from "../../components/ui/Modal";

type Props = { id: string; onCancel: () => void; onReject: () => void };

export function RejectDialog({ id, onCancel, onReject }: Props) {
  const [reason, setReason] = useState("");
  return (
    <Modal title={`Reject ${id}`} onClose={onCancel}>
      <p className="muted">
        The record leaves the work lists. It is shown in the activity log as
        “Excluded · rejected”, with your reason, name and time.
      </p>
      <TextArea
        label="Reason (required)"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
      />
      <p className="caption">Reject stays disabled until you write a reason.</p>
      <div className={layout.actions}>
        <Button onClick={onCancel}>Cancel</Button>
        <Button
          variant="danger"
          icon="x"
          disabled={!reason.trim()}
          onClick={onReject}
        >
          Reject record
        </Button>
      </div>
    </Modal>
  );
}
