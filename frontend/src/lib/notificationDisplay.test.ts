import { describe, expect, it } from "vitest";
import type { NotificationItem } from "../api/client";
import { notificationDisplay, notificationPath } from "./notificationDisplay";

const sourceSummary: NotificationItem = {
  id: 1,
  kind: "source_errors",
  occurred_at: "2026-12-08T09:00:00Z",
  published_at: "2026-12-08T09:00:01Z",
  read_at: null,
  destination: { kind: "dashboard" },
  destination_state: "available",
  sources_failed: 1,
  sources_partial: 2,
  sources_unrecorded: 3,
};

describe("notification display", () => {
  it("distinguishes an unavailable source, a partial consultation and an unknown outcome", () => {
    expect(notificationDisplay(sourceSummary).detail).toBe(
      "1 unavailable · 2 with partial errors · 3 without a recorded result",
    );
  });

  it("renders superseded work without a destination", () => {
    const item: NotificationItem = {
      ...sourceSummary,
      kind: "case_reopened",
      destination: null,
      destination_state: "superseded",
    };
    expect(notificationPath(item.destination)).toBeUndefined();
    expect(notificationDisplay(item).detail).toBe(
      "No longer available from this notification",
    );
  });

  it("keeps article and case comparison paths distinct for the same ID", () => {
    expect(
      notificationPath({
        kind: "duplicate",
        level: "article",
        candidate_id: 7,
      }),
    ).toBe("/duplicates/article/7");
    expect(
      notificationPath({ kind: "duplicate", level: "case", candidate_id: 7 }),
    ).toBe("/duplicates/case/7");
  });
});
