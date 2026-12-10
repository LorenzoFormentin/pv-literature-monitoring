import { describe, expect, it } from "vitest";
import {
  citedBy,
  pagesLabel,
  passageId,
  retrievedLabel,
  safeLink,
  sectionsOf,
  shortLink,
  type FieldInfo,
  type PassageInfo,
  highlight,
} from "./caseDetail";

const field = (key: string, section: string, label = key) =>
  ({ key, section, label }) as FieldInfo;

describe("safeLink", () => {
  it("accepts only http and https addresses", () => {
    expect(safeLink("https://a.example/x")).toBe("https://a.example/x");
    expect(safeLink(" http://a.example ")).toBe("http://a.example");
    for (const bad of [
      "javascript:alert(1)",
      "data:text/html,x",
      "//a",
      "",
      null,
    ]) {
      expect(safeLink(bad)).toBeNull();
    }
    expect(safeLink("https://a.example/a b")).toBeNull();
  });

  it("shortens an address for display", () => {
    expect(shortLink("https://journal.example/a/1")).toBe(
      "journal.example/a/1",
    );
  });
});

describe("pagesLabel", () => {
  it("says where a passage is", () => {
    expect(pagesLabel([3], 7)).toBe("Page 3");
    expect(pagesLabel([3, 4], 7)).toBe("Pages 3–4");
    expect(pagesLabel([3, 5], 7)).toBe("Pages 3, 5");
    expect(pagesLabel([], 7)).toBe("Position 7");
  });
});

describe("sectionsOf", () => {
  it("groups the fields by section and keeps the order of the form", () => {
    const sections = sectionsOf([
      field("a", "Patient"),
      field("b", "Suspect"),
      field("c", "Patient"),
    ]);
    expect(sections.map((s) => [s.title, s.fields.map((f) => f.key)])).toEqual([
      ["Patient", ["a", "c"]],
      ["Suspect", ["b"]],
    ]);
  });
});

describe("labels", () => {
  it("writes the retrieval moment in UTC", () => {
    expect(retrievedLabel("2026-11-26T07:00:00Z")).toBe(
      "26 Nov 2026, 07:00 UTC · by the crawler",
    );
  });

  it("names the fields that cite a passage and builds its anchor", () => {
    const passage = { used_by: ["a", "zz"] } as PassageInfo;
    expect(citedBy(passage, [field("a", "S", "Age")])).toBe("Age, zz");
    expect(passageId(3)).toBe("passage-3");
  });
});

describe("highlight", () => {
  it("marks whole words only and keeps the whole text", () => {
    const parts = highlight("A female patient: acne, not male.", [
      ["male", "patient"],
      ["acne", "event"],
    ]);
    expect(parts.filter((p) => p.kind).map((p) => p.text)).toEqual([
      "acne",
      "male",
    ]);
    expect(parts.map((p) => p.text).join("")).toBe(
      "A female patient: acne, not male.",
    );
  });
});
