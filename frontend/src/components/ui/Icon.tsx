import styles from "./Icon.module.css";

const files = import.meta.glob<string>("../../assets/icons/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
});

export type IconName =
  | "activity"
  | "arrow-left"
  | "arrow-up-down"
  | "bell"
  | "bot"
  | "calendar"
  | "check"
  | "chevron-down"
  | "chevron-right"
  | "dashboard"
  | "download"
  | "external-link"
  | "file-text"
  | "git-compare"
  | "globe"
  | "help"
  | "history"
  | "link"
  | "list-filter"
  | "pen-line"
  | "plus"
  | "search"
  | "settings"
  | "x";

/** A Figma icon, painted with the current text color. */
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
