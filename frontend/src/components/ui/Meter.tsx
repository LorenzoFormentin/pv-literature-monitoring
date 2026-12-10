import styles from "./Meter.module.css";

/** A percentage with a small bar. The number carries the meaning, the bar repeats it. */
export function Meter({ percent }: { percent: number | null }) {
  if (percent === null) return <span className="muted">Not computed</span>;
  return (
    <span className={styles.meter}>
      <span className={styles.track} aria-hidden="true">
        <span className={styles.fill} style={{ width: `${percent}%` }} />
      </span>
      {percent}%
    </span>
  );
}
