import { useState } from "react";
import { api } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import layout from "../../components/ui/Layout.module.css";
import { useSubmit } from "../../components/useSubmit";

export function StartSearch() {
  const [message, setMessage] = useState("");
  const { error, busy, run } = useSubmit();
  const start = async () => {
    setMessage("");
    const search = await api.startSearch();
    setMessage(`Search #${search.id} queued.`);
  };
  return (
    <>
      <p className="caption">
        The search job is still a placeholder: it does not consult any source
        yet.
      </p>
      <ErrorText>{error}</ErrorText>
      <div className={layout.actions}>
        <span role="status" className="caption">
          {message}
        </span>
        <Button variant="primary" disabled={busy} onClick={() => run(start)}>
          Start search now
        </Button>
      </div>
    </>
  );
}
