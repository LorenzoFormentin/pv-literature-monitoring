import { useState } from "react";
import { api, describe } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";

export function ReportDownload({
  caseId,
  reportId,
  compact = false,
}: {
  caseId: string;
  reportId: number;
  compact?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <>
      <Button
        icon="download"
        aria-label="Download Word report"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setError("");
          void api
            .downloadCaseReport(caseId, reportId)
            .catch((failure) => {
              setError(describe(failure));
            })
            .finally(() => setBusy(false));
        }}
      >
        {!compact && "Download Word report"}
      </Button>
      {error && <ErrorText>{error}</ErrorText>}
    </>
  );
}
