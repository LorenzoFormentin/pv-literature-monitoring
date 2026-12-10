import { useCallback } from "react";
import { api } from "../../api/client";
import { ButtonLink } from "../../components/ui/Button";
import { useResource } from "../../components/useResource";
import { caseLink } from "../../lib/caseList";
import { QUEUE_QUERY } from "../../lib/dashboard";

/** Opens the first case of the work queue; nothing when the queue is clear. */
export function NextCase({ label }: { label: string }) {
  const load = useCallback(() => api.caseEvents(QUEUE_QUERY), []);
  const next = useResource(load).data?.items[0];
  if (!next) return null;
  return (
    <ButtonLink
      variant="primary"
      icon="chevron-right"
      to={
        next.type === "possible_duplicate"
          ? `/duplicates/${next.id}`
          : caseLink(next)
      }
    >
      {label}
    </ButtonLink>
  );
}
