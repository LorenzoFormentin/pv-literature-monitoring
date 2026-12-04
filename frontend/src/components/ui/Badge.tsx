import type { ReactNode } from "react";
import styles from "./Badge.module.css";

export type Tone =
  "neutral" | "info" | "warning" | "danger" | "success" | "accent";

export function Badge({
  tone = "neutral",
  dot = true,
  children,
}: {
  tone?: Tone;
  dot?: boolean;
  children: ReactNode;
}) {
  return (
    <span
      className={`${styles.badge} ${styles[tone]} ${dot ? styles.dot : ""}`}
    >
      {children}
    </span>
  );
}
