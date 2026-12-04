import { useState } from "react";
import { useSearchParams } from "react-router";
import { ButtonLink, PendingButton } from "../../components/ui/Button";
import { PageHeader } from "../../components/ui/PageHeader";
import { Segmented, Tabs } from "../../components/ui/Tabs";
import { STATUS_LABELS, type CaseStatus } from "../../lib/cases";
import { CASES } from "../../mocks/cases";
import { ArticlesView } from "./ArticlesView";
import { EventsView } from "./EventsView";
import { JournalsView } from "./JournalsView";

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
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState("");
  const key = (params.get("view") ?? "journal") as keyof typeof VIEWS;
  const { View, description } = VIEWS[key] ?? VIEWS.journal;
  const journal = params.get("journal");
  const article = params.get("article");
  const scoped = CASES.filter(
    (r) =>
      (!journal || r.journal.name === journal) &&
      (!article || r.article.title === article),
  );
  const tabs = [
    { value: "", label: `All · ${scoped.length}` },
    ...TABS.map((s) => ({
      value: s,
      label: `${STATUS_LABELS[s]} · ${scoped.filter((r) => r.status === s).length}`,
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
              onChange={(view) => setParams({ view })}
              options={Object.entries(VIEWS).map(([value, v]) => ({
                value,
                label: v.label,
              }))}
            />
            <PendingButton icon="download">Export</PendingButton>
          </>
        }
      />
      <Tabs options={tabs} value={status} onChange={setStatus} />
      {(journal || article) && (
        <p>
          Showing only {journal ?? article}.{" "}
          <ButtonLink
            variant="ghost"
            icon="x"
            to={`/adverse-events?view=${key}`}
          >
            Show all
          </ButtonLink>
        </p>
      )}
      <View
        key={key}
        records={scoped.filter((r) => !status || r.status === status)}
      />
    </>
  );
}
