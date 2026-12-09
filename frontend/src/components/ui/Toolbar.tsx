import type { ReactNode } from "react";
import { Button } from "./Button";
import { Icon } from "./Icon";
import styles from "./Toolbar.module.css";

export type FilterSpec = {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
};

type Props = {
  search: {
    value: string;
    placeholder: string;
    onChange: (value: string) => void;
  };
  filters?: FilterSpec[];
  fullWidthSearch?: boolean;
  /** More controls, after the filters (e.g. a date range). */
  extra?: ReactNode;
  onReset?: () => void;
};

export function Toolbar({
  search,
  filters = [],
  extra,
  onReset,
  fullWidthSearch,
}: Props) {
  return (
    <div className={styles.toolbar}>
      <label
        className={fullWidthSearch ? styles.fullWidthSearch : styles.search}
      >
        <Icon name="search" />
        <input
          type="search"
          aria-label={search.placeholder}
          placeholder={search.placeholder}
          value={search.value}
          onChange={(event) => search.onChange(event.target.value)}
        />
      </label>
      {filters.map((filter) => (
        <label key={filter.label} className={styles.filter}>
          <Icon name="plus" />
          <span>{filter.label}</span>
          <select
            value={filter.value}
            onChange={(event) => filter.onChange(event.target.value)}
          >
            <option value="">All</option>
            {filter.options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      ))}
      {extra}
      {onReset && (
        <span className={styles.reset}>
          <Button variant="ghost" onClick={onReset}>
            Reset
          </Button>
        </span>
      )}
    </div>
  );
}
