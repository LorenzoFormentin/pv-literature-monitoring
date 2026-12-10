import type { ReactNode } from "react";
import styles from "./Badge.module.css";
import { Icon, type IconName } from "./Icon";

export type Tone =
  | "neutral"
  | "info"
  | "warning"
  | "serious"
  | "danger"
  | "success"
  | "accent"
  | "priority";

/** A pill. The text always says the meaning: color and icon only repeat it. */
export function Badge({
  tone = "neutral",
  icon,
  iconClassName,
  children,
}: {
  tone?: Tone;
  icon?: IconName;
  iconClassName?: string;
  children: ReactNode;
}) {
  return (
    <span className={`${styles.badge} ${styles[tone]}`}>
      {icon && (
        <span className={`${styles.icon} ${iconClassName ?? ""}`}>
          <Icon name={icon} />
        </span>
      )}
      {children}
    </span>
  );
}
