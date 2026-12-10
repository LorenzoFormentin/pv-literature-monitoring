import { Link } from "react-router";
import type { ActivityRow } from "../../api/client";
import { caseNumber } from "../../lib/caseList";

export function RecordLink({ row }: { row: ActivityRow }) {
  if (row.pending_pair_id && row.pair_level)
    return (
      <Link to={`/duplicates/${row.pair_level}/${row.pending_pair_id}`}>
        Review duplicate
      </Link>
    );
  if (row.case_id)
    return (
      <Link
        className="nowrap"
        to={`/adverse-events/${row.case_id}${row.current_report_state ? "/approved" : ""}`}
      >
        {caseNumber(row.case_id)}
      </Link>
    );
  if (row.article_id) return `Article ${row.article_id}`;
  if (row.source_id) return `Source ${row.source_id}`;
  return "—";
}
