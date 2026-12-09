import { useEffect, useState } from "react";
import { describe } from "../../api/client";

type State<T> = { request: string; data?: T; error?: string };

export function useActivity<T>(
  request: string,
  load: (signal: AbortSignal) => Promise<T>,
) {
  const [state, setState] = useState<State<T>>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    void load(abort.signal).then(
      (data) => {
        if (!abort.signal.aborted) setState({ request, data });
      },
      (error: unknown) => {
        if (!abort.signal.aborted)
          setState({ request, error: describe(error) });
      },
    );
    return () => abort.abort();
  }, [request, load, attempt]);
  return {
    ...(state?.request === request ? state : {}),
    retry: () => {
      setState(undefined);
      setAttempt((value) => value + 1);
    },
  };
}
