import { useCallback } from "react";
import { useSearchParams } from "react-router";
import { api } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { DataTable } from "../../components/ui/DataTable";
import { ErrorText } from "../../components/ui/ErrorText";
import { PageHeader } from "../../components/ui/PageHeader";
import { Tabs } from "../../components/ui/Tabs";
import { useResource } from "../../components/useResource";
import { pairColumns } from "./columns";

const TABS = {
  pending: ["To review", "All possible duplicates have a decision."],
  confirmed: ["Confirmed", "No pair has been confirmed as a duplicate."],
  dismissed: ["Not duplicates", "No pair has been marked as not a duplicate."],
} as const;
type State = keyof typeof TABS;

export function DuplicatesPage() {
  const [params, setParams] = useSearchParams();
  const query = params.toString();
  const requested = params.get("state") as State;
  const state: State = requested in TABS ? requested : "pending";
  const counts = useResource(api.duplicateCounts).data;
  const change = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    next.set(key, value);
    if (key !== "page") next.delete("page");
    setParams(next, { replace: true });
  };

  return (
    <>
      <PageHeader
        title="Duplicates"
        description="Pairs the agent thinks may describe the same case. You decide."
      />
      <Tabs
        value={state}
        onChange={(value) => change("state", value)}
        options={(Object.keys(TABS) as State[]).map((value) => ({
          value,
          label: counts
            ? `${TABS[value][0]} (${counts[value]})`
            : TABS[value][0],
        }))}
      />
      <Pairs
        key={query}
        query={query}
        state={state}
        onPage={(page) => change("page", String(page))}
      />
    </>
  );
}

function Pairs({
  query,
  state,
  onPage,
}: {
  query: string;
  state: State;
  onPage: (page: number) => void;
}) {
  const load = useCallback(() => api.duplicates(query), [query]);
  const { data, error, reload } = useResource(load);
  return (
    <>
      <ErrorText>{error}</ErrorText>
      {error && <Button onClick={() => void reload()}>Retry</Button>}
      {!data && !error && <p role="status">Loading pairs…</p>}
      {data && (
        <DataTable
          columns={pairColumns(state === "pending")}
          rows={data.items}
          rowKey={(row) => `${row.level}:${row.id}`}
          summary={`Showing ${data.items.length} of ${data.total} pairs`}
          empty={TABS[state][1]}
          server={{
            sort: "",
            direction: "asc",
            onSort: () => undefined,
            page: data.page,
            pages: Math.ceil(data.total / data.page_size),
            onPage,
          }}
        />
      )}
    </>
  );
}
