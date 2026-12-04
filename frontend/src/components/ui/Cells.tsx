import { Link } from "react-router";
import styles from "./Cells.module.css";
import { Icon, type IconName } from "./Icon";

/** A cell with a main line and a muted second line. */
export function TwoLine({
  main,
  sub,
  to,
}: {
  main: string;
  sub: string;
  to?: string;
}) {
  return (
    <div className={styles.two}>
      {to ? (
        <Link to={to} className={styles.main}>
          {main}
        </Link>
      ) : (
        <span className={styles.main}>{main}</span>
      )}
      <span className="caption">{sub}</span>
    </div>
  );
}

export function RowLink({
  to,
  label,
  icon = "chevron-right",
}: {
  to: string;
  label: string;
  icon?: IconName;
}) {
  return (
    <Link to={to} className={styles.action} aria-label={label}>
      <Icon name={icon} />
    </Link>
  );
}

export function ExternalLink({
  href,
  children,
}: {
  href: string;
  children: string;
}) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className={styles.external}>
      {children} <Icon name="external-link" />
    </a>
  );
}
