import { Link } from "react-router";
import { Card } from "../../components/ui/Card";
import { lastSearchStat, type DashboardInfo } from "../../lib/dashboard";
import styles from "./dashboard.module.css";

export function LastSearch({ data }: { data: DashboardInfo }) {
  const stat = lastSearchStat(data.last_search);
  return (
    <Card title="Latest search run" aside={<Link to="/activity-log">Log</Link>}>
      <p>
        <span className={styles.title}>{stat.value}</span>
        <span className="muted">{stat.helper}</span>
      </p>
    </Card>
  );
}
