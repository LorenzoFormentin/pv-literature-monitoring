import { useParams } from "react-router";
import { CASES } from "../../mocks/cases";

/** The record named in the address, if it exists. */
export function useRecord() {
  const { id } = useParams();
  return CASES.find((record) => record.id === id);
}
