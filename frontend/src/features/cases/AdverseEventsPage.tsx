import { useCallback } from "react";
import { api } from "../../api/client";
import { useResource } from "../../components/useResource";
import { PendingButton } from "../../components/ui/Button";
import { PageHeader } from "../../components/ui/PageHeader";
import { Segmented, Tabs } from "../../components/ui/Tabs";
import { STATUS_LABELS, type CaseStatus } from "../../lib/cases";
import { filterQuery } from "../../lib/caseList";
import { ArticlesView } from "./ArticlesView";
import { EventsView } from "./EventsView";
import { JournalsView } from "./JournalsView";
import { useListParams } from "./useListParams";

const VIEWS = {
  journal: {
    label: "By journal",
    View: JournalsView,
    description:
      "Journals where the scraper found articles with possible adverse events. Open a journal to see its articles.",
  },
  article: {
    label: "By article",
    View: ArticlesView,
    description:
      "Articles with at least one extracted event. Open an article to see its events.",
  },
  event: {
    label: "By event",
    View: EventsView,
    description:
      "Every extracted event. One article can contain several events: open one to check it and approve or reject it.",
  },
};
const TABS: CaseStatus[] = ["to_be_reviewed", "in_progress", "approved"];

export function AdverseEventsPage() {
  const { params, change } = useListParams();
  const status = params.get("status") ?? "";
  const key = (params.get("view") ?? "journal") as keyof typeof VIEWS;
  const { View, description } = VIEWS[key] ?? VIEWS.journal;
  // The numbers on the tabs follow the search and the filters, not the status itself.
  const countFilters = filterQuery(params, false);
  countFilters.set("view", Object.hasOwn(VIEWS, key) ? key : "journal");
  const counted = countFilters.toString();
  const load = useCallback(() => api.caseStatusCounts(counted), [counted]);
  const counts = useResource(load).data?.counts;
  const total = Object.values(counts ?? {}).reduce((sum, n) => sum + n, 0);
  const tabs = [
    { value: "", label: counts ? `All · ${total}` : "All" },
    ...TABS.map((s) => ({
      value: s,
      label: counts
        ? `${STATUS_LABELS[s]} · ${counts[s] ?? 0}`
        : STATUS_LABELS[s],
    })),
  ];
  return (
    <>
      <PageHeader
        title="Adverse events"
        description={description}
        actions={
          <>
            <Segmented
              value={key}
              onChange={(view) =>
                change({
                  view,
                  journal_id: null,
                  article_id: null,
                  sort: null,
                  dir: null,
                  page: null,
                })
              }
              options={Object.entries(VIEWS).map(([value, v]) => ({
                value,
                label: v.label,
              }))}
            />
            <PendingButton icon="download">Export</PendingButton>
          </>
        }
      />
      <Tabs
        options={tabs}
        value={status}
        onChange={(value) => change({ status: value || null })}
      />
      <View key={key} />
    </>
  );
}
