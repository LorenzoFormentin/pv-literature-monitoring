import { useLayoutEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { api, describe } from "../../../api/client";

/** The rejection of a case: the version is read when the dialog opens, one key per reason. */
export function useReject(id: number) {
  const navigate = useNavigate();
  const [dialog, setDialog] = useState<{
    version: number;
    key: string;
    reason?: string;
  }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const active = useRef(false);
  const submitting = useRef(false);

  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);

  async function open() {
    setBusy(true);
    setError("");
    try {
      const current = await api.caseDraft(String(id));
      setDialog({ version: current.version, key: crypto.randomUUID() });
    } catch (failure) {
      setError(describe(failure));
    } finally {
      setBusy(false);
    }
  }

  async function reject(reason: string) {
    if (!dialog || submitting.current) return;
    submitting.current = true;
    const key =
      dialog.reason === undefined || dialog.reason === reason
        ? dialog.key
        : crypto.randomUUID();
    setDialog({ ...dialog, key, reason });
    setBusy(true);
    setError("");
    try {
      await api.rejectCase(id, key, {
        expected_version: dialog.version,
        reason,
      });
      if (active.current) navigate("/adverse-events?view=event");
    } catch (failure) {
      setError(describe(failure));
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  function cancel() {
    setDialog(undefined);
    setError("");
  }

  return { isOpen: Boolean(dialog), busy, error, open, reject, cancel };
}
