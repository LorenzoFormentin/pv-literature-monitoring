import { useCallback } from "react";
import type { ServerOrder } from "../../components/ui/DataTable";
import { useResource } from "../../components/useResource";
import {
  listQuery,
  type ListDefaults,
  pageCount,
  readOrder,
  readPage,
  type View,
} from "../../lib/caseList";
import { useListParams } from "./useListParams";

/** One of the three lists: reads the API for the state in the address and offers order and paging. */
export function useCaseList<T extends { total: number }>(
  view: View,
  fetcher: (query: string) => Promise<T>,
  defaults?: ListDefaults,
) {
  const { params, change } = useListParams();
  const query = listQuery(params, view, defaults);
  const load = useCallback(() => fetcher(query), [fetcher, query]);
  const { data, error, reload } = useResource(load);
  const order = readOrder(params, view, defaults);
  const server: ServerOrder = {
    sort: order.sort,
    direction: order.dir,
    onSort: (sort, dir) => change({ sort, dir }),
    page: readPage(params),
    pages: pageCount(data?.total ?? 0),
    onPage: (page) => change({ page: String(page) }),
  };
  return { params, data, error, reload, server };
}
