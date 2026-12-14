import type { ComponentProps, ReactNode } from "react";
import { Link } from "react-router";
import styles from "./Button.module.css";
import { Icon, type IconName } from "./Icon";

type Look = {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "dangerSolid";
  icon?: IconName;
};

function content(icon: IconName | undefined, children: ReactNode) {
  return (
    <>
      {icon && <Icon name={icon} />}
      {children}
    </>
  );
}

const look = (variant: string) => `${styles.button} ${styles[variant]}`;

export function Button({
  variant = "secondary",
  icon,
  children,
  ...props
}: Look & ComponentProps<"button">) {
  return (
    <button type="button" {...props} className={look(variant)}>
      {content(icon, children)}
    </button>
  );
}

export function ButtonLink({
  variant = "secondary",
  icon,
  children,
  ...props
}: Look & ComponentProps<typeof Link>) {
  return (
    <Link {...props} className={look(variant)}>
      {content(icon, children)}
    </Link>
  );
}

/** An action that arrives with a later ticket: visible as in the design, but inactive. */
export function PendingButton(props: Look & { children: ReactNode }) {
  return <Button {...props} disabled title="Available in a later release" />;
}
