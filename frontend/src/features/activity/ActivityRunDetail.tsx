import { useCallback } from "react";
import { api } from "../../api/client";
import { Button } from "../../components/ui/Button";
import styles from "./Activity.module.css";
import { actionLabel } from "../../lib/activity";
import { useActivity } from "./useActivity";

export function ActivityRunDetail({
  runId,
  onExport,
}: {
  runId: string;
  onExport: () => void;
}) {
  const load = useCallback(
    (signal: AbortSignal) => api.activityRun(runId, signal),
    [runId],
  );
  const { data: run, error, retry } = useActivity(runId, load);
  if (error)
    return (
      <p role="alert">
        {error} <Button onClick={retry}>Retry search detail</Button>
      </p>
    );
  if (!run) return <p role="status">Loading search detail…</p>;
  return (
    <section className={styles.details}>
      <h2>Search summary</h2>
      <dl>
        <div>
          <dt>Started</dt>
          <dd>{run.started_at}</dd>
        </div>
        <div>
          <dt>Finished</dt>
          <dd>{run.finished_at ?? "Unrecorded"}</dd>
        </div>
        <div>
          <dt>Mode</dt>
          <dd>{actionLabel(run.trigger)}</dd>
        </div>
        <div>
          <dt>Recorded outcome</dt>
          <dd>{actionLabel(run.state)}</dd>
        </div>
        {run.requested_by && (
          <div>
            <dt>Role</dt>
            <dd>{actionLabel(run.requested_by)}</dd>
          </div>
        )}
        {run.closure_failure && (
          <div>
            <dt>Error category</dt>
            <dd>{actionLabel(run.closure_failure)}</dd>
          </div>
        )}
      </dl>
      {run.finished_at && (
        <div>
          <Button icon="download" onClick={onExport}>
            Word / JSON
          </Button>
        </div>
      )}
      <h3>Selected sources and consultations</h3>
      {run.sources_observed.length ? (
        <ul>
          {run.sources_observed.map((source) => (
            <li key={source.source_id}>
              Source {source.source_id} ·{" "}
              {source.state === "unrecorded"
                ? "No consultation recorded"
                : `${source.consultation_count} consultations · ${source.failed_consultations} failed · ${source.partial_consultations} partial`}
            </li>
          ))}
        </ul>
      ) : (
        <p>No source references recorded.</p>
      )}
      <h3>Counts at closure</h3>
      {run.counts_recorded ? (
        <dl>
          {Object.entries(run.closing_counts).map(([field, count]) => (
            <div key={field}>
              <dt>{actionLabel(field)}</dt>
              <dd>{count}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p>Closing counts were unrecorded.</p>
      )}
      <h3>Observed work</h3>
      {run.work_observed.length ? (
        <ul>
          {run.work_observed.map((work) => (
            <li key={work.family}>
              {actionLabel(work.family)} · {work.active} active · {work.ended}{" "}
              ended
            </li>
          ))}
        </ul>
      ) : (
        <p>No authorized work records observed.</p>
      )}
      <ul>
        {run.coverage_notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </section>
  );
}
