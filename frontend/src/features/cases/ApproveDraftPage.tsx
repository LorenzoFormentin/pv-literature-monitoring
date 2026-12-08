import { useNavigate, useParams } from "react-router";
import { Card } from "../../components/ui/Card";
import layout from "../../components/ui/Layout.module.css";
import { PageHeader } from "../../components/ui/PageHeader";
import { isOpen } from "../../lib/cases";
import { isRealCaseId } from "../../lib/caseList";
import { CASE_DETAILS } from "../../mocks/caseDetail";
import { NotFoundPage } from "../NotFoundPage";
import { ApprovalPanel } from "./ApprovalPanel";
import { DraftForm } from "./DraftForm";
import { RealDraftPage } from "./RealDraftPage";
import { useRecord } from "./useRecord";

export function ApproveDraftPage() {
  const { id } = useParams();
  return isRealCaseId(id) && id ? (
    <RealDraftPage key={id} id={id} />
  ) : (
    <SampleDraftPage />
  );
}

function SampleDraftPage() {
  const record = useRecord();
  const navigate = useNavigate();
  if (!record || !isOpen(record))
    return <NotFoundPage what="A draft for this record" />;
  const back = { to: `/adverse-events/${record.id}`, label: record.id };
  if (!CASE_DETAILS[record.id])
    return (
      <PageHeader
        back={back}
        title={`Approve ${record.id}`}
        description="The sample data has a draft report for AE-0026 only."
      />
    );
  return (
    <>
      <PageHeader
        back={back}
        title={`Approve ${record.id}`}
        description="A draft report was created from the article. Check every field, add your justification, then confirm."
      />
      <div className={layout.split}>
        <div className={layout.stack}>
          <Card title={record.article.title}>
            <p className="caption">
              {record.journal.name} · {CASE_DETAILS[record.id].volumeIssue}
            </p>
          </Card>
          <DraftForm />
        </div>
        <ApprovalPanel
          onConfirm={() =>
            navigate(`/adverse-events/${record.id}/approved`, {
              state: { preview: true },
            })
          }
        />
      </div>
    </>
  );
}
