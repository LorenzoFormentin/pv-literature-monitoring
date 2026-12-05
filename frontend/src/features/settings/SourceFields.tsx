import { api, type SourceInput } from "../../api/client";
import { ErrorText } from "../../components/ui/ErrorText";
import { SelectField, TextField } from "../../components/ui/Field";
import { useResource } from "../../components/useResource";
import { ACCESS_TYPE_LABELS, SOURCE_TYPE_LABELS } from "../../lib/settings";
import styles from "./settings.module.css";

type Props = {
  values: SourceInput;
  onChange: (change: Partial<SourceInput>) => void;
};

const options = (entries: [string, string][]) =>
  entries.map(([value, label]) => (
    <option key={value} value={value}>
      {label}
    </option>
  ));

export function SourceFields({ values, onChange }: Props) {
  const { data, error } = useResource(api.adapters);
  // The saved adapter stays selectable even if the scraper does not answer.
  const adapters = [...new Set([...(data ?? []), values.adapter ?? ""])];
  return (
    <>
      <TextField
        label="Name"
        required
        value={values.name}
        onChange={(e) => onChange({ name: e.target.value })}
      />
      <TextField
        label="Access link"
        type="url"
        value={values.url ?? ""}
        onChange={(e) => onChange({ url: e.target.value })}
      />
      <SelectField
        label="Type"
        value={values.source_type}
        onChange={(e) =>
          onChange({
            source_type: e.target.value as SourceInput["source_type"],
          })
        }
      >
        {options(Object.entries(SOURCE_TYPE_LABELS))}
      </SelectField>
      <SelectField
        label="Access"
        value={values.access_type}
        onChange={(e) =>
          onChange({
            access_type: e.target.value as SourceInput["access_type"],
          })
        }
      >
        {options(Object.entries(ACCESS_TYPE_LABELS))}
      </SelectField>
      <SelectField
        label="Adapter"
        value={values.adapter ?? ""}
        onChange={(e) => onChange({ adapter: e.target.value })}
      >
        <option value="">None</option>
        {options(adapters.filter(Boolean).map((name) => [name, name]))}
      </SelectField>
      <ErrorText>{error}</ErrorText>
      <label className={styles.check}>
        <input
          type="checkbox"
          checked={values.active}
          onChange={(e) => onChange({ active: e.target.checked })}
        />
        Active
      </label>
      <p className="caption">
        Only an open access source with an access link and an adapter can be
        active. Check the terms of use of the site before activating it.
      </p>
    </>
  );
}
