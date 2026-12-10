import { Icon, type IconName } from "./Icon";
import styles from "./StatCard.module.css";

export type Stat = {
  label: string;
  value: string;
  helper: string;
  icon?: IconName;
};

export function StatGrid({ stats }: { stats: Stat[] }) {
  return (
    <ul className={styles.grid}>
      {stats.map((stat) => (
        <li key={stat.label} className={styles.item}>
          <p className={styles.label}>
            {stat.icon && <Icon name={stat.icon} />}
            {stat.label}
          </p>
          <p className={styles.value}>{stat.value}</p>
          <p className="caption">{stat.helper}</p>
        </li>
      ))}
    </ul>
  );
}
