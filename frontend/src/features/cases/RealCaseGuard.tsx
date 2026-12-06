import type { ReactNode } from "react";
import { useParams } from "react-router";
import { ButtonLink } from "../../components/ui/Button";
import { PageHeader } from "../../components/ui/PageHeader";
import { caseNumber, isRealCaseId } from "../../lib/caseList";

// shortcut: until T18 the pages of a case hold sample data only, so a real case (its number in the
// address) gets this notice and never a sample record; remove the guard when T18 reads the case.
/** Shows the pending notice for a real case number, and the page itself for sample ids. */
export function RealCaseGuard({ children }: { children: ReactNode }) {
  const { id } = useParams();
  if (!isRealCaseId(id)) return children;
  return (
    <PageHeader
      back={{ to: "/adverse-events?view=event", label: "Adverse events" }}
      title={`Adverse event ${caseNumber(Number(id))}`}
      description="The case detail arrives with T18."
      actions={
        <ButtonLink to="/adverse-events?view=event">
          Back to the list
        </ButtonLink>
      }
    />
  );
}
