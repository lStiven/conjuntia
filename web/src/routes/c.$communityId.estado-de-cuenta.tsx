import { createFileRoute } from "@tanstack/react-router";
import { AccountStatusPage } from "../features/account-status";

// Screen 1.4. A static route: it takes precedence over the previews' `/c/$communityId/$section`.
// `?unidad=` is the id of the unit on screen.
export const Route = createFileRoute("/c/$communityId/estado-de-cuenta")({
  validateSearch: ({ unidad }: Record<string, unknown>): { unidad?: string } =>
    typeof unidad === "string" ? { unidad } : {},
  component: AccountStatusPage,
});
