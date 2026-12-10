import { Loading } from "../../components/ui/Loading";
import { api } from "../../api/client";
import { Button, ButtonLink } from "../../components/ui/Button";
import type { IconName } from "../../components/ui/Icon";
import { ErrorText } from "../../components/ui/ErrorText";
import { PageHeader } from "../../components/ui/PageHeader";
import { StatGrid } from "../../components/ui/StatCard";
import { useResource } from "../../components/useResource";
import { statCards } from "../../lib/dashboard";
import { DuplicatesSummary } from "./DuplicatesSummary";
import { Notices } from "./Notices";
import { WorkQueue } from "./WorkQueue";

const STAT_ICONS: Record<string, IconName> = {
  "To be reviewed": "circle",
  "In progress": "half",
  "Approved this week": "check-circle",
  "Last crawler run": "history",
};

export function DashboardPage() {
  const { data, error, reload } = useResource(api.dashboard);
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="What needs your attention today"
        actions={
          <ButtonLink to="/activity-log" icon="history">
            Activity log
          </ButtonLink>
        }
      />
      <ErrorText>{error}</ErrorText>
      {error && <Button onClick={() => void reload()}>Retry</Button>}
      {!data && !error && <Loading />}
      {data && (
        <>
          <Notices notices={data.notices} />
          {/* More statistics will be added: new cards in lib/dashboard, new panels as sections below. */}
          <StatGrid
            stats={statCards(data).map((stat) => ({
              ...stat,
              icon: STAT_ICONS[stat.label],
            }))}
          />
          <DuplicatesSummary data={data} />
        </>
      )}
      <WorkQueue />
    </>
  );
}
