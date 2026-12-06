import { Card } from "../../../components/ui/Card";
import { ExternalLink } from "../../../components/ui/Cells";
import { safeLink, type CaseDetail } from "../../../lib/caseDetail";

export function ScreeningCard({
  screening,
}: {
  screening: CaseDetail["screening"];
}) {
  return (
    <Card title="Why it was flagged">
      {screening ? (
        <>
          <p className="muted">{screening.reason}</p>
          <p className="caption">
            Criteria {screening.criteria_version} · prompt{" "}
            {screening.prompt_version} · {screening.model}
          </p>
        </>
      ) : (
        <p className="muted">No screening result recorded.</p>
      )}
    </Card>
  );
}

export function SourceCard({ url }: { url: string | null }) {
  const link = safeLink(url);
  return (
    <Card title="Source">
      {link ? (
        <>
          <p className="muted">
            Read the full article on the publisher’s site.
          </p>
          <ExternalLink href={link}>Open source article</ExternalLink>
        </>
      ) : (
        <p className="muted">No link to the source article was recorded.</p>
      )}
    </Card>
  );
}
