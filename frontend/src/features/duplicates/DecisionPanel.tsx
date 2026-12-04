import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { TextArea } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";

export function DecisionPanel() {
  const [justification, setJustification] = useState("");
  const [decided, setDecided] = useState("");
  const empty = !justification.trim();
  return (
    <Card title="Your decision">
      <TextArea
        label="Justification"
        placeholder="Required. Explain why the records are or are not the same case."
        value={justification}
        onChange={(e) => setJustification(e.target.value)}
      />
      <p className="caption">
        Your decision and justification are saved in the activity log.
      </p>
      <div className={layout.actions}>
        <Button disabled={empty} onClick={() => setDecided("Not a duplicate")}>
          Not a duplicate
        </Button>
        <Button
          variant="danger"
          disabled={empty}
          onClick={() => setDecided("Mark as duplicate")}
        >
          Mark as duplicate
        </Button>
      </div>
      {decided && (
        <p role="status">
          Preview only: “{decided}” is not saved in this release.
        </p>
      )}
    </Card>
  );
}
