import type { ReactNode } from "react";
import { Icon } from "./Icon";
import styles from "./Notice.module.css";

export function Notice({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <div className={styles.notice} role="status">
      <Icon name="check" />
      <div>
        <p className={styles.title}>{title}</p>
        <p>{children}</p>
      </div>
    </div>
  );
}
