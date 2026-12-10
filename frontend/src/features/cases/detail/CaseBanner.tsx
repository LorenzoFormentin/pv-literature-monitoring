import { ButtonLink } from "../../../components/ui/Button";
import { Notice } from "../../../components/ui/Notice";
import type { CaseDetail } from "../../../lib/caseDetail";

export function CaseBanner({ record }: { record: CaseDetail["case"] }) {
  const compare = `/duplicates/${record.id}`;
  if (record.status === "excluded_rejected")
    return (
      <Notice title="Rejected">
        {record.rejection_reason ?? "No reason recorded."}
      </Notice>
    );
  if (record.status === "excluded_duplicate")
    return (
      <Notice title="Excluded as a duplicate">
        <ButtonLink to={compare}>View comparison</ButtonLink>
      </Notice>
    );
  if (record.type !== "possible_duplicate") return null;
  return (
    <Notice title="Possible duplicate" tone="warning">
      <p>Decide on the match before you approve this case.</p>
      <ButtonLink to={compare}>Compare</ButtonLink>
    </Notice>
  );
}
