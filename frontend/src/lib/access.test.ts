import { describe, expect, it } from "vitest";
import { returnPath, settingsTabs } from "./access";

describe("settingsTabs", () => {
  it("gives a user only the account", () => {
    expect(settingsTabs("user").map((tab) => tab.label)).toEqual(["Account"]);
  });
  it("gives a super admin everything", () => {
    expect(settingsTabs("superadmin")).toHaveLength(3);
  });
});

describe("returnPath", () => {
  it("keeps a path of the app", () => {
    expect(returnPath("/duplicates")).toBe("/duplicates");
  });
  it.each([
    undefined,
    "https://example.com",
    "//example.com",
    "/\\example.com",
    "/sign-in",
  ])("falls back to the dashboard for %s", (from) =>
    expect(returnPath(from)).toBe("/"),
  );
});
