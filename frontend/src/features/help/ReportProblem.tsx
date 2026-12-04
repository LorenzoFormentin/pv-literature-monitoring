import { PendingButton } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { TextArea, TextField } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";

export function ReportProblem() {
  return (
    <Card title="Report a problem">
      <TextField
        label="Subject"
        placeholder="e.g. Draft report missing the dose"
      />
      <TextField label="Page" defaultValue="Adverse events" />
      <TextArea
        label="Description"
        placeholder="Describe what happened and what you expected."
      />
      <p className="caption">Do not include patient data in your message.</p>
      <div className={layout.actions}>
        <PendingButton variant="primary">Send report</PendingButton>
      </div>
    </Card>
  );
}
