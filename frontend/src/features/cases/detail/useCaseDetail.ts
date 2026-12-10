import { useCallback } from "react";
import { api, ApiError } from "../../../api/client";
import { useResource } from "../../../components/useResource";

const OPEN = ["to_be_reviewed", "in_progress"];

/**
 * The case from the API, with its draft while it is open (reading a draft changes nothing).
 * `data` is null when there is no such case, undefined while it is read.
 */
export function useCaseDetail(id: number) {
  const load = useCallback(async () => {
    try {
      const detail = await api.caseDetail(id);
      const draft = OPEN.includes(detail.case.status)
        ? await api.caseDraft(String(id)).catch(() => undefined)
        : undefined;
      return { detail, draft };
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) return null;
      throw failure;
    }
  }, [id]);
  return useResource(load);
}
