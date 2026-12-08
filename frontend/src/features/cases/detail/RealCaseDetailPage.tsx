import { Badge } from "../../../components/ui/Badge";
import { ButtonLink } from "../../../components/ui/Button";
import { ErrorText } from "../../../components/ui/ErrorText";
import layout from "../../../components/ui/Layout.module.css";
import { Notice } from "../../../components/ui/Notice";
import { PageHeader } from "../../../components/ui/PageHeader";
import { TYPE_LABELS } from "../../../lib/cases";
import { caseNumber } from "../../../lib/caseList";
import { NotFoundPage } from "../../NotFoundPage";
import { ListPriority, ListSeriousness, StatusBadge } from "../badges";
import { RejectDialog } from "../RejectDialog";
import { ReportDownload } from "../ReportDownload";
import { ArticleCard } from "./ArticleCard";
import { CaseDataCard } from "./CaseDataCard";
import { PassagesList } from "./PassagesList";
import { RecordCard } from "./RecordCard";
import { ScreeningCard, SourceCard } from "./SidebarCards";
import { useCaseDetail } from "./useCaseDetail";
import { Button } from "../../../components/ui/Button";

/** The operational detail and entry points for an authenticated clinical review. */
export function RealCaseDetailPage({ id }: { id: number }) {
  const { data, error, reload } = useCaseDetail(id);
  const navigate = useNavigate();
  const [dialog, setDialog] = useState<{
    version: number;
    key: string;
    reason?: string;
  }>();
  const [busy, setBusy] = useState(false);
  const [rejectError, setRejectError] = useState("");
  const active = useRef(false);
  const submitting = useRef(false);

  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);

  async function openReject() {
    setBusy(true);
    setRejectError("");
    try {
      const current = await api.caseDraft(String(id));
      setDialog({ version: current.version, key: crypto.randomUUID() });
    } catch (failure) {
      setRejectError(describe(failure));
    } finally {
      setBusy(false);
    }
  }

  async function reject(reason: string) {
    if (!dialog || submitting.current) return;
    submitting.current = true;
    const key =
      dialog.reason === undefined || dialog.reason === reason
        ? dialog.key
        : crypto.randomUUID();
    setDialog({ ...dialog, key, reason });
    setBusy(true);
    setRejectError("");
    try {
      await api.rejectCase(id, key, {
        expected_version: dialog.version,
        reason,
      });
      if (active.current) navigate("/adverse-events?view=event");
    } catch (failure) {
      setRejectError(describe(failure));
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  if (data === null) return <NotFoundPage what="This case" />;
  if (error)
    return (
      <>
        <ErrorText>{error}</ErrorText>
        <Button onClick={() => void reload()}>Retry</Button>
      </>
    );
  if (!data) return <p className="muted">Loading…</p>;
  const record = data.case;
  const open =
    record.status === "to_be_reviewed" || record.status === "in_progress";
  const substance =
    data.fields.find((f) => f.key === "active_substance")?.value ?? null;
  return (
    <>
      <PageHeader
        back={{ to: "/adverse-events?view=event", label: "Adverse events" }}
        title={data.article.title}
        badges={
          <>
            <StatusBadge status={record.status} />
            <Badge dot={false}>{TYPE_LABELS[record.type]}</Badge>
            {record.priority && (
              <ListPriority value={record.priority} suffix=" priority" />
            )}
            <ListSeriousness value={record.seriousness} />
          </>
        }
        actions={
          open ? (
            <>
              <Button
                icon="x"
                disabled={busy}
                onClick={() => void openReject()}
              >
                Reject
              </Button>
              <ButtonLink
                to={`/adverse-events/${id}/approve`}
                variant="primary"
                icon="pen-line"
              >
                Open draft
              </ButtonLink>
            </>
          ) : record.status === "approved" ? (
            <>
              <ButtonLink
                to={`/adverse-events/${id}/approved`}
                icon="file-text"
              >
                Approved report
              </ButtonLink>
              {record.report_id && (
                <ReportDownload
                  caseId={String(id)}
                  reportId={record.report_id}
                />
              )}
            </>
          ) : null
        }
      />
      {dialog ? (
        <RejectDialog
          id={caseNumber(id)}
          busy={busy}
          error={rejectError}
          onCancel={() => {
            setDialog(undefined);
            setRejectError("");
          }}
          onReject={(reason) => void reject(reason)}
        />
      ) : (
        rejectError && <ErrorText>{rejectError}</ErrorText>
      )}
      {record.type === "possible_duplicate" && (
        <Notice title="Possible duplicate">
          <ButtonLink to={`/duplicates/${id}`}>
            Open duplicate review
          </ButtonLink>
        </Notice>
      )}
      <div className={layout.split}>
        <div className={layout.stack}>
          <ArticleCard article={data.article}>
            <PassagesList detail={data} />
          </ArticleCard>
          <CaseDataCard fields={data.fields} />
        </div>
        <div className={layout.stack}>
          <RecordCard record={record} substance={substance} />
          <ScreeningCard screening={data.screening} />
          <SourceCard url={data.article.url} />
        </div>
      </div>
    </>
  );
}
import { useLayoutEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { api, describe } from "../../../api/client";
