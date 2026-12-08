/** The message inside a FastAPI error body: a string, or a list of validation errors. */
export function errorDetail(body: unknown): string | undefined {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (!Array.isArray(detail)) return undefined;
  return detail
    .map((item: { loc?: unknown[]; msg?: string }) => {
      const field = (item.loc ?? [])
        .filter((part) => part !== "body")
        .join(".")
        .replaceAll("_", " ");
      const message = (item.msg ?? "invalid").replace(/^Value error, /, "");
      return field ? `${field}: ${message}` : message;
    })
    .join("; ");
}

export function errorMessage(
  status?: number,
  detail?: string,
  code?: string,
): string {
  if (status === 401) return "Your session has ended. Sign in again.";
  if (code === "duplicate_review_blocked")
    return "A possible duplicate needs review before you can continue.";
  if (code === "report_unavailable") return "The Word report is unavailable.";
  return detail ?? "The server cannot be reached. Try again.";
}
