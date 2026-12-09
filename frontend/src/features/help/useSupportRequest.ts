import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  createSupportTicket,
  type SessionInfo,
} from "../../api/client";
import { sameSupportDraft, type SupportDraft } from "../../lib/supportTicket";

type Attempt = { key: string; draft: SupportDraft };
type Result = { ticket_id: string };

export function useSupportRequest(role: SessionInfo["role"]) {
  const request = useRef<AbortController | null>(null);
  const retry = useRef<Attempt | null>(null);
  const [uncertain, setUncertain] = useState<Attempt>();
  const [receipt, setReceipt] = useState<Result>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  useEffect(
    () => () => {
      request.current?.abort();
      request.current = null;
      retry.current = null;
    },
    [],
  );

  async function send(draft: SupportDraft, newTicket = false) {
    if (request.current) return;
    if (uncertain && !newTicket && !sameSupportDraft(draft, uncertain.draft))
      return;
    const reusable =
      uncertain ??
      (retry.current && sameSupportDraft(retry.current.draft, draft)
        ? retry.current
        : null);
    const attempt = (!newTicket && reusable) || {
      key: crypto.randomUUID(),
      draft,
    };
    retry.current = attempt;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError(undefined);
    if (newTicket) setUncertain(undefined);
    const deadline = window.setTimeout(() => controller.abort(), 15_000);
    try {
      const result = await createSupportTicket(
        attempt.draft,
        attempt.key,
        controller.signal,
        role,
      );
      if (request.current === controller) {
        setReceipt(result);
        setUncertain(undefined);
        retry.current = null;
      }
    } catch (failure) {
      if (request.current !== controller) return;
      if (failure instanceof ApiError && failure.code === "support_disabled") {
        setError("Support requests are currently unavailable.");
      } else if (!(failure instanceof ApiError) || failure.status >= 500) {
        setUncertain(attempt);
        setError(
          "We could not confirm whether your request was recorded. Retry the same request to check.",
        );
      } else {
        const messages: Record<number, string> = {
          401: "Your session has expired. Sign in again to continue.",
          403: "The request was blocked. Reload Help and try again.",
          409: "This submission key already belongs to a different request. Start a new request to continue.",
          413: "The request is too large.",
          422: "Check the request fields and try again.",
          429: "Support is at its request limit. Try again later.",
        };
        if (failure.status === 409) retry.current = null;
        setError(
          messages[failure.status] ??
            "The support request could not be recorded.",
        );
      }
    } finally {
      window.clearTimeout(deadline);
      if (request.current === controller) {
        request.current = null;
        setBusy(false);
      }
    }
  }

  return {
    send,
    busy,
    error,
    uncertain,
    receipt,
    clearReceipt: () => setReceipt(undefined),
  };
}
