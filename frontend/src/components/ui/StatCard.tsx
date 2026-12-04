import { Card } from "./Card";
import styles from "./StatCard.module.css";

export type Stat = { label: string; value: string; helper: string };

export function StatGrid({ stats }: { stats: Stat[] }) {
  return (
    <ul className={styles.grid}>
      {stats.map((stat) => (
        <li key={stat.label} className={styles.item}>
          <Card>
            <p className={styles.label}>{stat.label}</p>
            <p className={styles.value}>{stat.value}</p>
            <p className="caption">{stat.helper}</p>
          </Card>
        </li>
      ))}
    </ul>
  );
}
