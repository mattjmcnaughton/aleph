// Pure auth-routing decisions plus the one canonical session query identity.
// The root route's `beforeLoad` is the only caller of `authRedirect`; keeping
// the decision pure makes the signed-out -> login -> signed-in state machine
// testable without a router or a network.
import { queryOptions } from "@tanstack/react-query";
import { type AuthSession, getAuthSession } from "./api";
import { isPublicPathname } from "./public-profiles";

/** The sign-in screen, where a protected route sends a signed-out visitor. */
export const LOGIN_PATH = "/login";

/** The app root: Home signed in, the landing page signed out. */
export const ROOT_PATH = "/";

/**
 * THE session query — one definition of the key + fetcher, shared by every
 * reader (root `ensureQueryData`, index, login) and the logout mutation's cache
 * write. Spelling `["auth","session"]` + `getAuthSession` by hand in each file
 * is how the key and the cached shape drift apart, so nobody should.
 */
export const sessionQueryOptions = queryOptions({
  queryKey: ["auth", "session"] as const,
  queryFn: getAuthSession,
});

/**
 * Where the router should send the learner given the resolved session and the
 * path they asked for. Returns null to stay put.
 *
 * - A Public profile page (`/@handle…`, exact shapes only) -> stay, either way.
 * - Unauthenticated on the root               -> stay: the landing page.
 * - Unauthenticated on any protected route -> /login.
 * - Authenticated but sitting on /login    -> app root.
 * - Otherwise                              -> stay.
 */
export function authRedirect(
  session: AuthSession | undefined,
  pathname: string,
): { to: string } | null {
  const authenticated = session?.authenticated ?? false;
  if (isPublicPathname(pathname)) return null;
  if (!authenticated && pathname !== LOGIN_PATH && pathname !== ROOT_PATH) {
    return { to: LOGIN_PATH };
  }
  if (authenticated && pathname === LOGIN_PATH) {
    return { to: "/" };
  }
  return null;
}

/** The sign-in provider's name as the sign-in screens show it. */
export function formatProviderLabel(provider: string): string {
  const labels: Record<string, string> = {
    auth0: "Auth0",
    keycloak: "Keycloak (dev)",
  };
  return labels[provider.toLowerCase()] ?? provider;
}
