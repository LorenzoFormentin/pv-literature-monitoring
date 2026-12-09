import { describe, expect, it } from "vitest";
import {
  sameSupportDraft,
  validateSupport,
  type SupportDraft,
} from "./supportTicket";

const draft: SupportDraft = {
  subject: "Synthetic help",
  page: "Adverse events",
  description: "What happened\nWhat I expected",
};

describe("support requests", () => {
  it("allows normalized Unicode and multiline descriptions", () => {
    expect(validateSupport(draft)).toEqual({});
    expect(validateSupport({ ...draft, subject: "🚀".repeat(120) })).toEqual(
      {},
    );
  });

  it("rejects multiline subjects, control characters and missing descriptions", () => {
    expect(
      validateSupport({ ...draft, subject: "One\nTwo", description: " " }),
    ).toEqual({ subject: expect.any(String), description: expect.any(String) });
    expect(
      validateSupport({ ...draft, description: "One\u0000Two" }).description,
    ).toBeDefined();
  });

  it("treats equivalent whitespace as the same attempt", () => {
    expect(
      sameSupportDraft(draft, {
        ...draft,
        subject: " Synthetic help ",
        description: draft.description.replace("\n", "\r\n"),
      }),
    ).toBe(true);
    expect(sameSupportDraft(draft, { ...draft, page: "Other" })).toBe(false);
  });
});
