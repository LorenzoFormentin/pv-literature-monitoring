import { describe, expect, it } from "vitest";
import { apiUrl } from "./apiUrl";

describe("apiUrl", () => {
  it("joins with a single slash", () => {
    expect(apiUrl("http://localhost:8000/", "/health")).toBe(
      "http://localhost:8000/health",
    );
    expect(apiUrl("/api", "cases")).toBe("/api/cases");
  });
});
