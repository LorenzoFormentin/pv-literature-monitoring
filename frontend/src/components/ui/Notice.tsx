import type { ReactNode } from "react";
import { Icon } from "./Icon";
import styles from "./Notice.module.css";

export function Notice({
  title,
  tone = "success",
  children,
}: {
  title: string;
  tone?: "success" | "warning" | "info";
  children: ReactNode;
}) {
  const icons = {
    success: "check-circle",
    warning: "git-compare",
    info: "info",
  } as const;
  return (
    <div className={`${styles.notice} ${styles[tone]}`} role="status">
      <Icon name={icons[tone]} />
      <div>
        <p className={styles.title}>{title}</p>
        <div>{children}</div>
      </div>
    </div>
  );
}
