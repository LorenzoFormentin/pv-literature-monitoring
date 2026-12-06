import { api } from "../../api/client";
import { Button, ButtonLink } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import { PageHeader } from "../../components/ui/PageHeader";
import { StatGrid } from "../../components/ui/StatCard";
import { useResource } from "../../components/useResource";
import { statCards } from "../../lib/dashboard";
import { Notices } from "./Notices";
import { WorkQueue } from "./WorkQueue";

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
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          <Notices notices={data.notices} />
          {/* More statistics will be added: new cards in lib/dashboard, new panels as sections below. */}
          <StatGrid stats={statCards(data)} />
        </>
      )}
      <WorkQueue />
    </>
  );
}
