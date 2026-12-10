import { api } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import { Loading } from "../../components/ui/Loading";
import { PageHeader } from "../../components/ui/PageHeader";
import { StatGrid } from "../../components/ui/StatCard";
import { useResource } from "../../components/useResource";
import { dayOf, statusTiles } from "../../lib/dashboard";
import styles from "./dashboard.module.css";
import { DuplicatesSummary } from "./DuplicatesSummary";
import { LastSearch } from "./LastSearch";
import { NextCase } from "./NextCase";
import { Notices } from "./Notices";
import { WorkQueue } from "./WorkQueue";

export function DashboardPage() {
  const { data, error, reload } = useResource(api.dashboard);
  const waiting = data ? data.to_be_reviewed + data.in_progress : undefined;
  return (
    <>
      <PageHeader
        title="Dashboard"
        description={`${dayOf(new Date().toISOString())}${
          waiting === undefined
            ? ""
            : ` · ${waiting} ${waiting === 1 ? "case" : "cases"} waiting for a decision`
        }`}
        actions={<NextCase label="Review next case" />}
      />
      <ErrorText>{error}</ErrorText>
      {error && <Button onClick={() => void reload()}>Retry</Button>}
      {!data && !error && <Loading />}
      {data && (
        <>
          <Notices notices={data.notices} />
          <StatGrid stats={statusTiles(data)} />
          <div className={styles.grid}>
            <WorkQueue />
            <div className={styles.column}>
              <DuplicatesSummary data={data} />
              <LastSearch data={data} />
            </div>
          </div>
        </>
      )}
    </>
  );
}
