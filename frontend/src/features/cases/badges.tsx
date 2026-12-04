import { Badge, type Tone } from "../../components/ui/Badge";
import { Icon } from "../../components/ui/Icon";
import {
  STATUS_LABELS,
  TYPE_LABELS,
  type CaseRecord,
  type CaseStatus,
  type CaseType,
} from "../../lib/cases";
import styles from "./cases.module.css";

const STATUS_TONES: Record<CaseStatus, Tone> = {
  to_be_reviewed: "accent",
  in_progress: "info",
  approved: "success",
  excluded_rejected: "neutral",
  excluded_duplicate: "neutral",
};

export function StatusBadge({ status }: { status: CaseStatus }) {
  return <Badge tone={STATUS_TONES[status]}>{STATUS_LABELS[status]}</Badge>;
}

export function PriorityBadge({
  priority,
  suffix = "",
}: {
  priority: CaseRecord["priority"];
  suffix?: string;
}) {
  if (!priority) return <span className="muted">—</span>;
  return (
    <Badge tone={priority === "High" ? "warning" : "neutral"}>
      {priority + suffix}
    </Badge>
  );
}

export function SeriousBadge({ serious }: { serious: boolean }) {
  return serious ? (
    <Badge tone="danger">Serious</Badge>
  ) : (
    <Badge dot={false}>Non-serious</Badge>
  );
}

export function TypeLabel({ type }: { type: CaseType }) {
  return (
    <span className={styles.type}>
      <Icon
        name={type === "possible_duplicate" ? "git-compare" : "file-text"}
      />
      {TYPE_LABELS[type]}
    </span>
  );
}
