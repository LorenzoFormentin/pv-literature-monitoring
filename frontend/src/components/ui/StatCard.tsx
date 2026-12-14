import { Link } from "react-router";
import { Icon, type IconName } from "./Icon";
import styles from "./StatCard.module.css";

export type Stat = {
  label: string;
  value: string;
  helper?: string;
  icon?: IconName;
  /** The list the number counts, if there is one. */
  to?: string;
  accent?: boolean;
};

function Content({ stat }: { stat: Stat }) {
  return (
    <>
      <span className={styles.label}>
        {stat.icon && <Icon name={stat.icon} />}
        {stat.label}
      </span>
      <span className={styles.value}>{stat.value}</span>
      {stat.helper && <span className="caption">{stat.helper}</span>}
    </>
  );
}

export function StatGrid({ stats }: { stats: Stat[] }) {
  return (
    <ul className={styles.grid}>
      {stats.map((stat) => {
        const className = `${styles.item} ${stat.accent ? styles.accent : ""}`;
        return (
          <li key={stat.label}>
            {stat.to ? (
              <Link to={stat.to} className={className}>
                <Content stat={stat} />
              </Link>
            ) : (
              <div className={className}>
                <Content stat={stat} />
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
