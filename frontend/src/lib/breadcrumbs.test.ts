import { expect, it } from "vitest";
import { pageName, showsSampleData } from "./breadcrumbs";

it.each([
  ["/", "Dashboard"],
  ["/settings/sources", "Settings"],
  ["/adverse-events/AE-0026", "AE-0026"],
  ["/adverse-events/AE-0026/approve", "AE-0026 · Approve"],
  ["/adverse-events/29", "AE-0029"],
  ["/adverse-events/29/approve", "AE-0029 · Approve"],
  ["/nowhere", "Page not found"],
])("names %s", (path, name) => expect(pageName(path)).toBe(name));

it("flags only the pages that still show sample data", () => {
  expect(showsSampleData("/settings/sources")).toBe(false);
  expect(showsSampleData("/settings/account")).toBe(true);
});

it("does not flag the pages that read the API or show only a notice", () => {
  expect(showsSampleData("/")).toBe(false);
  expect(showsSampleData("/adverse-events")).toBe(false);
  expect(showsSampleData("/adverse-events/29")).toBe(false);
  expect(showsSampleData("/adverse-events/29/approve/")).toBe(false);
  expect(showsSampleData("/duplicates/29")).toBe(false);
});

it("still flags the sample records, which have ids of their own", () => {
  expect(showsSampleData("/adverse-events/AE-0026")).toBe(true);
  expect(showsSampleData("/duplicates/AE-0026")).toBe(false);
  expect(showsSampleData("/duplicates")).toBe(false);
  expect(showsSampleData("/duplicates/case/26")).toBe(false);
  expect(showsSampleData("/activity-log")).toBe(false);
  expect(showsSampleData("/activity-log/runs/26")).toBe(false);
});
