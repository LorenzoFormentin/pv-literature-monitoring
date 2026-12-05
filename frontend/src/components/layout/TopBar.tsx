import { Link, useLocation } from "react-router";
import { pageName, showsSampleData } from "../../lib/breadcrumbs";
import { Badge } from "../ui/Badge";
import { Icon } from "../ui/Icon";
import { Notifications } from "./Notifications";
import styles from "./TopBar.module.css";
import { UserMenu } from "./UserMenu";

export function TopBar() {
  const { pathname } = useLocation();
  return (
    <header className={styles.bar}>
      <nav className={styles.crumbs} aria-label="Breadcrumb">
        <Link to="/" className="muted">
          Home
        </Link>
        <Icon name="chevron-right" />
        <span aria-current="page">{pageName(pathname)}</span>
      </nav>
      <div className={styles.actions}>
        {/* Remove when every page reads from the API. */}
        {showsSampleData(pathname) && <Badge tone="warning">Sample data</Badge>}
        {/* Keys close the panels when the page changes. */}
        <Notifications key={`n${pathname}`} />
        <UserMenu key={`u${pathname}`} />
      </div>
    </header>
  );
}
