import { describe, expect, it } from "vitest";
import { parametersOf, whyMatched } from "./comparison";

describe("whyMatched", () => {
  it("words the recorded outcomes and nothing else", () => {
    const parameters = parametersOf({
      parameters: {
        patient_sex: { outcome: "match", weight: 1 },
        active_substance: { outcome: "discordance" },
        event_onset: { outcome: "gap" },
      },
    });
    expect(whyMatched(parameters)).toBe(
      "Identical: patient sex. Different: active substance.",
    );
    expect(parametersOf(undefined)).toEqual([]);
  });
});
