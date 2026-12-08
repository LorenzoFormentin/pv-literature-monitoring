import type { NotificationPage } from "../api/client";

export const MAX_LOADED_NOTIFICATION_PAGES = 100;

export type FeedItem = NotificationPage["items"][number] & {
  confirmedRead?: boolean;
};
export type FeedPage = Omit<NotificationPage, "items"> & { items: FeedItem[] };

export function isRead(item: FeedItem): boolean {
  return Boolean(item.read_at || item.confirmedRead);
}

export function refreshNotificationHead(pages: FeedPage[], head: FeedPage) {
  const previous = pages[0];
  const keepTail =
    previous &&
    previous.next_cursor === head.next_cursor &&
    previous.items.length === head.items.length &&
    previous.items.every((item, index) => item.id === head.items[index].id);
  return {
    pages: keepTail ? [head, ...pages.slice(1)] : [head],
    resetOlder: pages.length > 1 && !keepTail,
  };
}

export function visibleNotificationItems(
  pages: FeedPage[],
  unreadOnly: boolean,
) {
  const items = new Map<number, FeedItem>();
  for (const page of pages) {
    for (const item of page.items) {
      if (!items.has(item.id)) items.set(item.id, item);
    }
  }
  return [...items.values()].filter((item) => !unreadOnly || !isRead(item));
}

export function observedUnread(pages: FeedPage[]) {
  const ids = new Set<number>();
  const tokens = new Set<string>();
  for (const page of pages) {
    const unread = page.items.filter((item) => !isRead(item));
    if (!page.observation_token || !unread.length) continue;
    tokens.add(page.observation_token);
    for (const item of unread) ids.add(item.id);
  }
  return { ids, tokens: [...tokens] };
}

export function confirmNotificationReads(pages: FeedPage[], ids: Set<number>) {
  return pages.map((page) => ({
    ...page,
    items: page.items.map((item) =>
      ids.has(item.id) ? { ...item, confirmedRead: true } : item,
    ),
  }));
}
