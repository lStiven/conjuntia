import { createFileRoute } from "@tanstack/react-router";
import { CommunityPreviewPage } from "../features/residents";

// The sections that are not connected yet. A finished section gets its own static route, which
// takes precedence over this one (`/c/$communityId/unidades`).
export const Route = createFileRoute("/c/$communityId/$section")({
  component: CommunityPreviewPage,
});
