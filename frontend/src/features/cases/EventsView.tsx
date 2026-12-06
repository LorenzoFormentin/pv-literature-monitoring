import { api } from "../../api/client";
import { DataTable } from "../../components/ui/DataTable";
import { EVENT_COLUMNS } from "./eventColumns";
import { ListStatus } from "./ListStatus";
import { ListToolbar } from "./ListToolbar";
import { Scope } from "./Scope";
import { useCaseList } from "./useCaseList";

export function EventsView() {
  const { params, data, error, server, reload } = useCaseList(
    "event",
    api.caseEvents,
  );
  const first = data?.items[0];
  return (
    <>
      <Scope
        params={params}
        view="event"
        journal={first?.journal_name}
        article={first?.article_title}
      />
      <ListToolbar placeholder="Search by ID, substance, event or title…" />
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
          summary={`Showing ${data.items.length} of ${data.total} events`}
          empty="No events match."
          server={server}
        />
      )}
    </>
  );
}
