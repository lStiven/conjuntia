import { createFileRoute, redirect } from "@tanstack/react-router";
import { restoreSession } from "../auth/restore";
import { Opening } from "../components/brand/Brand";
import { CommunityShell } from "../features/residents";

export const Route = createFileRoute("/c/$communityId")({
  // Same guard as /inicio: no session, no community screen. The backend still decides, on every
  // request, whether this account may enter this community.
  beforeLoad: async () => {
    if (!(await restoreSession())) {
      // oxlint-disable-next-line typescript/only-throw-error -- TanStack Router's redirect() is thrown by design.
      throw redirect({ to: "/ingresar" });
    }
  },
  pendingComponent: Opening,
  pendingMs: 150,
  pendingMinMs: 0,
  component: CommunityShell,
});
