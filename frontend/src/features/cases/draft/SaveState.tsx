import { Icon } from "../../../components/ui/Icon";
import { timeOf } from "../../../lib/dashboard";
import styles from "./draft.module.css";

export function SaveState({
  saving,
  dirty,
  savedAt,
}: {
  saving: boolean;
  dirty: boolean;
  savedAt: string | null;
}) {
  const [icon, text] = saving
    ? (["history", "Saving…"] as const)
    : dirty
      ? (["half", "Unsaved changes"] as const)
      : savedAt
        ? (["check-circle", `Saved ${timeOf(savedAt)} UTC`] as const)
        : (["circle", "Not saved yet"] as const);
  return (
    <span className={styles.saveState} role="status">
      <Icon name={icon} />
      {text}
    </span>
  );
}
