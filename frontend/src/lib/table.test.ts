import { describe, expect, it } from "vitest";
import { filterOptions, filterRows, sortRows } from "./table";

const rows = [
  { id: "AE-10", n: 2, status: "approved" },
  { id: "AE-9", n: 10, status: "open" },
];

describe("sortRows", () => {
  it("sorts numbers as numbers and ids naturally, without touching the input", () => {
    expect(sortRows(rows, (r) => r.n, "desc")[0].id).toBe("AE-9");
    expect(sortRows(rows, (r) => r.id, "asc")[0].id).toBe("AE-9");
    expect(rows[0].id).toBe("AE-10");
  });
});

describe("filterRows", () => {
  it("combines the search text with the chosen filters", () => {
    const status = (value: string) => [
      { value, of: (r: (typeof rows)[number]) => r.status },
    ];
    expect(filterRows(rows, " ae-", (r) => r.id)).toHaveLength(2);
    expect(filterRows(rows, "ae-", (r) => r.id, status("open"))).toEqual([
      rows[1],
    ]);
    expect(filterRows(rows, "ae-10", (r) => r.id, status("open"))).toEqual([]);
    expect(filterRows(rows, "", (r) => r.id, status(""))).toHaveLength(2);
  });
});

describe("filterOptions", () => {
  it("lists each value once and keeps a chosen one that left the rows", () => {
    expect(filterOptions(["b", "a", "b"], "")).toEqual(["a", "b"]);
    expect(filterOptions(["a"], "b")).toEqual(["a", "b"]);
    expect(filterOptions([], "b")).toEqual(["b"]);
  });
});
