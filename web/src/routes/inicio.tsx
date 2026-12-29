import { createFileRoute, redirect } from "@tanstack/react-router";
import { restoreSession } from "../auth/restore";
import { Opening } from "../components/brand/Brand";
import { CommunityPickerPage } from "../features/residents";

export const Route = createFileRoute("/inicio")({
  // The access token lives in memory: after a reload the refresh cookie brings it back, or the
  // person signs in again. Without a session this screen is never shown.
  beforeLoad: async () => {
    if (!(await restoreSession())) {
      // oxlint-disable-next-line typescript/only-throw-error -- TanStack Router's redirect() is thrown by design.
      throw redirect({ to: "/ingresar" });
    }
  },
  pendingComponent: Opening,
  pendingMs: 150,
  pendingMinMs: 0,
  component: CommunityPickerPage,
});
