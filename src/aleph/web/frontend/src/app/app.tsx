import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createRouter } from "@tanstack/react-router";
import { useState } from "react";
import { routeTree } from "../routeTree.gen";

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // Poll targets set their own `refetchInterval` via ./lib/polling; these
        // are the defaults for ordinary reads.
        staleTime: 30_000,
        retry: 1,
        refetchOnWindowFocus: false,
      },
    },
  });
}

export type RouterContext = {
  queryClient: QueryClient;
};

function createAppRouter(queryClient: QueryClient) {
  const router = createRouter({
    routeTree,
    context: { queryClient },
    defaultPreload: "intent",
    // A screen whose code is still downloading (a slow link, or no tap-intent
    // preload) shows that the tap landed instead of leaving the last screen up.
    // Shown after 300ms so a fast load never flashes it, and dropped as soon as
    // the screen is ready rather than held for a minimum time.
    defaultPendingComponent: PendingScreen,
    defaultPendingMs: 300,
    defaultPendingMinMs: 0,
  });
  // Each screen's code is its own chunk (`autoCodeSplitting`), which the router
  // fetches only after the root's session check. Start the first screen's
  // chunks now so the two overlap; a failure here is retried by the navigation.
  for (const route of router.getMatchedRoutes(router.latestLocation.pathname).matchedRoutes) {
    void router.loadRouteChunk(route)?.catch(() => {});
  }
  return router;
}

function PendingScreen() {
  return (
    <main
      data-testid="route-pending"
      aria-live="polite"
      className="mx-auto w-full max-w-[560px] px-5 pt-6 lg:max-w-[1040px] lg:px-10 lg:pt-10"
    >
      <p className="page-title text-mist">Loading…</p>
    </main>
  );
}

type AppRouter = ReturnType<typeof createAppRouter>;

declare module "@tanstack/react-router" {
  interface Register {
    router: AppRouter;
  }
}

export function App() {
  const [queryClient] = useState(makeQueryClient);
  const [router] = useState(() => createAppRouter(queryClient));

  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
