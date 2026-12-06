import { useCallback, useEffect, useRef, useState } from "react";
import { describe } from "../api/client";

/** Data read from the API when the component appears; reload() reads it again.
 * `load` must keep the same identity between renders (an `api` method does). */
export function useResource<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const latest = useRef(0);
  const reload = useCallback(() => {
    const request = ++latest.current;
    // An older answer that arrives late must not replace a newer one.
    return load().then(
      (value) => {
        if (request !== latest.current) return;
        setData(value);
        setError("");
      },
      (failure: unknown) => {
        if (request === latest.current) setError(describe(failure));
      },
    );
  }, [load]);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, reload };
}
