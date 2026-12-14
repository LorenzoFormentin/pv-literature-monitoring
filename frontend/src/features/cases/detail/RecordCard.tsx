import type { ReactNode } from "react";
import { Card } from "../../../components/ui/Card";
import { DefinitionList } from "../../../components/ui/DefinitionList";
import { Icon } from "../../../components/ui/Icon";
import { caseNumber } from "../../../lib/caseList";
import type { CaseDetail } from "../../../lib/caseDetail";
import { TYPE_LABELS } from "../../../lib/cases";
import { formatDay } from "../../../lib/format";
import { ListPriority, StatusBadge } from "../badges";
import styles from "./detail.module.css";

export function RecordCard({
  record,
  substance,
  children,
}: {
  record: CaseDetail["case"];
  substance: string | null;
  children?: ReactNode;
}) {
  return (
    <Card title="Record">
      <DefinitionList
        items={[
          ["ID", caseNumber(record.id)],
          ["Type", TYPE_LABELS[record.type]],
          ["Status", <StatusBadge status={record.status} />],
          [
            "Priority",
            <>
              <ListPriority value={record.priority} />
              <span className={styles.tip}>
                <button
                  type="button"
                  aria-label="How priority works"
                  aria-describedby="priority-tip"
                >
                  <Icon name="info" />
                </button>
                <span role="tooltip" id="priority-tip">
                  Calculated from seriousness and day zero. It only orders the
                  work.
                </span>
              </span>
            </>,
          ],
          ["Day zero", formatDay(record.day_zero)],
          [
            "Active substance",
            substance ?? <span className="muted">Not reported</span>,
          ],
        ]}
      />
      {children}
    </Card>
  );
}
