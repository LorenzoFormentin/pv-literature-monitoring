import { useState } from "react";
import { filterOptions, filterRows } from "../lib/table";

type Spec<T> = { label: string; of: (row: T) => string };

/** Search and drop-down filters over a list; the options are the values present in it. */
export function useFilters<T>(
  rows: T[],
  placeholder: string,
  text: (row: T) => string,
  specs: Spec<T>[] = [],
) {
  const [query, setQuery] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const chosen = specs.map((spec) => ({
    value: values[spec.label] ?? "",
    of: spec.of,
  }));
  return {
    rows: filterRows(rows, query, text, chosen),
    toolbar: {
      search: { value: query, placeholder, onChange: setQuery },
      filters: specs.map((spec) => ({
        label: spec.label,
        value: values[spec.label] ?? "",
        options: filterOptions(rows.map(spec.of), values[spec.label] ?? "").map(
          (value) => ({ value, label: value }),
        ),
        onChange: (value: string) =>
          setValues((current) => ({ ...current, [spec.label]: value })),
      })),
      onReset: () => {
        setQuery("");
        setValues({});
      },
    },
  };
}
