import { describe, expect, it } from "vitest";
import {
  confirmNotificationReads,
  MAX_LOADED_NOTIFICATION_PAGES,
  observedUnread,
  refreshNotificationHead,
  visibleNotificationItems,
  type FeedPage,
} from "./notificationFeed";

function page(
  id: number,
  token = `token-${id}`,
  next: string | null = "older",
): FeedPage {
  return {
    items: [
      {
        id,
        kind: "case_available",
        occurred_at: "",
        published_at: "",
        read_at: null,
        destination: null,
        destination_state: "superseded",
      },
    ],
    observation_token: token,
    next_cursor: next,
  };
}

describe("notification view", () => {
  it("replaces refreshed observations without accumulation or a permanent limit", () => {
    let pages = Array.from(
      { length: MAX_LOADED_NOTIFICATION_PAGES },
      (_, index) => page(index + 1),
    );
    for (let index = 0; index <= MAX_LOADED_NOTIFICATION_PAGES; index++) {
      pages = refreshNotificationHead(pages, page(1, `refresh-${index}`)).pages;
    }
    const observed = observedUnread(pages);
    expect(observed.tokens).toHaveLength(MAX_LOADED_NOTIFICATION_PAGES);
    expect(observed.tokens[0]).toBe("refresh-100");
    expect(observed.tokens).not.toContain("token-1");
    expect(observedUnread([]).tokens).toEqual([]);
    expect(
      observedUnread(confirmNotificationReads(pages, new Set([1]))).tokens,
    ).toHaveLength(MAX_LOADED_NOTIFICATION_PAGES - 1);
  });

  it("keeps a stable tail and discards pages tied to a changed head or cursor", () => {
    const loaded = [page(8), page(5)];
    expect(refreshNotificationHead(loaded, page(8, "fresh")).pages[1]).toBe(
      loaded[1],
    );
    const requested = observedUnread(loaded);
    const updated = refreshNotificationHead(loaded, page(9));
    expect(updated).toEqual({ pages: [page(9)], resetOlder: true });
    expect(requested.ids).toEqual(new Set([8, 5]));
    expect(observedUnread(updated.pages).ids).toEqual(new Set([9]));
    expect(
      refreshNotificationHead(loaded, page(8, "fresh", null)).resetOlder,
    ).toBe(true);
  });

  it("uses the freshest duplicate row and removes confirmed reads from Unread", () => {
    const head = confirmNotificationReads([page(9)], new Set([9]))[0];
    expect(
      visibleNotificationItems([head, page(9), page(3)], true).map(
        ({ id }) => id,
      ),
    ).toEqual([3]);
    expect(
      visibleNotificationItems([head, page(9), page(3)], false).map(
        ({ id }) => id,
      ),
    ).toEqual([9, 3]);
  });
});
