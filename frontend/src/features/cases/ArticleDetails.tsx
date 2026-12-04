import { Card } from "../../components/ui/Card";
import { ExternalLink } from "../../components/ui/Cells";
import { DefinitionList } from "../../components/ui/DefinitionList";
import type { CaseRecord } from "../../lib/cases";
import type { CaseDetail } from "../../mocks/caseDetail";
import { Passages } from "./Passages";

export function ArticleDetails({
  record,
  detail,
}: {
  record: CaseRecord;
  detail?: CaseDetail;
}) {
  const { article, journal } = record;
  const more: [string, React.ReactNode][] = detail
    ? [
        ["Volume · issue", detail.volumeIssue],
        ["Pages", detail.pages],
        [
          "DOI",
          <ExternalLink href={`https://doi.org/${detail.doi}`}>
            {detail.doi}
          </ExternalLink>,
        ],
        [
          "Citation link",
          <ExternalLink href={detail.citationUrl}>
            {detail.citationUrl}
          </ExternalLink>,
        ],
        ["Retrieved", detail.retrieved],
      ]
    : [];
  return (
    <Card title="Article details">
      <DefinitionList
        items={[
          ["Title", article.title],
          ["Authors", article.authors],
          ["Journal", journal.name],
          ["Year", article.year],
          ...more,
        ]}
      />
      {detail ? (
        <>
          <h3>Abstract</h3>
          <p className="muted">{detail.abstract}</p>
          <Passages passages={detail.passages} />
        </>
      ) : (
        <p className="muted">No further article details in the sample data.</p>
      )}
    </Card>
  );
}
