import { useState } from "react";
import { api } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import { TextField } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import { useSubmit } from "../../components/useSubmit";

export function FrequencyForm({ initial }: { initial: number }) {
  const [days, setDays] = useState(String(initial));
  const [saved, setSaved] = useState(false);
  const { error, busy, run } = useSubmit();
  const save = async () => {
    await api.saveSearchSettings({ search_frequency_days: Number(days) });
    setSaved(true);
  };
  return (
    <form className={layout.stack} onSubmit={(e) => run(save, e)}>
      <TextField
        label="Scheduled search: every N days"
        type="number"
        min={1}
        max={365}
        step={1}
        required
        value={days}
        onChange={(e) => {
          setDays(e.target.value);
          setSaved(false);
        }}
      />
      <p className="caption">
        The schedule is checked every hour. Searches started by hand do not
        reset the interval.
      </p>
      <ErrorText>{error}</ErrorText>
      <div className={layout.actions}>
        <span role="status" className="caption">
          {saved ? "Saved." : ""}
        </span>
        <Button type="submit" disabled={busy}>
          Save frequency
        </Button>
      </div>
    </form>
  );
}
