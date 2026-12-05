import { useState } from "react";
import { api, type SourceInfo, type SourceInput } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import layout from "../../components/ui/Layout.module.css";
import { Modal } from "../../components/ui/Modal";
import { useSubmit } from "../../components/useSubmit";
import { SourceFields } from "./SourceFields";

type Props = {
  source: SourceInfo | null;
  onSaved: () => void;
  onClose: () => void;
};

function initial(source: SourceInfo | null): SourceInput {
  return {
    name: source?.name ?? "",
    url: source?.url ?? "",
    source_type: (source?.source_type ??
      "journal") as SourceInput["source_type"],
    access_type: (source?.access_type ??
      "open_access") as SourceInput["access_type"],
    adapter: source?.adapter ?? "",
    active: source?.active ?? false,
  };
}

export function SourceDialog({ source, onSaved, onClose }: Props) {
  const [values, setValues] = useState(() => initial(source));
  const { error, busy, run } = useSubmit();
  const save = async () => {
    const body = {
      ...values,
      url: values.url || null,
      adapter: values.adapter || null,
    };
    await api.saveSource(body, source?.id);
    onSaved();
  };
  return (
    <Modal title={source ? "Edit source" : "Add source"} onClose={onClose}>
      <form className={layout.stack} onSubmit={(e) => run(save, e)}>
        <SourceFields
          values={values}
          onChange={(change) => setValues({ ...values, ...change })}
        />
        <ErrorText>{error}</ErrorText>
        <div className={layout.actions}>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={busy}>
            Save
          </Button>
        </div>
      </form>
    </Modal>
  );
}
