import { ButtonLink } from "../../components/ui/Button";
import { PageHeader } from "../../components/ui/PageHeader";
import { StatGrid } from "../../components/ui/StatCard";
import { DASHBOARD_STATS } from "../../mocks/dashboard";
import { WorkQueue } from "./WorkQueue";

export function DashboardPage() {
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
      {/* More statistics will be added: new cards in the mocks, new panels as sections below. */}
      <StatGrid stats={DASHBOARD_STATS} />
      <WorkQueue />
    </>
  );
}
