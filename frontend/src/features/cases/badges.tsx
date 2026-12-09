import { Badge, type Tone } from "../../components/ui/Badge";
import { Icon } from "../../components/ui/Icon";
import {
  STATUS_LABELS,
  TYPE_LABELS,
  type CaseRecord,
  type CaseStatus,
  type CaseType,
} from "../../lib/cases";
import {
  PRIORITY_LABELS,
  SERIOUSNESS_LABELS,
  type EventRow,
} from "../../lib/caseList";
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

/** Priority and seriousness of a record from the API. The priority is empty once the case is closed. */
export function ListPriority({
  value,
  suffix = "",
}: {
  value: EventRow["priority"];
  suffix?: string;
}) {
  if (!value) return <span className="muted">—</span>; // closed cases have no priority
  return (
    <Badge tone={value === "high" ? "warning" : "neutral"}>
      {PRIORITY_LABELS[value] + suffix}
    </Badge>
  );
}

export function ListSeriousness({ value }: { value: EventRow["seriousness"] }) {
  if (!value) return <span className="muted">Not stated</span>;
  if (value === "not_serious")
    return <Badge dot={false}>{SERIOUSNESS_LABELS.not_serious}</Badge>;
  return (
    <Badge tone={value === "fatal_life_threatening" ? "danger" : "warning"}>
      {SERIOUSNESS_LABELS[value]}
    </Badge>
  );
}
