import { Loading } from "../../components/ui/Loading";
import { useCallback, useEffect } from "react";
import { api } from "../../api/client";
import { Card } from "../../components/ui/Card";
import { DefinitionList } from "../../components/ui/DefinitionList";
import { ErrorText } from "../../components/ui/ErrorText";
import { Notice } from "../../components/ui/Notice";
import { PageHeader } from "../../components/ui/PageHeader";
import { useResource } from "../../components/useResource";
import { caseNumber } from "../../lib/caseList";
import { StatusBadge } from "./badges";
import { ReportDownload } from "./ReportDownload";

export function RealApprovedPage({ id }: { id: string }) {
  const load = useCallback(() => api.approvedCase(id), [id]);
  const { data, error, reload } = useResource(load);
  const report = data?.report;
  const state = report?.state;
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
  return (
    <>
      <PageHeader
        back={{ to: `/adverse-events/${id}`, label: "Case detail" }}
        title={data?.sheet.citation.title ?? caseNumber(Number(id))}
        badges={data && <StatusBadge status="approved" />}
        actions={
          report?.state === "available" && (
            <ReportDownload caseId={id} reportId={report.id} />
          )
        }
      />
      {error && <ErrorText>{error}</ErrorText>}
      {!data && !error && <Loading />}
      {data && (
        <>
          <Notice
            title={
              report?.state === "available"
                ? "Word report available"
                : report?.state === "failed"
                  ? "Word report generation failed"
                  : report?.state === "generating"
                    ? "Word report generating"
                    : "Word report pending"
            }
          >
            The clinical approval is recorded.
          </Notice>
          <Card title="Report">
            <DefinitionList
              items={[
                [
                  "Approved",
                  new Date(data.approved_at).toLocaleString("en-GB", {
                    timeZone: "UTC",
                  }) + " UTC",
                ],
                ["Authenticated role", data.role],
                ["Justification", data.justification],
                ["Sheet version", String(data.version)],
                ["Template", report?.template_version ?? "Pending"],
              ]}
            />
          </Card>
        </>
      )}
    </>
  );
}
