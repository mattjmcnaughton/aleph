import { useQuery } from "@tanstack/react-query";
import {
  Link,
  Outlet,
  createRootRouteWithContext,
  redirect,
  useRouterState,
} from "@tanstack/react-router";
import { useEffect } from "react";
import type { RouterContext } from "../app/app";
import { AppHeader } from "../components/app-header";
import { ModelKeyPrompt } from "../components/model-key-prompt";
import { PublicHeader, useSignedIn } from "../components/public-profile";
import { PushLifecycle } from "../components/push-lifecycle";
import { LOGIN_PATH, ROOT_PATH, authRedirect, sessionQueryOptions } from "../lib/auth";
import { clearFlow, readFlow } from "../lib/flow";
import { useRepinAfterKeyboard } from "../lib/keyboard";
import { isPublicPathname } from "../lib/public-profiles";

export const Route = createRootRouteWithContext<RouterContext>()({
  // The auth gate: resolve the session once (cached), then let the pure
  // `authRedirect` state machine decide where the learner belongs.
  beforeLoad: async ({ context, location }) => {
    const session = await context.queryClient.ensureQueryData(sessionQueryOptions);
    const decision = authRedirect(session, location.pathname);
    if (decision) {
      throw redirect({ to: decision.to });
    }
  },
  component: RootLayout,
  errorComponent: RootError,
});

/** A flow's own two surfaces (flow TDD §5.4) — everywhere else, arriving is leaving. */
function isFlowRoute(pathname: string): boolean {
  return pathname.startsWith("/lessons/") || pathname.startsWith("/flow/");
}

function RootLayout() {
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  // The login screen is its own full-bleed surface — no app chrome.
  const showChrome = pathname !== LOGIN_PATH;
  // A Public profile page (Public profiles TDD §6): signed out it gets the
  // public header (brand + Sign in), signed in the visitor's own header. Push
  // never starts here: a visitor reading someone else's page is not asking
  // for notifications. The root, signed out, is the landing page: the same
  // public header, and no push for a visitor without an account.
  const signedIn = useSignedIn();
  const publicPage = isPublicPathname(pathname) || (pathname === ROOT_PATH && !signedIn);

  // Leaving is ending (flow TDD D5): a flow that silently survived a trip to
  // home would resume itself hours later. This is what makes *Home* in the
  // header, sign-out, or a typed URL end one — `/flow/new`'s own start
  // overwrites the record on its own terms, and `/lessons/*`'s open effect
  // (`routes/lessons.$lessonId.tsx`) is the finer-grained twin of this one,
  // catching a navigation *within* the lesson surface that the flow itself
  // did not send the learner to. `readFlow()` (not the reactive `useFlow()`)
  // because this only needs a snapshot at the moment the route changes, not a
  // subscription that re-renders the whole shell on every write mid-flow.
  useEffect(() => {
    if (!isFlowRoute(pathname) && readFlow() !== null) {
      clearFlow();
    }
  }, [pathname]);

  // The one place every `fixed` surface (the rails' sheets, their floating
  // marks) is re-pinned after iOS's keyboard leaves — see `lib/keyboard.ts`.
  useRepinAfterKeyboard();

  // No OpenRouter key, no AI (docs/model-keys.md): say so once, under the
  // header, on every signed-in screen except the one where the key is added
  // and the OAuth consent page, whose one action is Connect.
  // Reads the cached session (the `lib/auth.ts` house rule).
  const session = useQuery(sessionQueryOptions);
  const needsModelKey =
    session.data?.authenticated === true &&
    session.data.user.has_model_key === false &&
    pathname !== "/settings/model-key" &&
    pathname !== "/connect";

  return (
    <div className="min-h-screen bg-night text-porcelain">
      {showChrome ? publicPage && !signedIn ? <PublicHeader /> : <AppHeader /> : null}
      {showChrome && !publicPage ? <PushLifecycle /> : null}
      {showChrome && !publicPage && needsModelKey ? (
        <div className="mx-auto w-full max-w-[560px] px-5 lg:max-w-[1040px] lg:px-10">
          <ModelKeyPrompt testid="model-key-notice" alert={false} />
        </div>
      ) : null}
      <Outlet />
    </div>
  );
}

function RootError() {
  return (
    <main className="min-h-screen bg-night px-4 pb-6 pt-[calc(1.5rem+env(safe-area-inset-top))] text-porcelain">
      <div className="mx-auto flex min-h-[calc(100vh-3rem)] w-full max-w-[480px] flex-col justify-center">
        <section className="rounded-lg border border-danger-border/60 bg-surface p-6 text-center shadow-md">
          <h1 className="text-xl leading-snug text-danger">Something went wrong.</h1>
          <p className="mt-2 text-sm text-mist">We couldn't load Aleph. Try again.</p>
          <Link
            to="/"
            className="mt-6 inline-flex w-full justify-center rounded-md bg-teal px-4 py-3 text-sm font-semibold text-night transition-colors hover:bg-teal-bright"
          >
            Back to your paths
          </Link>
        </section>
      </div>
    </main>
  );
}
