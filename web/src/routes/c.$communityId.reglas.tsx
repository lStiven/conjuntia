import { createFileRoute } from "@tanstack/react-router";
import { RulesPage } from "../features/communities";

// Screen 1.5. A static route: it takes precedence over the previews' `/c/$communityId/$section`.
export const Route = createFileRoute("/c/$communityId/reglas")({ component: RulesPage });
