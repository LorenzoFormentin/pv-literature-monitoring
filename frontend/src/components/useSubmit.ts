import { useState, type FormEvent } from "react";
import { describe } from "../api/client";

/** Run one request at a time and keep its error message. */
export function useSubmit() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<unknown>, event?: FormEvent) {
    event?.preventDefault();
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(describe(failure));
    } finally {
      setBusy(false);
    }
  }

  return { error, busy, run };
}
