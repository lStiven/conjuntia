import { createFileRoute } from "@tanstack/react-router";
import { AccountStatusPage } from "../features/account-status";

// Screen 1.4. A static route: it takes precedence over the previews' `/c/$communityId/$section`.
export const Route = createFileRoute("/c/$communityId/estado-de-cuenta")({
  component: AccountStatusPage,
});
