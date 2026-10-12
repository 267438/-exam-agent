/** Accept only a same-origin trailing-slash canonicalization, never a new route. */
export function slashRedirect(upstream: string, status: number, location: string | null): string | null {
  if ((status !== 307 && status !== 308) || !location) return null;
  try {
    const original = new URL(upstream);
    const destination = new URL(location, original);
    const slashOnly = destination.pathname === `${original.pathname}/`
      || `${destination.pathname}/` === original.pathname;
    return destination.origin === original.origin && !destination.username
      && !destination.password && !destination.hash
      && destination.search === original.search && slashOnly ? destination.href : null;
  } catch {
    return null;
  }
}
