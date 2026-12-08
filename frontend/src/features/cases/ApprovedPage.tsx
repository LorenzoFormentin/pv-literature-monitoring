import { useLocation, useParams } from "react-router";
import { Badge } from "../../components/ui/Badge";
import { PendingButton } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { DefinitionList } from "../../components/ui/DefinitionList";
import layout from "../../components/ui/Layout.module.css";
import { Notice } from "../../components/ui/Notice";
import { PageHeader } from "../../components/ui/PageHeader";
import { TYPE_LABELS } from "../../lib/cases";
import { isRealCaseId } from "../../lib/caseList";
import { formatDay } from "../../lib/format";
import { REPORT } from "../../mocks/caseDetail";
import { NotFoundPage } from "../NotFoundPage";
import { SeriousBadge, StatusBadge } from "./badges";
import { RealApprovedPage } from "./RealApprovedPage";
import { useRecord } from "./useRecord";

export function ApprovedPage() {
  const { id } = useParams();
  return id && isRealCaseId(id) ? (
    <RealApprovedPage key={id} id={id} />
  ) : (
    <SampleApprovedPage />
  );
}

function SampleApprovedPage() {
  const record = useRecord();
  const preview = useLocation().state?.preview === true;
  if (!record || (record.status !== "approved" && !preview))
    return <NotFoundPage what="An approved report for this record" />;
  return (
    <>
      <PageHeader
        back={{ to: "/adverse-events?view=event", label: "Adverse events" }}
        title={record.article.title}
        badges={
          <>
            <StatusBadge status="approved" />
            <Badge dot={false}>{TYPE_LABELS.possible_adverse_case}</Badge>
            <SeriousBadge serious={record.serious} />
          </>
        }
        actions={
          <PendingButton variant="primary" icon="download">
            Download Word report
          </PendingButton>
        }
      />
      <Notice
        title={
          preview ? "Preview only" : "Report approved and Word file created"
        }
      >
        {preview
          ? "Nothing is saved and no Word file is created in this release."
          : "The Word report stays available here, in the event list and in the activity log."}
      </Notice>
      <div className={layout.split}>
        <Card title="Report">
          <DefinitionList
            items={[
              ["File", REPORT.file.replace("AE-0026", record.id)],
              ["Generated", REPORT.generated],
              ["Approved by", REPORT.approvedBy],
              ["Justification", REPORT.justification],
              ["Downloads", REPORT.downloads],
            ]}
          />
        </Card>
        <Card title="Article">
          <DefinitionList
            items={[
              ["Authors", record.article.authors],
              ["Journal", record.journal.name],
              ["Found date (day zero)", formatDay(record.dayZero)],
            ]}
          />
        </Card>
      </div>
    </>
  );
}
