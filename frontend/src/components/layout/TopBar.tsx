import { Link, useLocation } from "react-router";
import { pageName, showsSampleData } from "../../lib/breadcrumbs";
import { Badge } from "../ui/Badge";
import { Icon } from "../ui/Icon";
import { Notifications } from "./Notifications";
import styles from "./TopBar.module.css";
import { UserMenu } from "./UserMenu";

export function TopBar({
  menuOpen,
  onMenu,
}: {
  menuOpen: boolean;
  onMenu: () => void;
}) {
  const { pathname } = useLocation();
  return (
    <header className={styles.bar}>
      <button
        type="button"
        id="menu-button"
        className={styles.menu}
        aria-label="Open menu"
        aria-expanded={menuOpen}
        aria-controls="sidebar"
        onClick={onMenu}
      >
        <Icon name="menu" />
      </button>
      <nav className={styles.crumbs} aria-label="Breadcrumb">
        <Link to="/" className="muted">
          Home
        </Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{pageName(pathname)}</span>
      </nav>
      <div className={styles.actions}>
        {/* Remove when every page reads from the API. */}
        {showsSampleData(pathname) && <Badge tone="warning">Sample data</Badge>}
        <Notifications />
        <UserMenu key={`u${pathname}`} />
      </div>
    </header>
  );
}
