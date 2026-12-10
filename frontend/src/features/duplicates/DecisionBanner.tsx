import { useCallback } from "react";
import { api, type DuplicateDetail } from "../../api/client";
import { Notice } from "../../components/ui/Notice";
import { useResource } from "../../components/useResource";

/** What was decided and why, or why nothing can be decided. */
export function DecisionBanner({ detail }: { detail: DuplicateDetail }) {
  const { level, id, state } = detail;
  const load = useCallback(
    () => api.duplicateHistory(level, id),
    // The state is a dependency: a decision just taken must be read again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [level, id, state],
  );
  const history = useResource(load).data?.items[0];
  if (state === "pending") return null;
  if (state === "unavailable")
    return (
      <Notice title="No decision possible" tone="info">
        One of the two cases has been excluded.
      </Notice>
    );
  return (
    <Notice
      title={state === "confirmed" ? "Confirmed duplicate" : "Not a duplicate"}
      tone={state === "confirmed" ? "info" : "success"}
    >
      {history?.justification}
      {detail.has_new_evidence &&
        " New evidence has been recorded since this decision."}
    </Notice>
  );
}
