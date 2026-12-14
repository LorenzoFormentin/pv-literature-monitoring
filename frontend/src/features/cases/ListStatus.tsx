import { Loading } from "../../components/ui/Loading";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";

/** What to show above a list while it is being read or when reading failed. */
export function ListStatus({
  loaded,
  error,
  onRetry,
}: {
  loaded: boolean;
  error: string;
  onRetry: () => void;
}) {
  return (
    <>
      <ErrorText>{error}</ErrorText>
      {error && <Button onClick={onRetry}>Retry</Button>}
      {!loaded && !error && <Loading />}
    </>
  );
}
