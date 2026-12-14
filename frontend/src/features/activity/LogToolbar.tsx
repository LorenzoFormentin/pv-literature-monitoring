import { Toolbar } from "../../components/ui/Toolbar";
import { ACTION_LABELS } from "../../lib/activity";

// One entry per label: the legacy actions share the words of the current ones.
const ACTIONS = Object.entries(ACTION_LABELS).filter(
  ([key]) => !/^(case|article)\.(approved|rejected|duplicate_)/.test(key),
);

/** The filters of the design: search, actor, action, result. */
export function LogToolbar({
  values,
  onChange,
  onReset,
}: {
  values: URLSearchParams;
  onChange: (key: string, value: string) => void;
  onReset: () => void;
}) {
  const filter = (key: string, label: string, options: [string, string][]) => ({
    label,
    value: values.get(key) ?? "",
    options: options.map(([value, text]) => ({ value, label: text })),
    onChange: (value: string) => onChange(key, value),
  });
  return (
    <Toolbar
      search={{
        value: values.get("q") ?? "",
        placeholder: "Action or record number…",
        onChange: (value) => onChange("q", value.slice(0, 100)),
      }}
      filters={[
        filter("actor", "Actor", [
          ["user", "People"],
          ["agent", "Agent"],
        ]),
        filter("action", "Action", ACTIONS),
        filter("result", "Result", [
          ["succeeded", "Success"],
          ["failed", "Failed"],
        ]),
      ]}
      onReset={values.size > 0 ? onReset : undefined}
    />
  );
}
