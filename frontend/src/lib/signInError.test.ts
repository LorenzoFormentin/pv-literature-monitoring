import { expect, it } from "vitest";
import { signInError } from "./signInError";

it("explains why the sign-in failed", () => {
  expect(signInError(401)).toContain("passphrase");
  expect(signInError(503)).toContain("not configured");
  expect(signInError(undefined)).toContain("cannot be reached");
});
