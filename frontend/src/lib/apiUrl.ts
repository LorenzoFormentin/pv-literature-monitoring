/** Join an API base URL and a path with exactly one slash between them. */
export function apiUrl(base: string, path: string): string {
  return `${base.replace(/\/+$/, "")}/${path.replace(/^\/+/, "")}`;
}
