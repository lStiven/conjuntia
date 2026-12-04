import type { QueryClient } from "@tanstack/react-query";
import { Outlet, createRootRouteWithContext } from "@tanstack/react-router";
import { SiteHeader } from "../components/site-header/SiteHeader";

export interface RouterContext {
  queryClient: QueryClient;
}

export const Route = createRootRouteWithContext<RouterContext>()({
  component: Outlet,
  notFoundComponent: NotFound,
});

function NotFound() {
  return (
    <>
      <SiteHeader showSignIn />
      <main>
        <h1>No encontrado</h1>
      </main>
    </>
  );
}
