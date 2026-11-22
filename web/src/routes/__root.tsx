import type { QueryClient } from "@tanstack/react-query";
import { Outlet, createRootRouteWithContext } from "@tanstack/react-router";

export interface RouterContext {
  queryClient: QueryClient;
}

export const Route = createRootRouteWithContext<RouterContext>()({
  component: RootLayout,
  notFoundComponent: NotFound,
});

function RootLayout() {
  return (
    <>
      <header>
        <p>Mi Conjunto</p>
      </header>
      <main>
        <Outlet />
      </main>
    </>
  );
}

function NotFound() {
  return <h1>No encontrado</h1>;
}
