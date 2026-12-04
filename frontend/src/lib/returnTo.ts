/** Where to go after signing in: the in-app page the session expired on.
 *
 * Only same-app paths are accepted ("/assistant?alert=…"), never "//host"
 * or the login page itself. */
export function returnTo(state: unknown): string | null {
  const from = (state as { from?: unknown } | null)?.from;
  if (typeof from !== 'string' || !from.startsWith('/') || from.startsWith('//')) return null;
  if (from === '/login' || from.startsWith('/login?')) return null;
  return from;
}
