import { ErrorText } from "../../components/ui/ErrorText";

/** What to show above a list while it is being read or when reading failed. */
export function ListStatus({
  loaded,
  error,
}: {
  loaded: boolean;
  error: string;
}) {
  return (
    <>
      <ErrorText>{error}</ErrorText>
      {!loaded && !error && <p className="muted">Loading…</p>}
    </>
  );
}
