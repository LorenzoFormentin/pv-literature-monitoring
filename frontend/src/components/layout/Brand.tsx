import styles from "./Brand.module.css";

export function Logo() {
  return (
    <span className={styles.logo} aria-hidden="true">
      LM
    </span>
  );
}

export function Brand() {
  return (
    <div className={styles.brand}>
      <Logo />
      <div>
        <p className={styles.name}>Literature Monitoring</p>
        <p className="caption">Pharmacovigilance</p>
      </div>
    </div>
  );
}
