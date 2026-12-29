import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { setAccessToken } from "../src/auth/session";
import { server } from "./server";

// The first test of a file starts cold (modules, router, MSW) and on a busy machine took longer than
// the default second to draw its screen, so it failed now and then. What never appears still fails.
configure({ asyncUtilTimeout: 3000 });

// jsdom has no popover API: it hides every [popover] and never opens one. This shim toggles
// the target of a [popovertarget] button on click, as a browser does, so tests can open menus.
const POPOVER_OPEN = "data-test-popover-open";
const popoverStyle = document.createElement("style");
popoverStyle.textContent = `[popover][${POPOVER_OPEN}] { display: block; }`;
document.head.append(popoverStyle);
document.addEventListener("click", (event) => {
  const invoker = event.target instanceof Element ? event.target.closest("[popovertarget]") : null;
  const targetId = invoker?.getAttribute("popovertarget");
  if (targetId !== undefined && targetId !== null) {
    document.getElementById(targetId)?.toggleAttribute(POPOVER_OPEN);
  }
});

// jsdom does not implement scrolling and prints "Not implemented" on every navigation the router
// restores the scroll for. Nothing here depends on the scroll position.
window.scrollTo = () => undefined;

beforeAll(() => {
  // A request without a handler fails the test instead of reaching the network.
  server.listen({ onUnhandledFrame: "error" });
});

afterEach(() => {
  cleanup();
  server.resetHandlers();
  setAccessToken(null);
  // Rule drafts are remembered per tab: one test's must never come back in the next.
  window.sessionStorage.clear();
  // So are the device's preferences (the last community entered): never carried over.
  window.localStorage.clear();
});

afterAll(() => {
  server.close();
});
