import { api } from "../../api/client";
import { DataTable } from "../../components/ui/DataTable";
import layout from "../../components/ui/Layout.module.css";
import { QUEUE_DEFAULTS } from "../../lib/dashboard";
import { EVENT_COLUMNS } from "../cases/eventColumns";
import { ListStatus } from "../cases/ListStatus";
import { ListToolbar } from "../cases/ListToolbar";
import { useCaseList } from "../cases/useCaseList";

/** The open cases, highest priority first: the event list of T17 with open statuses (ADR 0018). */
export function WorkQueue() {
  const { data, error, server, reload } = useCaseList(
    "event",
    api.caseEvents,
    QUEUE_DEFAULTS,
  );
  return (
    <section className={layout.stack}>
      <h2>Work queue</h2>
      <ListToolbar placeholder="Search the queue…" withStatus />
      <ListStatus
        loaded={Boolean(data)}
        error={error}
        onRetry={() => void reload()}
      />
      {data && (
        <DataTable
          columns={EVENT_COLUMNS}
          rows={data.items}
          rowKey={(r) => String(r.id)}
          summary={`Showing ${data.items.length} of ${data.total} open events`}
          empty="No open events."
          server={server}
        />
      )}
    </section>
  );
}
