import { expect, it } from "vitest";
import { pageName } from "./breadcrumbs";

it.each([
  ["/", "Dashboard"],
  ["/settings/sources", "Settings"],
  ["/adverse-events/AE-0026", "AE-0026"],
  ["/adverse-events/AE-0026/approve", "AE-0026 · Approve"],
  ["/nowhere", "Page not found"],
])("names %s", (path, name) => expect(pageName(path)).toBe(name));
