import { Card } from "../../../components/ui/Card";
import { DefinitionList } from "../../../components/ui/DefinitionList";
import { shortVersion, type CaseDetail } from "../../../lib/caseDetail";

export function ScreeningCard({
  screening,
}: {
  screening: CaseDetail["screening"];
}) {
  return (
    <Card title="Why it was flagged">
      {screening ? (
        <>
          <p>{screening.reason}</p>
          <DefinitionList
            items={[
              ["Model", screening.model],
              [
                "Criteria",
                `Version ${shortVersion(screening.criteria_version)}`,
              ],
              ["Prompt", shortVersion(screening.prompt_version)],
            ]}
          />
        </>
      ) : (
        <p className="muted">No screening result recorded.</p>
      )}
    </Card>
  );
}
