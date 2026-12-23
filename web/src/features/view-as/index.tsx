import { createRoot } from "react-dom/client";
import { ViewAs } from "./ViewAs";
import { viewFetch } from "./viewFetch";

/**
 * TEMPORARY, development only (asked by the author, 2026-12-23): one account looks at the app as
 * each role. `main.tsx` loads it only under `import.meta.env.DEV`, so a production build does
 * not contain it. To remove it: delete this folder and its block in `main.tsx`.
 */
export function installViewAs(): void {
  window.fetch = viewFetch(window.fetch.bind(window));
  const container = document.createElement("div");
  document.body.append(container);
  createRoot(container).render(
    <ViewAs
      open={(path) => {
        window.location.assign(path);
      }}
    />,
  );
}
