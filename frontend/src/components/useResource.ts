import { useCallback, useEffect, useState } from "react";
import { describe } from "../api/client";

/** Data read from the API when the component appears; reload() reads it again.
 * `load` must keep the same identity between renders (an `api` method does). */
export function useResource<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const reload = useCallback(
    () =>
      load().then(
        (value) => {
          setData(value);
          setError("");
        },
        (failure: unknown) => setError(describe(failure)),
      ),
    [load],
  );
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, reload };
}
