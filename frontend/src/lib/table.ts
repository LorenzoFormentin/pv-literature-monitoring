export type SortValue = string | number;
export type Direction = "asc" | "desc";

export function sortRows<T>(
  rows: T[],
  value: (row: T) => SortValue,
  direction: Direction,
): T[] {
  const sign = direction === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const [x, y] = [value(a), value(b)];
    if (typeof x === "number" && typeof y === "number") return sign * (x - y);
    return sign * String(x).localeCompare(String(y), "en", { numeric: true });
  });
}

/** The values to offer: those in the rows plus the chosen one, so an active filter is never shown
 * as "All" when the rows no longer contain it. */
export function filterOptions(values: string[], chosen: string): string[] {
  return [...new Set([...values, chosen])].filter(Boolean).sort();
}

/** Keep the rows that contain the query and match every chosen filter ("" means all). */
export function filterRows<T>(
  rows: T[],
  query: string,
  text: (row: T) => string,
  chosen: { value: string; of: (row: T) => string }[] = [],
): T[] {
  const needle = query.trim().toLowerCase();
  return rows.filter(
    (row) =>
      text(row).toLowerCase().includes(needle) &&
      chosen.every(
        (filter) => filter.value === "" || filter.of(row) === filter.value,
      ),
  );
}
