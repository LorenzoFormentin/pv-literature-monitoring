import { expect, it } from "vitest";
import { errorDetail, errorMessage } from "./apiError";

it("reads both shapes of a FastAPI error", () => {
  expect(errorDetail({ detail: "Taken" })).toBe("Taken");
  expect(
    errorDetail({
      detail: [
        { loc: ["body", "source_type"], msg: "Value error, not allowed" },
      ],
    }),
  ).toBe("source type: not allowed");
  expect(errorDetail("oops")).toBeUndefined();
});

it("prefers the message of the server", () => {
  expect(errorMessage(409, "Taken")).toBe("Taken");
  expect(errorMessage(401, "Not signed in")).toContain("Sign in");
  expect(errorMessage()).toContain("cannot be reached");
});

it("explains clinical blocks and report unavailability", () => {
  expect(errorMessage(409, undefined, "duplicate_review_blocked")).toContain(
    "duplicate needs review",
  );
  expect(errorMessage(409, undefined, "report_unavailable")).toContain(
    "Word report is unavailable",
  );
});
