import styles from "./Brand.module.css";

export function Logo() {
  return (
    <svg className={styles.logo} viewBox="0 0 32 32" aria-hidden="true">
      <rect className={styles.tile} width="32" height="32" rx="9" />
      <path className={styles.line} d="M9 8h9l5 5v11H9Z" />
      <path className={styles.line} d="M11.5 18h2.5l1.5-3 2.5 6 1.5-3h1.5" />
    </svg>
  );
}

export function Brand() {
  return (
    <div className={styles.brand}>
      <Logo />
      <p>Literature Monitoring</p>
    </div>
  );
}
