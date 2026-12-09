import { Link } from "react-router";
import type { ActivityRow } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { DataTable, type Column } from "../../components/ui/DataTable";
import layout from "../../components/ui/Layout.module.css";

export function actionLabel(value: string) {
  return value
    .replace(/[._]/g, " ")
    .replace(/^./, (letter) => letter.toUpperCase());
}

function actor(row: ActivityRow) {
  if (row.actor_type === "agent") return "Agent";
  if (row.actor_type === "system") return "System";
  return row.actor_role === "superadmin"
    ? "Operator · Super admin"
    : "Operator · User";
}

export function ActivityRows({
  rows,
  next,
  previous,
  onExport,
}: {
  rows: ActivityRow[];
  next?: () => void;
  previous?: () => void;
  onExport?: (run: number) => void;
}) {
  const columns: Column<ActivityRow>[] = [
    {
      header: "Time",
      cell: (row) => (
        <time dateTime={row.occurred_at}>
          {row.occurred_at.replace("T", " ").slice(0, 16)} UTC
        </time>
      ),
    },
    { header: "User", cell: actor },
    {
      header: "Action",
      cell: (row) =>
        row.kind === "run" && row.run_id ? (
          <Link to={`/activity-log/runs/${row.run_id}`}>
            Search {row.run_id}
          </Link>
        ) : (
          <>
            {actionLabel(row.action)}
            {row.motivation_recorded && (
              <div className="caption">Motivation recorded</div>
            )}
            {row.relations?.map((relation) => (
              <div
                className="caption"
                key={`${relation.kind}:${relation.run_id}:${relation.evidence}`}
              >
                {actionLabel(relation.kind)}{" "}
                {relation.run_id && (
                  <Link to={`/activity-log/runs/${relation.run_id}`}>
                    Search {relation.run_id}
                  </Link>
                )}
              </div>
            ))}
          </>
        ),
    },
    {
      header: "Record",
      cell: (row) => {
        if (row.pending_pair_id && row.pair_level) {
          return (
            <Link to={`/duplicates/${row.pair_level}/${row.pending_pair_id}`}>
              Review duplicate
            </Link>
          );
        }
        if (row.case_id) {
          return (
            <Link
              to={`/adverse-events/${row.case_id}${row.current_report_state ? "/approved" : ""}`}
            >
              Case {row.case_id}
            </Link>
          );
        }
        if (row.article_id) return `Article ${row.article_id}`;
        if (row.source_id) return `Source ${row.source_id}`;
        return "—";
      },
    },
    {
      header: "Result",
      cell: (row) => (
        <>
          {row.result ? (
            <Badge tone={row.result === "failed" ? "danger" : "neutral"}>
              {actionLabel(row.result)}
            </Badge>
          ) : (
            "—"
          )}
          {row.current_report_state && (
            <div className="caption">
              Clinical report: {row.current_report_state}
            </div>
          )}
        </>
      ),
    },
    {
      header: "Run report",
      cell: (row) =>
        row.kind === "run" &&
        row.run_id &&
        row.result !== "running" && (
          <Button
            icon="download"
            onClick={() => onExport?.(Number(row.run_id))}
          >
            Word / JSON
          </Button>
        ),
    },
  ];
  return (
    <>
      <DataTable
        columns={columns}
        rows={rows}
        rowKey={(row) => row.reference}
        empty="No authorized activity matches the filters."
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
