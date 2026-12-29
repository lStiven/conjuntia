import type { QueryClient } from "@tanstack/react-query";
import { createRouter, type RouterHistory } from "@tanstack/react-router";
import { routeTree } from "./routeTree.gen";

export function createAppRouter(queryClient: QueryClient, history?: RouterHistory) {
  return createRouter({
    routeTree,
    // The next screen's code starts to load when the finger or the pointer reaches its link.
    defaultPreload: "intent",
    // A screen opens at its top; going back returns to where the person was.
    scrollRestoration: true,
    // The screen that leaves fades out over the one that comes in (base.css, "Motion"). Only
    // between screens: a filter kept in the address changes nothing else on the page.
    defaultViewTransition: { types: ({ pathChanged }) => (pathChanged ? ["screen"] : false) },
    context: { queryClient },
    ...(history === undefined ? {} : { history }),
  });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
