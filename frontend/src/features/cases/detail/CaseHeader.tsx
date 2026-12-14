import type { ReactNode } from "react";
import { PageHeader } from "../../../components/ui/PageHeader";
import type { CaseDetail } from "../../../lib/caseDetail";
import {
  ListPriority,
  ListSeriousness,
  StatusBadge,
  TypeLabel,
} from "../badges";

/** The same heading on the detail, the draft and the approved report. */
export function CaseHeader({
  record,
  title,
  back,
  actions,
}: {
  record: CaseDetail["case"];
  title: string;
  back: { to: string; label: string };
  actions?: ReactNode;
}) {
  return (
    <PageHeader
      back={back}
      title={title}
      actions={actions}
      badges={
        <>
          <StatusBadge status={record.status} />
          <TypeLabel type={record.type} />
          {record.priority && (
            <ListPriority value={record.priority} suffix=" priority" />
          )}
          <ListSeriousness value={record.seriousness} />
        </>
      }
    />
  );
}
