import { Link } from "react-router";
import type { ActivityRow } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { Icon } from "../../components/ui/Icon";
import layout from "../../components/ui/Layout.module.css";
import {
  actionLabel,
  eventDetail,
  resultOf,
  runDetail,
  userName,
  type Counts,
} from "../../lib/activity";
import { retrievedLabel } from "../../lib/caseDetail";
import styles from "./Activity.module.css";
import { RecordLink } from "./RecordLink";
import { RunFiles } from "./RunFiles";

const RESULTS = {
  Success: ["success", "check-circle"],
  Partial: ["warning", "alert"],
  Failed: ["danger", "x-circle"],
  Running: ["info", "circle"],
} as const;

export function ActivityRows({
  rows,
  counts = {},
  next,
  previous,
}: {
  rows: ActivityRow[];
  counts?: Record<number, Counts>;
  next?: () => void;
  previous?: () => void;
}) {
  const ofRun = (row: ActivityRow) =>
    row.kind === "run" ? counts[row.run_id ?? 0] : undefined;
  const columns: Column<ActivityRow>[] = [
    {
      header: "Time",
      cell: (row) => (
        <time dateTime={row.occurred_at}>
          {retrievedLabel(row.occurred_at).split(" · ")[0]}
        </time>
      ),
    },
    {
      header: "User",
      cell: (row) => (
        <span className={styles.user}>
          <Icon name="user" /> {userName(row)}
        </span>
      ),
    },
    {
      header: "Action and detail",
      cell: (row) => (
        <>
          <strong>
            {row.kind === "run" ? "Search run" : actionLabel(row.action)}
          </strong>
          <div className="caption">
            {row.kind === "run"
              ? runDetail(ofRun(row), row.result === "running")
              : eventDetail(row)}
          </div>
          {row.kind === "run" && row.run_id && row.result !== "running" && (
            <RunFiles run={row.run_id} />
          )}
        </>
      ),
    },
    {
      header: "Record",
      cell: (row) =>
        row.kind === "run" ? (
          <Link to={`/activity-log/runs/${row.run_id}`}>
            Search {row.run_id}
          </Link>
        ) : (
          <RecordLink row={row} />
        ),
    },
    {
      header: "Result",
      cell: (row) => {
        const result = resultOf(row.result, ofRun(row));
        const [tone, icon] = RESULTS[result];
        return (
          <Badge tone={tone} icon={icon}>
            {result}
          </Badge>
        );
      },
    },
  ];
  return (
    <>
      <DataTable
        columns={columns}
        rows={rows}
        rowKey={(row) => row.reference}
        empty="No entries match."
      />
      {(previous || next) && (
        <nav aria-label="Activity pages" className={layout.actions}>
          <Button disabled={!previous} onClick={previous}>
            Previous
          </Button>
          <Button disabled={!next} onClick={next}>
            Next
          </Button>
        </nav>
      )}
    </>
  );
}
