import styles from "./Loading.module.css";

/** Placeholder rows while the data is being read; the text is for screen readers. */
export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className={styles.box} role="status">
      <span className="sr-only">{label}</span>
      {[1, 2, 3, 4].map((row) => (
        <span key={row} className={styles.row} aria-hidden="true" />
      ))}
    </div>
  );
}
