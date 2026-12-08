import { describe, expect, it } from "vitest";
import {
  authorLine,
  caseLink,
  caseNumber,
  filterQuery,
  isRealCaseId,
  kindLabel,
  listQuery,
  pageCount,
  readOrder,
  readPage,
} from "./caseList";

const params = (query: string) => new URLSearchParams(query);

describe("listQuery", () => {
  it("keeps the filters and the search, trimmed, and drops empty ones", () => {
    const query = params(
      "view=event&q=%20liver%20&status=approved&priority=&unknown=1&journal_id=none",
    );
    expect(Object.fromEntries(filterQuery(query))).toEqual({
      q: "liver",
      status: "approved",
      journal_id: "none",
    });
  });

  it("can leave the status out (the tabs count every status)", () => {
    expect(
      filterQuery(params("status=approved&type=x"), false).toString(),
    ).toBe("type=x");
  });

  it("falls back to the first order for a column the view cannot sort by", () => {
    expect(readOrder(params("sort=password&dir=asc"), "event")).toEqual({
      sort: "day_zero",
      dir: "desc",
    });
    expect(readOrder(params("sort=name&dir=asc"), "journal")).toEqual({
      sort: "name",
      dir: "asc",
    });
    expect(readOrder(params("sort=name&dir=up"), "journal").dir).toBe("desc");
  });

  it("always asks for a valid page and a fixed size", () => {
    expect(readPage(params("page=0"))).toBe(1);
    expect(readPage(params("page=x"))).toBe(1);
    expect(readPage(params("page=3"))).toBe(3);
    expect(listQuery(params("page=2&sort=id"), "event")).toBe(
      "sort=id&dir=desc&page=2&page_size=25",
    );
  });
});

describe("labels", () => {
  it("numbers cases and links them by their number", () => {
    expect(caseNumber(29)).toBe("AE-0029");
    expect(
      caseLink({ id: 29, status: "approved", type: "possible_adverse_case" }),
    ).toBe("/adverse-events/29/approved");
    expect(
      caseLink({ id: 5, status: "to_be_reviewed", type: "possible_duplicate" }),
    ).toBe("/adverse-events/5");
    expect(
      caseLink({ id: 7, status: "in_progress", type: "possible_adverse_case" }),
    ).toBe("/adverse-events/7");
  });

  it("tells a real case number from a sample id", () => {
    expect(isRealCaseId("29")).toBe(true);
    expect(isRealCaseId("AE-0029")).toBe(false);
    expect(isRealCaseId(undefined)).toBe(false);
  });

  it("describes the origin of a journal", () => {
    expect(kindLabel("journal", "subscription")).toBe("Journal · subscription");
    expect(kindLabel("bulletin", null)).toBe("Bulletin");
    expect(kindLabel(null, null)).toBe("Not stated");
    expect(kindLabel("journal", "open_access", true)).toBe("Mixed");
  });

  it("writes authors and pages", () => {
    expect(authorLine(["M. Rossi", "K. Lee"], 2026)).toBe(
      "M. Rossi et al. · 2026",
    );
    expect(authorLine(["P. Verdi"], null)).toBe("P. Verdi");
    expect(authorLine([], 2026)).toBe("Authors not stated · 2026");
    expect(pageCount(0)).toBe(0);
    expect(pageCount(26)).toBe(2);
  });
});
