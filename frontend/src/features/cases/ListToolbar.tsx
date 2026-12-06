import { useEffect, useState } from "react";
import { Toolbar } from "../../components/ui/Toolbar";
import { useDebounced } from "../../components/useDebounced";
import { PRIORITY_LABELS, SERIOUSNESS_LABELS } from "../../lib/caseList";
import { STATUS_LABELS, TYPE_LABELS } from "../../lib/cases";
import styles from "./cases.module.css";
import { useListParams } from "./useListParams";

const OPEN_STATUSES = {
  to_be_reviewed: STATUS_LABELS.to_be_reviewed,
  in_progress: STATUS_LABELS.in_progress,
};

const options = (labels: Record<string, string>) =>
  Object.entries(labels).map(([value, label]) => ({ value, label }));

/** Search, filters and the day zero range of the three lists; each change goes to the address. */
/** `withStatus` adds the Status filter (the dashboard queue; the Adverse events page has tabs). */
export function ListToolbar({
  placeholder,
  withStatus = false,
}: {
  placeholder: string;
  withStatus?: boolean;
}) {
  const { params, change } = useListParams();
  const [text, setText] = useState(params.get("q") ?? "");
  const typed = useDebounced(text);
  const current = params.get("q") ?? "";
  useEffect(() => {
    if (typed.trim() !== current.trim()) change({ q: typed.trim() || null });
    // Only the settled text decides: the address is read, not watched.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed]);

  const filter = (
    key: string,
    label: string,
    list: Record<string, string>,
  ) => ({
    label,
    value: params.get(key) ?? "",
    options: options(list),
    onChange: (value: string) => change({ [key]: value || null }),
  });
  const day = (key: string, label: string) => (
    <label className={styles.day}>
      {label}
      <input
        type="date"
        value={params.get(key) ?? ""}
        max="9999-12-31"
        onChange={(event) => change({ [key]: event.target.value || null })}
      />
    </label>
  );
  return (
    <Toolbar
      search={{ value: text, placeholder, onChange: setText }}
      filters={[
        filter("type", "Type", TYPE_LABELS),
        ...(withStatus ? [filter("status", "Status", OPEN_STATUSES)] : []),
        filter("priority", "Priority", PRIORITY_LABELS),
        filter("seriousness", "Seriousness", SERIOUSNESS_LABELS),
      ]}
      extra={
        <>
          {day("day_zero_from", "Day zero from")}
          {day("day_zero_to", "to")}
        </>
      }
      onReset={() => {
        setText("");
        change({
          q: null,
          type: null,
          ...(withStatus ? { status: null } : {}),
          priority: null,
          seriousness: null,
          day_zero_from: null,
          day_zero_to: null,
        });
      }}
    />
  );
}
