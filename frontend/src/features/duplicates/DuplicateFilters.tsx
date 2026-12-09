import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";

type Props = {
  params: URLSearchParams;
  setFilter: (key: string, value: string) => void;
  reset: () => void;
};

export function DuplicateFilters({ params, setFilter, reset }: Props) {
  return (
    <div className={layout.actions}>
      <TextField
        label="Search"
        type="search"
        maxLength={100}
        value={params.get("q") ?? ""}
        onChange={(event) => setFilter("q", event.target.value)}
      />
      <SelectField
        label="Level"
        value={params.get("level") ?? ""}
        onChange={(event) => setFilter("level", event.target.value)}
      >
        <option value="">All levels</option>
        <option value="article">Article</option>
        <option value="case">Case</option>
      </SelectField>
      <SelectField
        label="Evidence method"
        value={params.get("method") ?? ""}
        onChange={(event) => setFilter("method", event.target.value)}
      >
        <option value="">All methods</option>
        <option value="article_exact">Article exact</option>
        <option value="article_semantic">Article semantic</option>
        <option value="case_weighted">Case weighted</option>
      </SelectField>
      <TextField
        label="Source name"
        maxLength={100}
        value={params.get("source") ?? ""}
        onChange={(event) => setFilter("source", event.target.value)}
      />
      <SelectField
        label="Timing"
        value={params.get("late") ?? ""}
        onChange={(event) => setFilter("late", event.target.value)}
      >
        <option value="">Any time</option>
        <option value="true">Late candidates</option>
      </SelectField>
      <SelectField
        label="Case priority"
        value={params.get("priority") ?? ""}
        onChange={(event) => setFilter("priority", event.target.value)}
      >
        <option value="">Any priority</option>
        <option value="high">High</option>
        <option value="medium">Medium</option>
        <option value="low">Low</option>
      </SelectField>
      <SelectField
        label="Case seriousness"
        value={params.get("seriousness") ?? ""}
        onChange={(event) => setFilter("seriousness", event.target.value)}
      >
        <option value="">Any seriousness</option>
        <option value="fatal_life_threatening">Fatal/Life Threatening</option>
        <option value="other_serious">Other Seriousness</option>
        <option value="not_serious">Not Serious</option>
      </SelectField>
      <TextField
        label="Case day zero from"
        type="date"
        value={params.get("day_zero_from") ?? ""}
        onChange={(event) => setFilter("day_zero_from", event.target.value)}
      />
      <TextField
        label="Case day zero to"
        type="date"
        value={params.get("day_zero_to") ?? ""}
        onChange={(event) => setFilter("day_zero_to", event.target.value)}
      />
      <Button onClick={reset}>Reset</Button>
    </div>
  );
}
