import { useState } from "react";
import { Outlet, useLocation } from "react-router";
import styles from "./AppLayout.module.css";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

export function AppLayout() {
  const { pathname } = useLocation();
  // Open only on the page where it was opened: any navigation closes the menu.
  const [openAt, setOpenAt] = useState<string>();
  const open = openAt === pathname;
  const close = () => setOpenAt(undefined);
  return (
    <div
      className={styles.shell}
      onKeyDown={(event) => {
        if (!open || event.key !== "Escape") return;
        close();
        document.getElementById("menu-button")?.focus();
      }}
    >
      <a href="#content" className="skip">
        Skip to content
      </a>
      <Sidebar open={open} onNavigate={close} />
      {open && (
        <button
          type="button"
          className={styles.scrim}
          aria-label="Close menu"
          onClick={close}
        />
      )}
      <div className={styles.main}>
        <TopBar menuOpen={open} onMenu={() => setOpenAt(pathname)} />
        <main id="content" tabIndex={-1} className={styles.content}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
