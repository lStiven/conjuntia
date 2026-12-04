import { createFileRoute, redirect } from "@tanstack/react-router";
import { getAccessToken } from "../auth/session";
import { LoginPage } from "../features/identity/LoginPage";

export const Route = createFileRoute("/ingresar")({
  // Someone who is already signed in has nothing to do here.
  beforeLoad: () => {
    if (getAccessToken() !== null) {
      // oxlint-disable-next-line typescript/only-throw-error -- TanStack Router's redirect() is thrown by design.
      throw redirect({ to: "/inicio" });
    }
  },
  component: LoginPage,
});
