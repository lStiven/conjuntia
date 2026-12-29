import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/onest/wght.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/ui.css";
import { createQueryClient } from "./api/queryClient";
import { followTheHour, loadAppearance } from "./components/appearance/appearance";
import { createAppRouter } from "./router";

// Syncs the in-app state with the stored choice. The first paint already has it: the classic
// script public/appearance-boot.js applies it from <head>.
loadAppearance();
followTheHour();

const queryClient = createQueryClient();
const router = createAppRouter(queryClient);

const container = document.getElementById("root");
if (container === null) {
  throw new Error("index.html has no #root element");
}

// Temporary: looking at the app as each role with one account. The build drops this block.
if (import.meta.env.DEV) {
  const { installViewAs } = await import("./features/view-as");
  installViewAs();
}

createRoot(container).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
