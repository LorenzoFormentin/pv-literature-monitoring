import { Card } from "../../components/ui/Card";
import { ExternalLink } from "../../components/ui/Cells";
import { DefinitionList } from "../../components/ui/DefinitionList";
import layout from "../../components/ui/Layout.module.css";
import { TYPE_LABELS, type CaseRecord } from "../../lib/cases";
import { formatDay } from "../../lib/format";
import type { CaseDetail } from "../../mocks/caseDetail";
import { PriorityBadge, SeriousBadge, StatusBadge } from "./badges";

export function RecordSidebar({
  record,
  detail,
}: {
  record: CaseRecord;
  detail?: CaseDetail;
}) {
  return (
    <div className={layout.stack}>
      <Card title="Record">
        <DefinitionList
          items={[
            ["ID", record.id],
            ["Type", TYPE_LABELS[record.type]],
            ["Status", <StatusBadge status={record.status} />],
            ["Priority", <PriorityBadge priority={record.priority} />],
            ["Seriousness", <SeriousBadge serious={record.serious} />],
            ["Found date (day zero)", formatDay(record.dayZero)],
            ["Active substance", record.substance],
          ]}
        />
      </Card>
      {detail && (
        <>
          <Card title="Why it was flagged">
            <p className="muted">{detail.reason}</p>
            <p className="caption">{detail.criteria}</p>
          </Card>
          <Card title="Source">
            <p className="muted">
              Read the full article on the publisher’s site.
            </p>
            <ExternalLink href={detail.citationUrl}>
              Open source article
            </ExternalLink>
          </Card>
        </>
      )}
    </div>
  );
}
