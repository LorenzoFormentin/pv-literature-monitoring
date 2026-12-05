import { useState } from "react";
import { api } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import { useSubmit } from "../../components/useSubmit";

type Props = { id: number; onDeleted: () => void };

/** Asks once more before deleting. */
export function DeleteProduct({ id, onDeleted }: Props) {
  const [asked, setAsked] = useState(false);
  const { error, busy, run } = useSubmit();
  const remove = async () => {
    await api.deleteProduct(id);
    onDeleted();
  };
  return (
    <>
      <ErrorText>{error}</ErrorText>
      <Button
        variant="danger"
        disabled={busy}
        onClick={() => (asked ? run(remove) : setAsked(true))}
      >
        {asked ? "Confirm delete" : "Delete"}
      </Button>
    </>
  );
}
