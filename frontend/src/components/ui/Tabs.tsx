import { NavLink } from "react-router";
import styles from "./Tabs.module.css";

type Option = { value: string; label: string };

/** Tabs that filter the page. */
export function Tabs({
  options,
  value,
  onChange,
}: {
  options: Option[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className={styles.tabs}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          className={styles.tab}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

/** Tabs that are pages of their own. */
export function NavTabs({
  options,
}: {
  options: { path: string; label: string }[];
}) {
  return (
    <nav className={styles.tabs}>
      {options.map((option) => (
        <NavLink key={option.path} to={option.path} className={styles.tab}>
          {option.label}
        </NavLink>
      ))}
    </nav>
  );
}

/** A row of pill switches. */
export function Segmented({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: Option[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className={styles.segmented} role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          className={styles.segment}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
