import { describe, expect, it } from "vitest";
import {
  lastSearchStat,
  noticeText,
  QUEUE_QUERY,
  daysSince,
  statusTiles,
  type DashboardInfo,
  type LastSearch,
  type Notice,
} from "./dashboard";

const notice = (code: Notice["code"], more: Partial<Notice> = {}) =>
  ({ code, level: "info", names: [], ...more }) as Notice;
const search = (more: Partial<LastSearch>) =>
  ({
    id: 1,
    started_at: "2026-11-26T07:00:00Z",
    finished_at: "2026-11-26T07:05:00Z",
    outcome: "succeeded",
    new_articles: 17,
    sources: 3,
    sources_failed: 1,
    ...more,
  }) as LastSearch;

describe("noticeText", () => {
  it("says a stage is switched off only when the last search says so", () => {
    expect(
      noticeText(notice("awaiting_screening", { count: 2, enabled: false })),
    ).toBe("2 articles are waiting for the screening, which is switched off.");
    for (const enabled of [true, null]) {
      expect(
        noticeText(notice("awaiting_screening", { count: 1, enabled })),
      ).toBe("1 article is waiting for the screening.");
    }
    expect(
      noticeText(notice("awaiting_extraction", { count: 3, enabled: false })),
    ).toContain("case extraction, which is switched off");
  });

  it("names the failed sources and counts the ones not listed", () => {
    const text = noticeText(
      notice("sources_failed", { count: 12, names: ["A", "B"] }),
    );
    expect(text).toBe(
      "12 sources could not be consulted in the last search: A, B and 10 more.",
    );
    expect(
      noticeText(notice("sources_failed", { count: 1, names: ["A"] })),
    ).toBe("1 source could not be consulted in the last search: A.");
  });

  it("has one line for every other code", () => {
    for (const code of [
      "search_failed",
      "search_interrupted",
      "search_in_progress",
      "screening_failed",
      "extraction_failed",
      "no_active_source",
      "no_products",
    ] as const) {
      expect(noticeText(notice(code, { count: 2 }))).toMatch(/\.$/);
    }
  });
});

describe("lastSearchStat", () => {
  it("shows no number for a search with no counts and none when there is no search", () => {
    expect(lastSearchStat(null)).toMatchObject({
      value: "—",
      helper: "No search yet",
    });
    const running = search({
      outcome: null,
      finished_at: null,
      new_articles: null,
    });
    expect(lastSearchStat(running)).toEqual({
      label: "Last crawler run",
      value: "Running",
      helper: "Started 07:00 UTC · counts when it ends",
    });
  });

  it("counts new articles and failed sources, in UTC", () => {
    expect(lastSearchStat(search({}))).toMatchObject({
      value: "07:00",
      helper: "26 Nov 2026 UTC · 17 new articles · 1 source failed",
    });
    expect(
      lastSearchStat(
        search({ outcome: "failed", new_articles: null, sources_failed: null }),
      ).helper,
    ).toBe("Failed · 26 Nov 2026 UTC");
    expect(
      lastSearchStat(search({ outcome: "interrupted", new_articles: null }))
        .helper,
    ).toBe("Interrupted · 26 Nov 2026 UTC · 1 source failed");
  });
});

describe("statusTiles", () => {
  it("counts clinical cases independently from duplicate pairs", () => {
    const tiles = statusTiles({
      to_be_reviewed: 8,
      to_be_reviewed_duplicates: 2,
      duplicates: {
        article: 1,
        case: 1,
        late: 0,
        pending: 2,
        reviewed_with_new_evidence: 0,
        confirmed: 0,
        dismissed: 0,
      },
      cases_awaiting_duplicate_review: 1,
      cases_excluded_duplicate: 0,
      in_progress: 2,
      approved_this_week: 3,
      last_search: null,
      notices: [],
    } as DashboardInfo);
    expect(tiles[0]).toMatchObject({ value: "2", to: "/duplicates" });
    expect(tiles[1]).toMatchObject({ label: "To be reviewed", value: "8" });
    // Excluded cases have no list to open (ADR 0023).
    expect(tiles[4].to).toBeUndefined();
  });
});

describe("the work queue", () => {
  it("asks for the open statuses by priority", () => {
    expect(QUEUE_QUERY).toBe(
      "status=to_be_reviewed&status=in_progress&sort=priority&dir=asc&page_size=10",
    );
  });

  it("counts whole days since day zero", () => {
    expect(daysSince("2026-11-26", new Date("2026-11-29T23:00:00Z"))).toBe(3);
    expect(daysSince("2026-11-30", new Date("2026-11-29T00:00:00Z"))).toBe(0);
  });
});
