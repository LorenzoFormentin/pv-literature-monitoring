import { Badge } from "../../../components/ui/Badge";
import { PendingButton } from "../../../components/ui/Button";
import { ErrorText } from "../../../components/ui/ErrorText";
import layout from "../../../components/ui/Layout.module.css";
import { Notice } from "../../../components/ui/Notice";
import { PageHeader } from "../../../components/ui/PageHeader";
import { TYPE_LABELS } from "../../../lib/cases";
import { NotFoundPage } from "../../NotFoundPage";
import { ListPriority, ListSeriousness, StatusBadge } from "../badges";
import { ArticleCard } from "./ArticleCard";
import { CaseDataCard } from "./CaseDataCard";
import { PassagesList } from "./PassagesList";
import { RecordCard } from "./RecordCard";
import { ScreeningCard, SourceCard } from "./SidebarCards";
import { useCaseDetail } from "./useCaseDetail";
import { Button } from "../../../components/ui/Button";

/** A real case, read from the API (T18). Approval and rejection arrive with T24: nothing is written. */
export function RealCaseDetailPage({ id }: { id: number }) {
  const { data, error, reload } = useCaseDetail(id);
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
          open && (
            <>
              <PendingButton icon="x">Reject</PendingButton>
              <PendingButton variant="primary" icon="check">
                Approve
              </PendingButton>
            </>
          )
        }
      />
      {record.type === "possible_duplicate" && (
        <Notice title="Possible duplicate">
          The comparison with the other case arrives with T23.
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
