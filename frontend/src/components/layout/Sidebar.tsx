import { useEffect, useRef } from "react";
import { NavLink } from "react-router";
import { Icon, type IconName } from "../ui/Icon";
import { Brand } from "./Brand";
import styles from "./Sidebar.module.css";

type Section = { to: string; label: string; icon: IconName };

const SECTIONS: Section[] = [
  { to: "/", label: "Dashboard", icon: "dashboard" },
  { to: "/adverse-events", label: "Adverse events", icon: "alert" },
  { to: "/duplicates", label: "Duplicates", icon: "git-compare" },
  { to: "/activity-log", label: "Activity log", icon: "activity" },
];
const SUPPORT: Section[] = [
  { to: "/settings", label: "Settings", icon: "settings" },
  { to: "/help", label: "Help", icon: "help" },
];

export function Sidebar({
  open,
  onNavigate,
}: {
  open: boolean;
  onNavigate: () => void;
}) {
  const aside = useRef<HTMLElement>(null);
  useEffect(() => {
    if (open) aside.current?.querySelector("a")?.focus();
  }, [open]);
  const item = ({ to, label, icon }: Section) => (
    <NavLink
      key={to}
      to={to}
      end={to === "/"}
      className={styles.item}
      onClick={onNavigate}
    >
      <Icon name={icon} /> {label}
    </NavLink>
  );
  return (
    <aside
      ref={aside}
      id="sidebar"
      className={`${styles.sidebar} ${open ? styles.open : ""}`}
    >
      <Brand />
      <nav className={styles.nav} aria-label="Main">
        {SECTIONS.map(item)}
        <div className={styles.bottom}>{SUPPORT.map(item)}</div>
      </nav>
    </aside>
  );
}
