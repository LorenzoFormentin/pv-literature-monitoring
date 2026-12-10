/** How the recorded evidence judged one parameter of a case pair, in the words of the design. */
export const OUTCOMES: Record<
  string,
  { label: string; tone: "danger" | "warning" | "neutral" }
> = {
  match: { label: "Same", tone: "danger" },
  concordance: { label: "Same", tone: "danger" },
  partial: { label: "Similar", tone: "warning" },
  discordance: { label: "Different", tone: "neutral" },
  gap: { label: "Not compared", tone: "neutral" },
};

export type Parameter = { code: string; outcome: string; weight: unknown };

export function parametersOf(details: unknown): Parameter[] {
  const parameters = (details as { parameters?: unknown } | undefined)
    ?.parameters;
  if (!parameters || typeof parameters !== "object") return [];
  return Object.entries(parameters).map(([code, value]) => ({
    code,
    outcome: String((value as { outcome?: unknown })?.outcome ?? ""),
    weight: (value as { weight?: unknown })?.weight,
  }));
}

/** "Identical: patient sex. Different: active substance." from the recorded outcomes only. */
export function whyMatched(parameters: Parameter[]): string {
  const names = (label: string) =>
    parameters
      .filter((p) => OUTCOMES[p.outcome]?.label === label)
      .map((p) =>
        p.code === "semantic" ? "overall text" : p.code.replaceAll("_", " "),
      )
      .join(", ");
  return [
    ["Identical", names("Same")],
    ["Close", names("Similar")],
    ["Different", names("Different")],
  ]
    .filter(([, list]) => list)
    .map(([title, list]) => `${title}: ${list}.`)
    .join(" ");
}
