import styles from "./ErrorText.module.css";

export function ErrorText({ children }: { children: string }) {
  if (!children) return null;
  return (
    <p role="alert" className={styles.error}>
      {children}
    </p>
  );
}
