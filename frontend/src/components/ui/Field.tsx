import type { ComponentProps, ReactNode } from "react";
import styles from "./Field.module.css";

function Labelled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className={styles.field}>
      <span className={styles.label}>{label}</span>
      {children}
    </label>
  );
}

export function TextField({
  label,
  ...props
}: { label: string } & ComponentProps<"input">) {
  return (
    <Labelled label={label}>
      <input {...props} className={styles.control} />
    </Labelled>
  );
}

export function TextArea({
  label,
  ...props
}: { label: string } & ComponentProps<"textarea">) {
  return (
    <Labelled label={label}>
      <textarea rows={4} {...props} className={styles.control} />
    </Labelled>
  );
}

export function SelectField({
  label,
  children,
  ...props
}: { label: string } & ComponentProps<"select">) {
  return (
    <Labelled label={label}>
      <select {...props} className={styles.control}>
        {children}
      </select>
    </Labelled>
  );
}
