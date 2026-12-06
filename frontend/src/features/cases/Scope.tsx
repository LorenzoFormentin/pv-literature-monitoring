import { ButtonLink } from "../../components/ui/Button";
import { journalName, noJournal, type View } from "../../lib/caseList";

/** "Showing only …" when the list was opened from a journal or an article; the way back to all. */
export function Scope({
  params,
  view,
  journal,
  article,
}: {
  params: URLSearchParams;
  view: View;
  journal?: string | null;
  article?: string;
}) {
  const journalId = params.get("journal_id");
  const articleId = params.get("article_id");
  const what = articleId
    ? (article ?? "this article")
    : journalId
      ? journalId === noJournal
        ? journalName(null)
        : (journal ?? "this journal")
      : "";
  if (!what) return null;
  return (
    <p>
      Showing only {what}.{" "}
      <ButtonLink variant="ghost" icon="x" to={`/adverse-events?view=${view}`}>
        Show all
      </ButtonLink>
    </p>
  );
}
