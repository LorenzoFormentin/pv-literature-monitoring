import { useSearchParams } from "react-router";

/** The address holds the state of a list (view, search, filters, order, page): links can be shared. */
export function useListParams() {
  const [params, setParams] = useSearchParams();
  /** Set (or, with null, remove) some parameters; any change but the page goes back to page 1. */
  const change = (updates: Record<string, string | null>) =>
    setParams((current) => {
      const next = new URLSearchParams(current);
      for (const [key, value] of Object.entries(updates)) {
        if (value) next.set(key, value);
        else next.delete(key);
      }
      if (!("page" in updates)) next.delete("page");
      return next;
    });
  return { params, change };
}
