import { useAuth } from "../../auth/context";
import { ROLE_LABELS } from "../../lib/access";
import { Button } from "../ui/Button";
import { Dropdown } from "./Dropdown";
import styles from "./UserMenu.module.css";

export function UserMenu() {
  const { session, signOut } = useAuth();
  if (!session) return null;
  const label = ROLE_LABELS[session.role];
  const initials = session.role === "superadmin" ? "SA" : "U";
  return (
    <Dropdown
      label="Account menu"
      trigger={<span className={styles.avatar}>{initials}</span>}
    >
      <p>Signed in as {label}</p>
      <Button onClick={() => void signOut()}>Sign out</Button>
    </Dropdown>
  );
}
