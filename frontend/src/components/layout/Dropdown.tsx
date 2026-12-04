import { useEffect, useRef, type ReactNode } from "react";
import styles from "./Dropdown.module.css";

/** A panel under a button; closes on Escape or a click outside. */
export function Dropdown({
  label,
  trigger,
  children,
}: {
  label: string;
  trigger: ReactNode;
  children: ReactNode;
}) {
  const details = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (event: Event) => {
      const outside = !details.current?.contains(event.target as Node);
      const escape = event instanceof KeyboardEvent && event.key === "Escape";
      if (escape || (event.type === "pointerdown" && outside))
        details.current?.removeAttribute("open");
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, []);
  return (
    <details ref={details} className={styles.dropdown}>
      <summary aria-label={label}>{trigger}</summary>
      <div className={styles.panel}>{children}</div>
    </details>
  );
}
