import type { ReactNode } from "react";
import styles from "./DefinitionList.module.css";

export function DefinitionList({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className={styles.list}>
      {items.map(([term, value]) => (
        <div key={term} className={styles.item}>
          <dt className="muted">{term}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
