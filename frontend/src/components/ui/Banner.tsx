import type { ReactNode } from "react";
import styles from "./Banner.module.css";

export type BannerTone = "info" | "warning" | "error";

/** A one-line message above the page. TODO(info-mancante): no banner in the Figma; plain structure. */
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
      {children}
    </p>
  );
}
