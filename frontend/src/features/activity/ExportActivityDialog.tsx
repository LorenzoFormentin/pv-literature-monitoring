import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ApiError,
  api,
  describe,
  type ExportCommand,
  type ExportStatus,
} from "../../api/client";
import { Button } from "../../components/ui/Button";
import layout from "../../components/ui/Layout.module.css";
import { Modal } from "../../components/ui/Modal";
import styles from "./Activity.module.css";

type Props = {
  run?: number;
  filters?: ExportCommand["filters"];
  from?: string;
  through?: string;
  onClose: () => void;
};
const active = (status: ExportStatus) =>
  status.state === "pending" ||
  status.state === "capturing" ||
  status.artifacts.some(
    (artifact) =>
      artifact.state === "pending" || artifact.state === "generating",
  );

export function ExportActivityDialog({
  run,
  filters,
  from,
  through,
  onClose,
}: Props) {
  const [start, setStart] = useState(from ?? "");
  const [end, setEnd] = useState(through ?? "");
  const [current, setCurrent] = useState<ExportStatus>();
  const [versions, setVersions] = useState<ExportStatus[]>([]);
  const [nextVersion, setNextVersion] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [pollAttempt, setPollAttempt] = useState(0);
  const pending = useRef<AbortController | null>(null);
  const request = useRef<{ key: string; signature: string } | null>(null);
  const poll = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      pending.current?.abort();
      poll.current?.abort();
    },
    [],
  );

  const id = current?.id;
  const watching = current ? active(current) : false;
  useEffect(() => {
    if (!id || !watching || busy) return;
    const control = new AbortController();
    poll.current = control;
    let timer: ReturnType<typeof setTimeout>;
    let delay = 2500;
    const update = () => {
      if (control.signal.aborted) return;
      void api.activityExport(id, control.signal).then(
        (status) => {
          if (control.signal.aborted) return;
          setCurrent(status);
          setError("");
          delay = 2500;
          if (active(status)) timer = setTimeout(update, delay);
        },
        (failure: unknown) => {
          if (control.signal.aborted) return;
          setError(describe(failure));
          if (
            failure instanceof ApiError &&
            [401, 403, 404].includes(failure.status)
          ) {
            setCurrent(undefined);
            setVersions([]);
            return;
          }
          delay = Math.min(delay * 2, 30000);
          timer = setTimeout(update, delay);
        },
      );
    };
    timer = setTimeout(update, delay);
    return () => {
      clearTimeout(timer);
      control.abort();
    };
  }, [id, watching, busy, pollAttempt]);

  async function perform<T>(
    operation: (signal: AbortSignal) => Promise<T>,
    apply: (value: T) => void,
  ) {
    if (pending.current) return;
    poll.current?.abort();
    const control = new AbortController();
    pending.current = control;
    setBusy(true);
    setError("");
    try {
      const value = await operation(control.signal);
      if (!control.signal.aborted) apply(value);
    } catch (failure) {
      if (!control.signal.aborted) {
        setError(describe(failure));
        if (
          failure instanceof ApiError &&
          [401, 403, 404].includes(failure.status)
        ) {
          setCurrent(undefined);
          setVersions([]);
          setNextVersion(null);
        }
      }
    } finally {
      if (pending.current === control) pending.current = null;
      if (!control.signal.aborted) setBusy(false);
    }
  }

  function submit(refresh: boolean) {
    const body: ExportCommand = run
      ? { scope: { kind: "run", run_id: run }, refresh }
      : {
          scope: { kind: "date_range", first_date: start, last_date: end },
          filters,
          refresh,
        };
    const signature = JSON.stringify(body);
    if (request.current?.signature !== signature)
      request.current = { signature, key: crypto.randomUUID() };
    const key = request.current.key;
    void perform(
      (signal) => api.requestExport(body, key, signal),
      (status) => {
        request.current = null;
        poll.current?.abort();
        setCurrent(status);
        setVersions([]);
        setNextVersion(null);
        setPollAttempt((count) => count + 1);
      },
    );
  }

  function loadVersions(before?: string) {
    if (!current) return;
    void perform(
      (signal) => api.exportVersions(current.id, signal, before),
      (page) => {
        const others = page.items.filter((item) => item.id !== current.id);
        const selected = page.items.find((item) => item.id === current.id);
        if (selected) setCurrent(selected);
        setVersions((rows) =>
          before
            ? [
                ...new Map(
                  [...rows, ...others].map((item) => [item.id, item]),
                ).values(),
              ]
            : others,
        );
        setNextVersion(page.next_cursor);
      },
    );
  }

  function begin(event: FormEvent) {
    event.preventDefault();
    submit(false);
  }

  return (
    <Modal
      title={run ? `Search ${run} exports` : "Export activity log"}
      onClose={onClose}
    >
      <form className={layout.stack} onSubmit={begin}>
        {!run && (
          <div className={styles.filters}>
            <p>Word uses event dates in UTC. Both dates are included.</p>
            <label>
              First date
              <input
                type="date"
                required
                value={start}
                onChange={(event) => setStart(event.target.value)}
              />
            </label>
            <label>
              Last date
              <input
                type="date"
                required
                min={start || undefined}
                value={end}
                onChange={(event) => setEnd(event.target.value)}
              />
            </label>
          </div>
        )}
        <div className={layout.actions}>
          <Button type="submit" disabled={busy}>
            {current ? "Use latest export" : "Prepare export"}
          </Button>
          <Button
            disabled={busy || (!run && (!start || !end || end < start))}
            onClick={() => submit(true)}
          >
            New capture
          </Button>
        </div>
      </form>
      {error && <p role="alert">{error}</p>}
      {[...(current ? [current] : []), ...versions].map((item) => (
        <section key={item.id}>
          <h3>Export version {item.version}</h3>
          {item.id !== current?.id && (
            <p className="caption">Status at last load.</p>
          )}
          <p role="status">
            {item.state}
            {item.captured_at && ` · ${item.captured_at}`}
          </p>
          {item.failure_code && (
            <p role="alert">
              {item.failure_code === "snapshot_byte_limit" ||
              item.failure_code === "snapshot_row_limit"
                ? "The export exceeded its size limit. Narrow the scope."
                : item.failure_code === "capture_timeout"
                  ? "The capture timed out. Narrow the scope and try again."
                  : "The capture failed. You can request a new capture."}
            </p>
          )}
          {item.artifacts.map((artifact) => (
            <div
              key={`${artifact.format}:${artifact.version}`}
              className={styles.artifact}
            >
              <span>
                {artifact.format === "word" ? "Word" : "JSON"} v
                {artifact.version} · {artifact.state}
              </span>
              {artifact.state === "available" && (
                <Button
                  icon="download"
                  disabled={busy}
                  onClick={() =>
                    void perform(
                      (signal) =>
                        api.downloadActivity(
                          item.id,
                          artifact.format,
                          artifact.version,
                          signal,
                        ),
                      () => {},
                    )
                  }
                >
                  Download {artifact.format === "word" ? "Word" : "JSON"}
                </Button>
              )}
            </div>
          ))}
        </section>
      ))}
      <div className={layout.actions}>
        {current && (
          <Button
            disabled={busy}
            onClick={() => {
              void perform(
                (signal) => api.activityExport(current.id, signal),
                setCurrent,
              );
            }}
          >
            Refresh status
          </Button>
        )}
        {current && (
          <Button disabled={busy} onClick={() => loadVersions()}>
            Show versions
          </Button>
        )}
        {current && nextVersion && (
          <Button disabled={busy} onClick={() => loadVersions(nextVersion)}>
            Older versions
          </Button>
        )}
        <Button onClick={onClose}>Close</Button>
      </div>
    </Modal>
  );
}
