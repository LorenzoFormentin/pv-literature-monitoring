import { Card } from "../../../components/ui/Card";
import { ExternalLink } from "../../../components/ui/Cells";
import { DefinitionList } from "../../../components/ui/DefinitionList";
import { journalName, kindLabel } from "../../../lib/caseList";
import {
  NOT_STATED,
  retrievedLabel,
  safeLink,
  shortLink,
  type CaseDetail,
} from "../../../lib/caseDetail";
import type { ReactNode } from "react";

const stated = (value: string | number | null | undefined): ReactNode =>
  value ? value : <span className="muted">{NOT_STATED}</span>;

export function ArticleCard({
  article,
  children,
}: {
  article: CaseDetail["article"];
  children?: ReactNode;
}) {
  const citation = safeLink(article.url);
  const kind = kindLabel(article.source_type, article.access_type);
  return (
    <Card title="Article details">
      <DefinitionList
        items={[
          ["Title", article.title],
          [
            "Authors",
            stated(article.authors.length ? article.authors.join(", ") : null),
          ],
          ["Journal", `${journalName(article.journal_name)} · ${kind}`],
          ["Year", stated(article.year)],
          // The issue is not stored: only the volume (TODO(info-mancante), ADR 0017).
          ["Volume · issue", stated(article.volume)],
          ["Pages", stated(article.pages)],
          [
            "DOI",
            article.doi && article.doi_url ? (
              <ExternalLink href={article.doi_url}>{article.doi}</ExternalLink>
            ) : (
              stated(article.doi)
            ),
          ],
          [
            "Citation link",
            citation ? (
              <ExternalLink href={citation}>{shortLink(citation)}</ExternalLink>
            ) : (
              stated(null)
            ),
          ],
          ["Retrieved", retrievedLabel(article.discovered_at)],
        ]}
      />
      <h3>Abstract</h3>
      {/* TODO(info-mancante): the abstract is not stored anywhere yet (ADR 0017). */}
      <p className="muted">Abstract not available.</p>
      {children}
    </Card>
  );
}
