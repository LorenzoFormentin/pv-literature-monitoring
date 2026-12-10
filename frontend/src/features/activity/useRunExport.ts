import { useEffect, useRef, useState } from "react";
import { ApiError, api, describe, type ExportStatus } from "../../api/client";

export type Format = "word" | "json";
const WAIT = 2000;
const TRIES = 90; // the worker picks up exports every 20 s, one step at a time

const pause = (signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, WAIT);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(new Error("aborted"));
    });
  });

/** One click: ask for the export of a search, wait for the file, download it (ADR 0025). */
export function useRunExport(run: number) {
  const [busy, setBusy] = useState<Format>();
  const [error, setError] = useState("");
  const control = useRef<AbortController | null>(null);
  useEffect(() => () => control.current?.abort(), []);

  async function attempt(
    format: Format,
    refresh: boolean,
    signal: AbortSignal,
  ) {
    let status: ExportStatus = await api.requestExport(
      { scope: { kind: "run", run_id: run }, refresh },
      crypto.randomUUID(),
      signal,
    );
    for (let tries = 0; tries < TRIES; tries++) {
      const file = status.artifacts.find((item) => item.format === format);
      if (file?.state === "available")
        return api.downloadActivity(status.id, format, file.version, signal);
      if (status.state === "failed" || file?.state === "failed")
        throw new Error("The export failed.");
      await pause(signal);
      status = await api.activityExport(status.id, signal);
    }
    throw new Error("The file is not ready yet. Try again in a moment.");
  }

  async function download(format: Format) {
    if (control.current && busy) return;
    const next = new AbortController();
    control.current = next;
    setBusy(format);
    setError("");
    try {
      // An older capture can be refused when the data it shows changed: take a new one.
      await attempt(format, false, next.signal).catch((failure: unknown) => {
        if (!(failure instanceof ApiError)) throw failure;
        return attempt(format, true, next.signal);
      });
    } catch (failure) {
      if (!next.signal.aborted)
        setError(
          failure instanceof ApiError || !(failure instanceof Error)
            ? describe(failure)
            : failure.message,
        );
    } finally {
      if (!next.signal.aborted) setBusy(undefined);
    }
  }

  return { busy, error, download };
}
