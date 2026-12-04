import { useState, type ReactNode } from "react";
import { sortRows, type Direction, type SortValue } from "../../lib/table";
import { Button } from "./Button";
import styles from "./DataTable.module.css";
import { Icon } from "./Icon";

export type Column<T> = {
  header: string;
  cell: (row: T) => ReactNode;
  sort?: (row: T) => SortValue;
};

type Props<T> = {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  /** Footer text, e.g. "Showing 5 of 5 sources". */
  summary?: string;
  empty?: string;
};

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  summary,
  empty = "Nothing to show.",
}: Props<T>) {
  const [order, setOrder] = useState<{
    column: number;
    direction: Direction;
  }>();
  const sort = order && columns[order.column].sort;
  const shown = sort ? sortRows(rows, sort, order.direction) : rows;
  const toggle = (column: number) =>
    setOrder({
      column,
      direction:
        order?.column === column && order.direction === "asc" ? "desc" : "asc",
    });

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
                  aria-sort={
                    order?.column === index
                      ? order.direction === "asc"
                        ? "ascending"
                        : "descending"
                      : undefined
                  }
                >
                  {column.sort ? (
                    <button
                      type="button"
                      className={styles.sort}
                      onClick={() => toggle(index)}
                    >
                      {column.header} <Icon name="arrow-up-down" />
                    </button>
                  ) : (
                    column.header
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr key={rowKey(row)}>
                {columns.map((column) => (
                  <td key={column.header}>{column.cell(row)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length === 0 && <p className={styles.empty}>{empty}</p>}
      {summary && (
        <footer className={styles.footer}>
          <span className="caption">{summary}</span>
          {/* Paging arrives with the API (T17). */}
          <span className={styles.pages}>
            <Button disabled>Previous</Button>
            <Button disabled>Next</Button>
          </span>
        </footer>
      )}
    </div>
  );
}
