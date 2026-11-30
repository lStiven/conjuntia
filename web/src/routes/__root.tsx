import type { QueryClient } from "@tanstack/react-query";
import { Outlet, createRootRouteWithContext } from "@tanstack/react-router";
import { AppearanceControls } from "../components/appearance/AppearanceControls";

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
      <header className="app-top">
        <p>Mi Conjunto</p>
        <AppearanceControls />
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
