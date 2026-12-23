import type { MyStanding } from "../../api/generated/model";
import { currentView, rememberStanding } from "./state";
import { standingAs } from "./views";

const COMMUNITY = /^\/api\/communities\/(?<id>[^/?]+)(?<rest>\/[^?]*)?/;

/**
 * Wraps the browser's `fetch` so the answers that say who the person is (their standing, their
 * account and their communities) are the ones the chosen view would get. Requests go out
 * untouched, with the account's own session: the backend decides everything as always.
 */
export function viewFetch(real: typeof fetch): typeof fetch {
  return async (input, init) => {
    const response = await real(input, init);
    const view = currentView();
    const path = typeof input === "string" ? input : "";
    if (!response.ok) {
      return response;
    }
    const community = COMMUNITY.exec(path)?.groups;
    if (community?.["id"] !== undefined && community["rest"] === "/me") {
      const standing = await bodyOf<MyStanding>(response);
      rememberStanding(community["id"], standing);
      return view === "guest" ? notFound() : Response.json(standingAs(view, standing));
    }
    if (view === "real") {
      return response;
    }
    if (path === "/api/identity/me") {
      const account = await bodyOf<object>(response);
      return Response.json({ ...account, is_platform_administrator: false });
    }
    if (view === "guest" && path === "/api/me/communities") {
      return Response.json({ communities: [] });
    }
    return view === "guest" && community !== undefined ? notFound() : response;
  };
}

/** What the backend answers to whoever is not in the community. */
const notFound = () => Response.json({ detail: "Not found" }, { status: 404 });

async function bodyOf<T>(response: Response): Promise<T> {
  // oxlint-disable-next-line typescript/no-unsafe-type-assertion -- the contract declares this endpoint's 2xx body, as in api/client.ts.
  return (await response.clone().json()) as T;
}
