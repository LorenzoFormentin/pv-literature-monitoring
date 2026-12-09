import { useCallback, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { api, type ExportCommand } from "../../api/client";
import { useAuth } from "../../auth/context";
import { Button, ButtonLink } from "../../components/ui/Button";
import layout from "../../components/ui/Layout.module.css";
import { PageHeader } from "../../components/ui/PageHeader";
import { ActivityFilters } from "./ActivityFilters";
import { ActivityRows } from "./ActivityRows";
import { ActivityRunDetail } from "./ActivityRunDetail";
import { ExportActivityDialog } from "./ExportActivityDialog";
import { useActivity } from "./useActivity";

const queryKeys = [
  "q",
  "category",
  "action",
  "actor",
  "role",
  "resource",
  "resource_id",
  "run_id",
  "result",
];

function requestQuery(values: URLSearchParams) {
  const query = new URLSearchParams();
  for (const key of [...queryKeys, "cursor"]) {
    const value = values.get(key);
    if (value) query.set(key, value);
  }
  const start = values.get("from");
  if (start && /^\d{4}-\d{2}-\d{2}$/.test(start))
    query.set("start", `${start}T00:00:00Z`);
  const end = values.get("through");
  if (end && /^\d{4}-\d{2}-\d{2}$/.test(end)) {
    const next = new Date(`${end}T00:00:00Z`);
    if (Number.isFinite(next.valueOf())) {
      next.setUTCDate(next.getUTCDate() + 1);
      query.set("end", next.toISOString());
    }
  }
  return query.toString();
}

function exportFilters(values: URLSearchParams): ExportCommand["filters"] {
  const selected: Record<string, string | number> = {};
  for (const key of queryKeys) {
    const value = values.get(key);
    if (value) selected[key] = key.endsWith("_id") ? Number(value) : value;
  }
  return selected;
}

export function ActivityLogPage() {
  const { session } = useAuth();
  const { runId } = useParams();
  return (
    session && (
      <ActivityLog key={`${session.role}:${runId ?? "all"}`} runId={runId} />
    )
  );
}

function ActivityLog({ runId }: { runId?: string }) {
  const [values, setValues] = useSearchParams();
  const [history, setHistory] = useState<string[]>([]);
  const [open, setOpen] = useState<number | "interval">();
  const query = requestQuery(values);
  const load = useCallback(
    (signal: AbortSignal) => api.activity(query, signal, runId),
    [query, runId],
  );
  const resource = useActivity(query, load);

  function filter(key: string, value: string) {
    const updated = new URLSearchParams(values);
    if (value) updated.set(key, value);
    else updated.delete(key);
    if (key === "resource" && !value) updated.delete("resource_id");
    updated.delete("cursor");
    setHistory([]);
    setValues(updated, { replace: true });
  }

  function page(cursor: string) {
    const updated = new URLSearchParams(values);
    if (cursor) updated.set("cursor", cursor);
    else updated.delete("cursor");
    setValues(updated, { replace: true });
  }

  return (
    <div className={layout.stack}>
      <PageHeader
        title={runId ? `Search ${runId}` : "Activity log"}
        description="Recorded activity is displayed in UTC."
        actions={
          runId ? (
            <ButtonLink to="/activity-log">Activity log</ButtonLink>
          ) : (
            <Button icon="download" onClick={() => setOpen("interval")}>
              Export log
            </Button>
          )
        }
      />
      {runId && (
        <ActivityRunDetail
          runId={runId}
          onExport={() => setOpen(Number(runId))}
        />
      )}
      <ActivityFilters
        values={values}
        inRun={Boolean(runId)}
        onChange={filter}
        onReset={() => {
          setHistory([]);
          setValues({});
        }}
      />
      {resource.error ? (
        <p role="alert">
          {resource.error} <Button onClick={resource.retry}>Retry</Button>
        </p>
      ) : resource.data ? (
        <ActivityRows
          rows={resource.data.items}
          onExport={setOpen}
          previous={
            history.length
              ? () => {
                  page(history[history.length - 1]);
                  setHistory(history.slice(0, -1));
                }
              : undefined
          }
          next={
            resource.data.next_cursor
              ? () => {
                  setHistory([...history, values.get("cursor") ?? ""]);
                  page(resource.data?.next_cursor ?? "");
                }
              : undefined
          }
        />
      ) : (
        <p role="status">Loading activity…</p>
      )}
      {open !== undefined && (
        <ExportActivityDialog
          run={typeof open === "number" ? open : undefined}
          filters={exportFilters(values)}
          from={values.get("from") ?? undefined}
          through={values.get("through") ?? undefined}
          onClose={() => setOpen(undefined)}
        />
      )}
    </div>
  );
}
