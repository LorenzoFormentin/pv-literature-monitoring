import { Link } from "react-router";
import { ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import type { DashboardInfo } from "../../lib/dashboard";

export function DuplicatesSummary({ data }: { data: DashboardInfo }) {
  return (
    <Card
      title="Duplicates to verify"
      aside={
        <ButtonLink to="/duplicates" variant="primary" icon="git-compare">
          Duplicates · {data.duplicates.pending}
        </ButtonLink>
      }
    >
      <p>
        {data.duplicates.article} article pairs · {data.duplicates.case} case
        pairs · {data.cases_awaiting_duplicate_review} cases awaiting duplicate
        review · {data.cases_excluded_duplicate} cases excluded
        {data.duplicates.late > 0 && (
          <>
            {" · "}
            <Link to="/duplicates?late=true">{data.duplicates.late} late</Link>
          </>
        )}
      </p>
    </Card>
  );
}
