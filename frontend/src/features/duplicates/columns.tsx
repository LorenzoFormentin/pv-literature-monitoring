import { Link } from "react-router";
import type { DuplicateRow } from "../../api/client";
import { ButtonLink } from "../../components/ui/Button";
import { TwoLine } from "../../components/ui/Cells";
import type { Column } from "../../components/ui/DataTable";
import { Meter } from "../../components/ui/Meter";
import { dayOf } from "../../lib/dashboard";
import { orient, percent, recordName } from "../../lib/pairs";
import { ListPriority, ListSeriousness } from "../cases/badges";

const RANK: Record<string, number> = { high: 3, medium: 2, low: 1 };

const record = (row: DuplicateRow, id: number) =>
  row.level === "case" ? (
    <Link to={`/adverse-events/${id}`} className="nowrap">
      {recordName(row.level, id)}
    </Link>
  ) : (
    <span className="nowrap">{recordName(row.level, id)}</span>
  );

/** The columns of the design. An article pair has titles and no clinical values. */
export function pairColumns(pending: boolean): Column<DuplicateRow>[] {
  return [
    {
      header: "ID",
      sort: (row) => orient(row).main.id,
      cell: (row) => record(row, orient(row).main.id),
    },
    {
      header: "Substance and event",
      cell: (row) => {
        const { main } = orient(row);
        return row.level === "case" ? (
          <TwoLine
            main={main.substance ?? "Substance not stated"}
            sub={main.event ?? "Event not stated"}
          />
        ) : (
          <TwoLine main={main.title} sub="Publication" />
        );
      },
    },
    {
      header: "Possible match",
      cell: (row) => {
        const { match } = orient(row);
        return (
          <>
            {record(row, match.id)}
            <div className="caption">
              {row.level === "case" ? match.event : match.title}
            </div>
          </>
        );
      },
    },
    {
      header: "Similarity",
      sort: (row) => row.similarity ?? -1,
      cell: (row) => <Meter percent={percent(row.similarity)} />,
    },
    {
      header: "Priority",
      sort: (row) => RANK[row.priority ?? ""] ?? 0,
      cell: (row) =>
        row.priority ? (
          <ListPriority
            value={row.priority as Parameters<typeof ListPriority>[0]["value"]}
          />
        ) : (
          "—"
        ),
    },
    {
      header: "Seriousness",
      cell: (row) =>
        row.level === "case" ? (
          <ListSeriousness
            value={
              row.seriousness as Parameters<typeof ListSeriousness>[0]["value"]
            }
          />
        ) : (
          "—"
        ),
    },
    {
      header: "Day zero",
      sort: (row) => row.day_zero ?? "",
      cell: (row) => (
        <span className="nowrap">
          {row.day_zero ? dayOf(row.day_zero) : "—"}
        </span>
      ),
    },
    {
      header: "",
      cell: (row) => (
        <ButtonLink
          variant={pending ? "primary" : "secondary"}
          to={`/duplicates/${row.level}/${row.id}`}
        >
          Compare
        </ButtonLink>
      ),
    },
  ];
}
