import type { ReactNode } from "react";
import { useParams } from "react-router";
import { ButtonLink } from "../../components/ui/Button";
import { PageHeader } from "../../components/ui/PageHeader";
import { caseNumber, isRealCaseId } from "../../lib/caseList";

// shortcut: approval, rejection and the comparison of duplicates are not built, so the pages of a real
// case that lead to them show this notice and never sample data; remove the guard of each route when
// its ticket (T24, T23) reads the case from the API.
/** Shows the notice for a real case number, and the page itself for sample ids. */
export function RealCaseGuard({
  children,
  message,
}: {
  children: ReactNode;
  message: string;
}) {
  const { id } = useParams();
  if (!isRealCaseId(id)) return children;
  return (
    <PageHeader
      back={{ to: "/adverse-events?view=event", label: "Adverse events" }}
      title={`Adverse event ${caseNumber(Number(id))}`}
      description={message}
      actions={
        <ButtonLink to={`/adverse-events/${id}`}>
          Open the case detail
        </ButtonLink>
      }
    />
  );
}
