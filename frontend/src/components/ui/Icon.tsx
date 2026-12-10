import styles from "./Icon.module.css";

const files = import.meta.glob<string>("../../assets/icons/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
});

export type IconName =
  | "activity"
  | "alert"
  | "arrow-left"
  | "arrow-up-down"
  | "bars-1"
  | "bars-2"
  | "bars-3"
  | "bell"
  | "bot"
  | "calendar"
  | "check"
  | "check-circle"
  | "chevron-down"
  | "chevron-right"
  | "circle"
  | "dashboard"
  | "download"
  | "external-link"
  | "file-text"
  | "git-compare"
  | "globe"
  | "half"
  | "help"
  | "history"
  | "info"
  | "link"
  | "list-filter"
  | "menu"
  | "minus"
  | "octagon"
  | "pen-line"
  | "plus"
  | "pill"
  | "pulse"
  | "user"
  | "search"
  | "settings"
  | "shield"
  | "x"
  | "x-circle";

/** A design icon, painted with the current text color. */
export function Icon({ name }: { name: IconName }) {
  const url = `url("${files[`../../assets/icons/${name}.svg`]}")`;
  return (
    <span
      className={styles.icon}
      style={{ maskImage: url }}
      aria-hidden="true"
    />
  );
}
