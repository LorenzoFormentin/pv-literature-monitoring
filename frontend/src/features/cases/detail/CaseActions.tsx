import { Button, ButtonLink } from "../../../components/ui/Button";
import type { CaseDetail } from "../../../lib/caseDetail";
import { ReportDownload } from "../ReportDownload";

export function CaseActions({
  record,
  canApprove,
  busy,
  onReject,
}: {
  record: CaseDetail["case"];
  canApprove: boolean;
  busy: boolean;
  onReject: () => void;
}) {
  const path = `/adverse-events/${record.id}`;
  if (record.status === "approved")
    return (
      <>
        <ButtonLink to={`${path}/approved`} icon="file-text">
          View report
        </ButtonLink>
        {record.report_id && (
          <ReportDownload
            caseId={String(record.id)}
            reportId={record.report_id}
          />
        )}
      </>
    );
  if (record.status !== "to_be_reviewed" && record.status !== "in_progress")
    return null;
  const label =
    record.status === "in_progress"
      ? "Continue draft"
      : canApprove
        ? "Approve"
        : "Open draft";
  return (
    <>
      <Button icon="x" variant="danger" disabled={busy} onClick={onReject}>
        Reject
      </Button>
      {record.type === "possible_duplicate" ? (
        <Button
          variant="primary"
          icon="check"
          disabled
          title="Resolve the duplicate check first."
        >
          {label}
        </Button>
      ) : (
        <ButtonLink to={`${path}/approve`} variant="primary" icon="check">
          {label}
        </ButtonLink>
      )}
    </>
  );
}
