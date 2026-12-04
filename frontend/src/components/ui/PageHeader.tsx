import type { ReactNode } from "react";
import { Link } from "react-router";
import { Icon } from "./Icon";
import styles from "./PageHeader.module.css";

type Props = {
  title: string;
  description?: string;
  badges?: ReactNode;
  actions?: ReactNode;
  back?: { to: string; label: string };
};

export function PageHeader({
  title,
  description,
  badges,
  actions,
  back,
}: Props) {
  return (
    <div className={styles.wrapper}>
      {back && (
        <Link to={back.to} className={styles.back}>
          <Icon name="arrow-left" /> {back.label}
        </Link>
      )}
      <div className={styles.header}>
        <div className={styles.titles}>
          <h1>{title}</h1>
          {description && <p className="muted">{description}</p>}
          {badges && <div className={styles.row}>{badges}</div>}
        </div>
        {actions && <div className={styles.row}>{actions}</div>}
      </div>
    </div>
  );
}
