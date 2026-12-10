import { Badge, type Tone } from "../../components/ui/Badge";
import type { IconName } from "../../components/ui/Icon";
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

const STATUS: Record<CaseStatus, [Tone, IconName]> = {
  to_be_reviewed: ["info", "circle"],
  in_progress: ["warning", "half"],
  approved: ["success", "check-circle"],
  excluded_rejected: ["neutral", "x-circle"],
  excluded_duplicate: ["neutral", "git-compare"],
};

export function StatusBadge({ status }: { status: CaseStatus }) {
  const [tone, icon] = STATUS[status];
  return (
    <Badge tone={tone} icon={icon}>
      {STATUS_LABELS[status]}
    </Badge>
  );
}

type Level = "high" | "medium" | "low";

/** Priority looks different from seriousness on purpose: signal bars on white. */
function Priority({ level, label }: { level: Level; label: string }) {
  const bars = { high: "bars-3", medium: "bars-2", low: "bars-1" } as const;
  return (
    <Badge tone="priority" icon={bars[level]} iconClassName={styles[level]}>
      {label}
    </Badge>
  );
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
    <Priority
      level={priority.toLowerCase() as Level}
      label={priority + suffix}
    />
  );
}

export function SeriousBadge({ serious }: { serious: boolean }) {
  return serious ? (
    <Badge tone="serious" icon="alert">
      Serious
    </Badge>
  ) : (
    <Badge tone="accent" icon="minus">
      Non-serious
    </Badge>
  );
}

export function TypeLabel({ type }: { type: CaseType }) {
  const duplicate = type === "possible_duplicate";
  return (
    <Badge
      tone={duplicate ? "warning" : "accent"}
      icon={duplicate ? "git-compare" : "pulse"}
    >
      {TYPE_LABELS[type]}
    </Badge>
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
  return <Priority level={value} label={PRIORITY_LABELS[value] + suffix} />;
}

export function ListSeriousness({ value }: { value: EventRow["seriousness"] }) {
  if (!value) return <span className="muted">Not stated</span>;
  const [tone, icon] = (
    {
      fatal_life_threatening: ["danger", "octagon"],
      other_serious: ["serious", "alert"],
      not_serious: ["accent", "minus"],
    } as const
  )[value];
  return (
    <Badge tone={tone} icon={icon}>
      {SERIOUSNESS_LABELS[value]}
    </Badge>
  );
}
