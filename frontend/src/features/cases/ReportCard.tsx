import type { components } from "../../api/schema";
import { Card } from "../../components/ui/Card";
import { DefinitionList } from "../../components/ui/DefinitionList";
import { ReportDownload } from "./ReportDownload";

type Sheet = components["schemas"]["ApprovedSheet"];

const STATE = {
  available: "Ready",
  failed: "Generation failed",
  generating: "Generating…",
  pending: "Pending",
};

export function ReportCard({ id, data }: { id: string; data: Sheet }) {
  const report = data.report;
  const state = report?.state ?? "pending";
  return (
    <Card title="Report">
      <DefinitionList
        items={[
          ["Word file", STATE[state as keyof typeof STATE] ?? state],
          [
            "Date",
            `${new Date(data.approved_at).toLocaleString("en-GB", {
              timeZone: "UTC",
            })} UTC`,
          ],
          ["Approved by", data.role],
          ["Sheet version", String(data.version)],
          ["Template", report?.template_version ?? "Pending"],
        ]}
      />
      <div>
        <p className="muted">Justification</p>
        <p>{data.justification}</p>
      </div>
      {report?.state === "available" && (
        <ReportDownload caseId={id} reportId={report.id} />
      )}
    </Card>
  );
}
