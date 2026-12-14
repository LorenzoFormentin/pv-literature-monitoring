import { useCallback, useEffect } from "react";
import { api } from "../../api/client";
import { ErrorText } from "../../components/ui/ErrorText";
import { Loading } from "../../components/ui/Loading";
import { Notice } from "../../components/ui/Notice";
import { PageHeader } from "../../components/ui/PageHeader";
import { useResource } from "../../components/useResource";
import { caseTitle } from "../../lib/caseDetail";
import { caseNumber } from "../../lib/caseList";
import { NextCase } from "../dashboard/NextCase";
import { ArticleCard } from "./detail/ArticleCard";
import { CaseHeader } from "./detail/CaseHeader";
import styles from "./detail/detail.module.css";
import { ReportCard } from "./ReportCard";

export function RealApprovedPage({ id }: { id: string }) {
  const load = useCallback(
    async () => ({
      approved: await api.approvedCase(id),
      detail: await api.caseDetail(Number(id)),
    }),
    [id],
  );
  const { data, error, reload } = useResource(load);
  const state = data?.approved.report?.state;
  useEffect(() => {
    if (state !== "pending" && state !== "generating") return;
    let active = true;
    let timer: number;
    function schedule() {
      timer = window.setTimeout(() => {
        void reload().then(() => {
          if (active) schedule();
        });
      }, 3000);
    }
    schedule();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [state, reload]);
  const back = { to: `/adverse-events/${id}`, label: "Case detail" };
  if (!data)
    return (
      <>
        <PageHeader title={caseNumber(Number(id))} back={back} />
        {error ? <ErrorText>{error}</ErrorText> : <Loading />}
      </>
    );
  const { approved, detail } = data;
  const value = (key: string) =>
    detail.fields.find((f) => f.key === key)?.value ?? null;
  // The approved citation, with the operator's corrections, in place of the acquired one.
  const cited = approved.sheet.citation;
  const article = {
    ...detail.article,
    title: cited.title ?? detail.article.title,
    authors: cited.authors ?? [],
    journal_name: cited.journal,
    year: cited.year,
    volume: cited.volume,
    pages: cited.pages,
    doi: cited.doi,
    doi_url: cited.doi === detail.article.doi ? detail.article.doi_url : null,
    url: cited.citation_url,
  };
  return (
    <>
      <CaseHeader
        record={detail.case}
        back={back}
        title={caseTitle(
          value("active_substance"),
          value("meddra_preferred_term") ?? value("reported_term"),
          article.title,
        )}
        actions={<NextCase label="Next case" />}
      />
      <ErrorText>{error}</ErrorText>
      <Notice title="Case approved">
        {state === "available"
          ? "The report is ready and the decision is recorded in the activity log."
          : state === "failed"
            ? "The decision is recorded. The Word report could not be generated."
            : "The decision is recorded. The Word report is being prepared."}
      </Notice>
      <div className={styles.grid}>
        <div className={styles.column}>
          <ArticleCard article={article} />
        </div>
        <aside className={styles.column} aria-label="Report">
          <ReportCard id={id} data={approved} />
        </aside>
      </div>
    </>
  );
}
