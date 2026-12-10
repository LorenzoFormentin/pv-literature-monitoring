import { useState } from "react";
import { useParams } from "react-router";
import { Button, ButtonLink } from "../../components/ui/Button";
import layout from "../../components/ui/Layout.module.css";
import { Notice } from "../../components/ui/Notice";
import { PageHeader } from "../../components/ui/PageHeader";
import { isRealCaseId } from "../../lib/caseList";
import { isOpen, TYPE_LABELS, type CaseRecord } from "../../lib/cases";
import { CASE_DETAILS } from "../../mocks/caseDetail";
import { NotFoundPage } from "../NotFoundPage";
import { ArticleDetails } from "./ArticleDetails";
import { PriorityBadge, SeriousBadge, StatusBadge } from "./badges";
import { Badge } from "../../components/ui/Badge";
import { RecordSidebar } from "./RecordSidebar";
import { RejectDialog } from "./RejectDialog";
import { RealCaseDetailPage } from "./detail/RealCaseDetailPage";
import { useRecord } from "./useRecord";

/** A real case (a number in the address) is read from the API; a sample record keeps its sample page. */
export function CaseDetailPage() {
  const { id } = useParams();
  return isRealCaseId(id) ? (
    <RealCaseDetailPage key={id} id={Number(id)} />
  ) : (
    <SampleDetailPage />
  );
}

function SampleDetailPage() {
  const record = useRecord();
  return record ? (
    <Detail key={record.id} record={record} />
  ) : (
    <NotFoundPage what="This record" />
  );
}

function Detail({ record }: { record: CaseRecord }) {
  const [dialog, setDialog] = useState<"closed" | "open" | "done">("closed");
  const detail = CASE_DETAILS[record.id];
  return (
    <>
      <PageHeader
        back={{ to: "/adverse-events?view=event", label: "Adverse events" }}
        title={record.article.title}
        badges={
          <>
            <StatusBadge status={record.status} />
            <Badge>{TYPE_LABELS[record.type]}</Badge>
            {record.priority && (
              <PriorityBadge priority={record.priority} suffix=" priority" />
            )}
            <SeriousBadge serious={record.serious} />
          </>
        }
        actions={
          isOpen(record) && (
            <>
              <Button
                icon="x"
                variant="danger"
                onClick={() => setDialog("open")}
              >
                Reject
              </Button>
              <ButtonLink
                variant="primary"
                icon="check"
                to={`/adverse-events/${record.id}/approve`}
              >
                Approve
              </ButtonLink>
            </>
          )
        }
      />
      {dialog === "done" && (
        <Notice title="Preview only" tone="info">
          Rejection is not saved in this release.
        </Notice>
      )}
      <div className={layout.split}>
        <ArticleDetails record={record} detail={detail} />
        <RecordSidebar record={record} detail={detail} />
      </div>
      {dialog === "open" && (
        <RejectDialog
          id={record.id}
          onCancel={() => setDialog("closed")}
          onReject={() => setDialog("done")}
        />
      )}
    </>
  );
}
