import { NavLink } from "react-router";
import { Icon, type IconName } from "../ui/Icon";
import { Brand } from "./Brand";
import styles from "./Sidebar.module.css";

const SECTIONS: { to: string; label: string; icon: IconName }[] = [
  { to: "/", label: "Dashboard", icon: "dashboard" },
  { to: "/adverse-events", label: "Adverse events", icon: "activity" },
  { to: "/duplicates", label: "Duplicates", icon: "git-compare" },
  { to: "/activity-log", label: "Activity log", icon: "history" },
  { to: "/settings", label: "Settings", icon: "settings" },
];

function Item({ to, label, icon }: (typeof SECTIONS)[number]) {
  return (
    <NavLink to={to} end={to === "/"} className={styles.item}>
      <Icon name={icon} /> {label}
    </NavLink>
  );
}

export function Sidebar() {
  return (
    <aside className={styles.sidebar}>
      <Brand />
      <nav className={styles.nav} aria-label="Main">
        <p className="caption">Workspace</p>
        {SECTIONS.map((section) => (
          <Item key={section.to} {...section} />
        ))}
        <div className={styles.bottom}>
          <Item to="/help" label="Help" icon="help" />
        </div>
      </nav>
    </aside>
  );
}
