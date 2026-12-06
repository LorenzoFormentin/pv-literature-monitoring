import { useCallback } from "react";
import { api, ApiError } from "../../../api/client";
import { useResource } from "../../../components/useResource";

/** The case from the API: `data` is null when there is no such case, undefined while it is read. */
export function useCaseDetail(id: number) {
  const load = useCallback(
    () =>
      api.caseDetail(id).catch((failure: unknown) => {
        if (failure instanceof ApiError && failure.status === 404) return null;
        throw failure;
      }),
    [id],
  );
  return useResource(load);
}
