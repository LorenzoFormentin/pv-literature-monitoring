import type { ReactNode } from "react";
import styles from "./Banner.module.css";
import { Icon, type IconName } from "./Icon";

export type BannerTone = "info" | "warning" | "error";

const ICONS: Record<BannerTone, IconName> = {
  info: "info",
  warning: "alert",
  error: "alert",
};

/** A one-line message above the page. */
export function Banner({
  tone,
  children,
}: {
  tone: BannerTone;
  children: ReactNode;
}) {
  return (
    <p
      role={tone === "error" ? "alert" : "status"}
      className={`${styles.banner} ${styles[tone]}`}
    >
      <Icon name={ICONS[tone]} />
      <span>{children}</span>
    </p>
  );
}
