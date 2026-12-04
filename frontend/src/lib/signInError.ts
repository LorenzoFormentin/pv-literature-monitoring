export function signInError(status: number | undefined): string {
  if (status === 401) return "Wrong passphrase.";
  if (status === 503) return "Sign-in is not configured on the server.";
  return "The server cannot be reached. Try again.";
}
