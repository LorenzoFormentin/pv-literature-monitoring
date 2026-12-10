import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { ErrorText } from "../../../components/ui/ErrorText";
import { ExternalLink } from "../../../components/ui/Cells";
import { Loading } from "../../../components/ui/Loading";
import { caseNumber } from "../../../lib/caseList";
import { caseTitle, safeLink } from "../../../lib/caseDetail";
import { NotFoundPage } from "../../NotFoundPage";
import { RejectDialog } from "../RejectDialog";
import { ArticleCard } from "./ArticleCard";
import { CaseActions } from "./CaseActions";
import { CaseBanner } from "./CaseBanner";
import { CaseDataCard } from "./CaseDataCard";
import { CaseHeader } from "./CaseHeader";
import styles from "./detail.module.css";
import { PassagesList } from "./PassagesList";
import { RecordCard } from "./RecordCard";
import { SeriousnessControl } from "./SeriousnessControl";
import { ScreeningCard } from "./SidebarCards";
import { useCaseDetail } from "./useCaseDetail";
import { useReject } from "./useReject";

/** The operational detail and entry points for an authenticated clinical review. */
export function RealCaseDetailPage({ id }: { id: number }) {
  const { data, error, reload } = useCaseDetail(id);
  const rejection = useReject(id);
  if (data === null) return <NotFoundPage what="This case" />;
  if (error)
    return (
      <>
        <ErrorText>{error}</ErrorText>
        <Button onClick={() => void reload()}>Retry</Button>
      </>
    );
  if (!data) return <Loading />;
  const { detail, draft } = data;
  const record = detail.case;
  const value = (key: string) =>
    detail.fields.find((f) => f.key === key)?.value ?? null;
  const link = safeLink(detail.article.url);
  return (
    <>
      <CaseHeader
        record={record}
        back={{ to: "/adverse-events?view=event", label: "Adverse events" }}
        title={caseTitle(
          value("active_substance"),
          value("meddra_preferred_term") ?? value("reported_term"),
          detail.article.title,
        )}
        actions={
          <CaseActions
            record={record}
            canApprove={Boolean(draft?.can_approve)}
            busy={rejection.busy}
            onReject={() => void rejection.open()}
          />
        }
      />
      {rejection.isOpen ? (
        <RejectDialog
          id={caseNumber(id)}
          busy={rejection.busy}
          error={rejection.error}
          onCancel={rejection.cancel}
          onReject={(reason) => void rejection.reject(reason)}
        />
      ) : (
        <ErrorText>{rejection.error}</ErrorText>
      )}
      <CaseBanner record={record} />
      <div className={styles.grid}>
        <div className={styles.column}>
          <PassagesList detail={detail} />
          <ArticleCard article={detail.article} />
          <Card title="Abstract">
            {/* TODO(info-mancante): the abstract is not stored anywhere yet (ADR 0017). */}
            <p className="muted">Abstract not available.</p>
          </Card>
          <CaseDataCard fields={detail.fields} />
        </div>
        <aside className={styles.column} aria-label="Case record">
          <RecordCard record={record} substance={value("active_substance")}>
            {draft && (
              <SeriousnessControl
                key={draft.version}
                id={id}
                draft={draft}
                blocked={record.type === "possible_duplicate"}
                onSaved={reload}
              />
            )}
          </RecordCard>
          <ScreeningCard screening={detail.screening} />
          {link && <ExternalLink href={link}>Open source article</ExternalLink>}
        </aside>
      </div>
    </>
  );
}
