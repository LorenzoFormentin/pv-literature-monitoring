import { useState } from "react";
import { Button, PendingButton } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { TextArea } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import styles from "./cases.module.css";

export function ApprovalPanel({ onConfirm }: { onConfirm: () => void }) {
  const [justification, setJustification] = useState("");
  const [reviewed, setReviewed] = useState(false);
  return (
    <Card title="Approval">
      <TextArea
        label="Justification"
        value={justification}
        onChange={(e) => setJustification(e.target.value)}
      />
      <label className={styles.check}>
        <input
          type="checkbox"
          checked={reviewed}
          onChange={(e) => setReviewed(e.target.checked)}
        />
        I have reviewed every field of the draft report
      </label>
      <p className="caption">
        Confirm saves the report and creates a Word file. You can download it
        now and later from the record. Your name, time and justification go into
        the activity log.
      </p>
      <div className={layout.actions}>
        <PendingButton>Save draft</PendingButton>
        <Button
          variant="primary"
          icon="check"
          disabled={!reviewed || !justification.trim()}
          onClick={onConfirm}
        >
          Confirm
        </Button>
      </div>
    </Card>
  );
}
