const day = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** "2026-11-30" → "30 Nov 2026". */
export function formatDay(iso: string): string {
  return day.format(new Date(iso));
}
