import { Card } from "../../../components/ui/Card";
import { DefinitionList } from "../../../components/ui/DefinitionList";
import { caseNumber } from "../../../lib/caseList";
import type { CaseDetail } from "../../../lib/caseDetail";
import { TYPE_LABELS } from "../../../lib/cases";
import { formatDay } from "../../../lib/format";
import { ListPriority, ListSeriousness, StatusBadge } from "../badges";

export function RecordCard({
  record,
  substance,
}: {
  record: CaseDetail["case"];
  substance: string | null;
}) {
  return (
    <Card title="Record">
      <DefinitionList
        items={[
          ["ID", caseNumber(record.id)],
          ["Type", TYPE_LABELS[record.type]],
          ["Status", <StatusBadge status={record.status} />],
          ["Priority", <ListPriority value={record.priority} />],
          ["Seriousness", <ListSeriousness value={record.seriousness} />],
          ["Found date (day zero)", formatDay(record.day_zero)],
          [
            "Active substance",
            substance ?? <span className="muted">Not reported</span>,
          ],
          ...(record.rejection_reason
            ? ([["Rejection reason", record.rejection_reason]] as [
                string,
                string,
              ][])
            : []),
        ]}
      />
    </Card>
  );
}
