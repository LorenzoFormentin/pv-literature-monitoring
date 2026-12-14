import type { ReactNode } from "react";
import { Card } from "../../../components/ui/Card";
import { ExternalLink } from "../../../components/ui/Cells";
import { journalName, kindLabel } from "../../../lib/caseList";
import {
  NOT_STATED,
  retrievedLabel,
  safeLink,
  shortLink,
  type CaseDetail,
} from "../../../lib/caseDetail";
import styles from "./detail.module.css";

type Item = [label: string, value: ReactNode, wide?: boolean];

export function ArticleCard({ article }: { article: CaseDetail["article"] }) {
  const citation = safeLink(article.url);
  const kind = kindLabel(article.source_type, article.access_type);
  const stated = (value: ReactNode) =>
    value || <span className="muted">{NOT_STATED}</span>;
  const items: Item[] = [
    ["Title", article.title, true],
    ["Authors", stated(article.authors.join(", ")), true],
    ["Journal", `${journalName(article.journal_name)} · ${kind}`],
    // The issue is not stored: only the volume (TODO(info-mancante), ADR 0017).
    [
      "Year, volume, pages",
      stated(
        [article.year, article.volume, article.pages]
          .filter(Boolean)
          .join("; "),
      ),
    ],
    [
      "DOI",
      article.doi && article.doi_url ? (
        <ExternalLink href={article.doi_url}>{article.doi}</ExternalLink>
      ) : (
        stated(article.doi)
      ),
    ],
    [
      "Source link",
      citation ? (
        <ExternalLink href={citation}>{shortLink(citation)}</ExternalLink>
      ) : (
        stated(null)
      ),
      true,
    ],
  ];
  return (
    <Card title="Article">
      <p className="muted">Retrieved {retrievedLabel(article.discovered_at)}</p>
      <dl className={styles.facts}>
        {items.map(([label, value, wide]) => (
          <div key={label} className={wide ? styles.wide : undefined}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
