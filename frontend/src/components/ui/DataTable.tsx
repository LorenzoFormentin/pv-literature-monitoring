import { useState, type ReactNode } from "react";
import { sortRows, type Direction, type SortValue } from "../../lib/table";
import { Button } from "./Button";
import styles from "./DataTable.module.css";
import { Icon } from "./Icon";

export type Column<T> = {
  header: string;
  /** What the table head shows when it is more than the plain name. */
  head?: ReactNode;
  cell: (row: T) => ReactNode;
  sort?: (row: T) => SortValue;
  /** With a `server` order: the name the API sorts this column by. */
  sortKey?: string;
};

/** Order and page chosen on the server: the rows arrive already sorted and cut into pages. */
export type ServerOrder = {
  sort: string;
  direction: Direction;
  onSort: (sort: string, direction: Direction) => void;
  page: number;
  pages: number;
  onPage: (page: number) => void;
};

type Props<T> = {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  /** Footer text, e.g. "Showing 5 of 5 sources". */
  summary?: string;
  empty?: string;
  server?: ServerOrder;
};

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  summary,
  empty = "Nothing to show.",
  server,
}: Props<T>) {
  const [order, setOrder] = useState<{
    column: number;
    direction: Direction;
  }>();
  // shortcut: a column sorted here, with server pages, orders the shown page only; add a
  // server sort to the API when a list outgrows one page.
  const sort = order && columns[order.column].sort;
  const shown = sort ? sortRows(rows, sort, order.direction) : rows;
  const toggle = (column: number) => {
    const key = columns[column].sortKey;
    if (server && key)
      return server.onSort(
        key,
        server.sort === key && server.direction === "asc" ? "desc" : "asc",
      );
    setOrder({
      column,
      direction:
        order?.column === column && order.direction === "asc" ? "desc" : "asc",
    });
  };
  const ariaSort = (column: Column<T>, index: number) => {
    const direction =
      server && column.sortKey
        ? server.sort === column.sortKey && server.direction
        : order?.column === index && order.direction;
    return direction
      ? direction === "asc"
        ? "ascending"
        : "descending"
      : undefined;
  };

  return (
    <div className={styles.box}>
      <div className={styles.scroll}>
        <table className={styles.table}>
          <thead>
            <tr>
              {columns.map((column, index) => (
                <th
                  key={column.header}
                  scope="col"
                  aria-sort={ariaSort(column, index)}
                >
                  {(server && column.sortKey) || column.sort ? (
                    <button
                      type="button"
                      className={styles.sort}
                      onClick={() => toggle(index)}
                    >
                      {column.head ?? column.header}{" "}
                      <Icon name="arrow-up-down" />
                    </button>
                  ) : (
                    (column.head ?? column.header)
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr key={rowKey(row)}>
                {columns.map((column) => (
                  <td key={column.header} data-label={column.header}>
                    <div>{column.cell(row)}</div>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length === 0 && (
        <div className={styles.empty}>
          <span className={styles.emptyIcon} aria-hidden="true">
            <Icon name="search" />
          </span>
          <p>{empty}</p>
        </div>
      )}
      {summary && (
        <footer className={styles.footer}>
          <span className="caption">{summary}</span>
          <span className={styles.pages}>
            {server && (
              <span className="caption">
                Page {server.page} of {Math.max(server.pages, 1)}
              </span>
            )}
            <Button
              disabled={!server || server.page <= 1}
              onClick={() => server?.onPage(server.page - 1)}
            >
              Previous
            </Button>
            <Button
              disabled={!server || server.page >= server.pages}
              onClick={() => server?.onPage(server.page + 1)}
            >
              Next
            </Button>
          </span>
        </footer>
      )}
    </div>
  );
}
