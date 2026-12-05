import { expect, it } from "vitest";
import { pageName, showsSampleData } from "./breadcrumbs";

it.each([
  ["/", "Dashboard"],
  ["/settings/sources", "Settings"],
  ["/adverse-events/AE-0026", "AE-0026"],
  ["/adverse-events/AE-0026/approve", "AE-0026 · Approve"],
  ["/nowhere", "Page not found"],
])("names %s", (path, name) => expect(pageName(path)).toBe(name));

it("flags only the pages that still show sample data", () => {
  expect(showsSampleData("/settings/sources")).toBe(false);
  expect(showsSampleData("/settings/account")).toBe(true);
});
