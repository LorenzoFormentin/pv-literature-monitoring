import { Toolbar } from "../../components/ui/Toolbar";
import { actionLabel } from "../../lib/activity";
import styles from "./Activity.module.css";

const choices = {
  actor: ["agent", "system", "user"],
  role: ["user", "superadmin"],
  category: [
    "search",
    "source",
    "article",
    "screening",
    "extraction",
    "indexing",
    "duplicate",
    "clinical",
    "report",
    "notification",
    "configuration",
    "session",
  ],
  resource: ["case", "article", "run", "source"],
  result: [
    "running",
    "succeeded",
    "failed",
    "interrupted",
    "partial",
    "ok",
    "approved",
    "excluded_rejected",
    "excluded_duplicate",
    "confirmed",
    "dismissed",
    "relevant",
    "not_relevant",
    "excluded",
    "safety_information",
    "published",
    "attempt_failed",
    "response_prepared",
  ],
};

export function ActivityFilters({
  values,
  onChange,
  onReset,
  inRun,
}: {
  values: URLSearchParams;
  onChange: (key: string, value: string) => void;
  onReset: () => void;
  inRun: boolean;
}) {
  return (
    <Toolbar
      search={{
        value: values.get("q") ?? "",
        placeholder: "Search actions or references…",
        onChange: (value) => onChange("q", value.slice(0, 100)),
      }}
      filters={Object.entries(choices).map(([field, options]) => ({
        label: actionLabel(field),
        value: values.get(field) ?? "",
        options: options.map((value) => ({ value, label: actionLabel(value) })),
        onChange: (value) => onChange(field, value),
      }))}
      extra={
        <div className={styles.filters}>
          <label>
            From (UTC)
            <input
              type="date"
              value={values.get("from") ?? ""}
              onChange={(event) => onChange("from", event.target.value)}
            />
          </label>
          <label>
            Through (UTC)
            <input
              type="date"
              value={values.get("through") ?? ""}
              onChange={(event) => onChange("through", event.target.value)}
            />
          </label>
          {!inRun && (
            <label>
              Search ID
              <input
                inputMode="numeric"
                pattern="[0-9]*"
                value={values.get("run_id") ?? ""}
                onChange={(event) =>
                  onChange("run_id", event.target.value.replace(/\D/g, ""))
                }
              />
            </label>
          )}
          {values.get("resource") && (
            <label>
              Record ID
              <input
                inputMode="numeric"
                pattern="[0-9]*"
                value={values.get("resource_id") ?? ""}
                onChange={(event) =>
                  onChange("resource_id", event.target.value.replace(/\D/g, ""))
                }
              />
            </label>
          )}
        </div>
      }
      onReset={onReset}
    />
  );
}
