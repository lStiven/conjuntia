import { createFileRoute, redirect } from "@tanstack/react-router";
import { restoreSession } from "../auth/restore";
import { PlatformShell } from "../features/platform";

export const Route = createFileRoute("/plataforma")({
  // Same guard as /inicio. Being a platform administrator is checked by the shell and, on every
  // call, by the backend.
  beforeLoad: async () => {
    if (!(await restoreSession())) {
      // oxlint-disable-next-line typescript/only-throw-error -- TanStack Router's redirect() is thrown by design.
      throw redirect({ to: "/ingresar" });
    }
  },
  component: PlatformShell,
});
